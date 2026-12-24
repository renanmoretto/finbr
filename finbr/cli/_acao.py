"""Comandos `finbr acao <ticker> <verbo>`.

O ticker é passado uma única vez no nível do grupo e propagado aos subcomandos
via `ctx.obj`. Isso permite a UX natural: `finbr acao PETR4 dividendos`.

Vários tickers vão separados por vírgula (`finbr acao PETR4,VALE3 precos`): o grupo
não aceita lista separada por espaço porque o token seguinte é o verbo.
"""

from __future__ import annotations

import logging
from enum import Enum
from pathlib import Path
from typing import Optional

import pandas as pd
import typer

from .. import _yf, cvm, fundamentus
from ._dates import parse_date
from ._erros import erro_de_uso
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit

logger = logging.getLogger(__name__)

app = typer.Typer(cls=grupo_com_verbo_padrao('info'), no_args_is_help=True)

_OHLCV = ['Open', 'High', 'Low', 'Close', 'Volume']


def _parse_tickers(valores: list[str]) -> list[str]:
    tickers = [t.strip().upper() for v in valores for t in v.split(',') if t.strip()]
    return list(dict.fromkeys(tickers))


def tabela_precos(df: pd.DataFrame, tickers: list[str], campo: str = 'Close') -> pd.DataFrame:
    """Achata o retorno do Yahoo: OHLCV para um ticker, um campo por ticker para vários."""
    if df.empty:
        raise typer.BadParameter(f'sem preços para: {", ".join(tickers)}')

    if len(tickers) == 1:
        out = df.droplevel(1, axis=1) if isinstance(df.columns, pd.MultiIndex) else df
        ohlcv = [c for c in _OHLCV if c in out.columns]
        out = out[ohlcv + [c for c in out.columns if c not in ohlcv]]
    else:
        campos = list(dict.fromkeys(df.columns.get_level_values(0)))
        escolhido = next((c for c in campos if c.lower() == campo.lower()), None)
        if escolhido is None:
            raise typer.BadParameter(f'campo inválido: {campo!r}. Disponíveis: {", ".join(campos)}')
        out = df[escolhido]
        sem_dados = [t for t in tickers if t not in out.columns or out[t].isna().all()]
        if sem_dados:
            raise typer.BadParameter(f'sem preços para: {", ".join(sem_dados)}')
        out = out[tickers]

    out = out.copy()
    out.columns.name = None
    return out


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    ticker: Optional[str] = typer.Argument(
        None, help='Ticker da ação, ex. PETR4. Vários separados por vírgula: PETR4,VALE3.'
    ),
    fmt: Format = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.'),
    output: Optional[Path] = typer.Option(None, '--output', '-o', help='Salvar em arquivo.'),
) -> None:
    """Sem verbo: resumo da ação. Com verbo: roteia para subcomando."""
    if ticker is None:
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())
            raise typer.Exit()
        # subcomando sem ticker: deixa o subcomando reclamar
        ctx.obj = {'tickers': [], 'fmt': fmt, 'output': output}
        return

    tickers = _parse_tickers([ticker])
    ctx.obj = {'tickers': tickers, 'fmt': fmt, 'output': output}

    if ctx.invoked_subcommand is None:
        if len(tickers) > 1:
            raise typer.BadParameter(
                'sem verbo, `finbr acao` aceita um ticker só; vários tickers valem para `precos`'
            )
        with erro_de_uso():
            data = fundamentus.detalhes(tickers[0])
        emit(data, fmt=fmt, output=output, title=f'{tickers[0]} — resumo')


def _resolve_multi(
    ctx: typer.Context, fmt: Format, output: Optional[Path]
) -> tuple[list[str], Format, Optional[Path]]:
    """Combina tickers do grupo com flags do subcomando.

    Se o subcomando passou --format/--output explicitamente, esses ganham.
    Se não, herda do grupo.
    """
    obj = ctx.obj or {}
    tickers = obj.get('tickers')
    if not tickers:
        grupo = ctx.parent.info_name if ctx.parent else 'acao'
        raise typer.BadParameter(f'ticker é obrigatório (use `finbr {grupo} <TICKER> <verbo>`)')
    final_fmt = fmt if fmt != Format.auto else obj.get('fmt', Format.auto)
    final_out = output if output is not None else obj.get('output')
    return tickers, final_fmt, final_out


def _resolve(
    ctx: typer.Context, fmt: Format, output: Optional[Path]
) -> tuple[str, Format, Optional[Path]]:
    tickers, final_fmt, final_out = _resolve_multi(ctx, fmt, output)
    if len(tickers) > 1:
        raise typer.BadParameter(
            f'`{ctx.info_name}` aceita um ticker só; vários tickers valem para `precos`'
        )
    return tickers[0], final_fmt, final_out


@app.command(help='Detalhes / dados gerais da empresa.')
def info(
    ctx: typer.Context,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with erro_de_uso():
        data = fundamentus.detalhes(ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — info')


@app.command(help='Dividendos pagos.')
def dividendos(
    ctx: typer.Context,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    data = fundamentus.proventos(ticker)
    if not data:
        dica = f'; se for um FII, use `finbr fii {ticker} proventos`' if ticker[-2:] == '11' else ''
        logger.warning('sem dividendos no Fundamentus para %s%s', ticker, dica)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — dividendos')


class Periodo(str, Enum):
    anual = 'anual'
    trimestral = 'trimestral'


def _demonstracao(
    ctx: typer.Context,
    tipo: str,
    titulo: str,
    periodo: Periodo,
    ano_inicio: Optional[int],
    ano_fim: Optional[int],
    completo: bool,
    individual: bool,
    fmt: Format,
    output: Optional[Path],
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with erro_de_uso():
        data = cvm.demonstracao(
            ticker,
            tipo,  # type: ignore[arg-type]
            periodo.value,  # type: ignore[arg-type]
            ano_inicio,
            ano_fim,
            consolidado=not individual,
            completo=completo,
        )
    if data.empty:
        raise typer.BadParameter(f'sem {titulo} na CVM para {ticker} no período pedido')
    emit(data, fmt=fmt, output=output, title=f'{ticker} — {titulo} ({periodo.value}, CVM)')


_PERIODO = typer.Option(
    Periodo.anual, '--periodo', help='anual (DFP) | trimestral (ITR; baixa ~30 MB por ano).'
)
_ANO_INICIO = typer.Option(
    None, '--ano-inicio', help='Default: 5 anos atrás (anual) ou 2 anos atrás (trimestral).'
)
_ANO_FIM = typer.Option(None, '--ano-fim', help='Default: ano corrente.')
_COMPLETO = typer.Option(
    False, '--completo', help='Inclui contas abertas pela empresa, além das padronizadas da CVM.'
)
_INDIVIDUAL = typer.Option(False, '--individual', help='Demonstração individual (controladora).')


@app.command(help='Demonstração de resultados (DRE), dados da CVM, em reais.')
def resultados(
    ctx: typer.Context,
    periodo: Periodo = _PERIODO,
    ano_inicio: Optional[int] = _ANO_INICIO,
    ano_fim: Optional[int] = _ANO_FIM,
    completo: bool = _COMPLETO,
    individual: bool = _INDIVIDUAL,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    _demonstracao(
        ctx,
        'resultados',
        'resultados',
        periodo,
        ano_inicio,
        ano_fim,
        completo,
        individual,
        fmt,
        output,
    )


@app.command(help='Balanço patrimonial (ativo e passivo), dados da CVM, em reais.')
def balanco(
    ctx: typer.Context,
    periodo: Periodo = _PERIODO,
    ano_inicio: Optional[int] = _ANO_INICIO,
    ano_fim: Optional[int] = _ANO_FIM,
    completo: bool = _COMPLETO,
    individual: bool = _INDIVIDUAL,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    _demonstracao(
        ctx, 'balanco', 'balanço', periodo, ano_inicio, ano_fim, completo, individual, fmt, output
    )


@app.command(help='Fluxo de caixa (DFC), dados da CVM, em reais.')
def fluxo(
    ctx: typer.Context,
    periodo: Periodo = _PERIODO,
    ano_inicio: Optional[int] = _ANO_INICIO,
    ano_fim: Optional[int] = _ANO_FIM,
    completo: bool = _COMPLETO,
    individual: bool = _INDIVIDUAL,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    _demonstracao(
        ctx,
        'fluxo',
        'fluxo de caixa',
        periodo,
        ano_inicio,
        ano_fim,
        completo,
        individual,
        fmt,
        output,
    )


@app.command(help='Número de ações e ações em tesouraria por trimestre, dados da CVM.')
def capital(
    ctx: typer.Context,
    ano_inicio: Optional[int] = typer.Option(None, '--ano-inicio', help='Default: ano anterior.'),
    ano_fim: Optional[int] = _ANO_FIM,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with erro_de_uso():
        data = cvm.capital(ticker, ano_inicio, ano_fim)
    if data.empty:
        raise typer.BadParameter(f'sem número de ações na CVM para {ticker} no período pedido')
    emit(data, fmt=fmt, output=output, title=f'{ticker} — número de ações (CVM)')


@app.command(
    help='Documentos entregues à CVM (fatos relevantes, releases, comunicados...) com link do PDF. '
    'A CVM atualiza a lista uma vez por semana.'
)
def documentos(
    ctx: typer.Context,
    tipo: Optional[str] = typer.Option(
        None,
        '--tipo',
        help="Categoria ou tipo: 'fato relevante', release, 'comunicado ao mercado', assembleia...",
    ),
    since: Optional[str] = typer.Option(
        None, '--since', help='Data de entrega inicial (default: 12 meses antes da final).'
    ),
    until: Optional[str] = typer.Option(
        None, '--until', help='Data de entrega final (default: hoje).'
    ),
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    inicio, fim = parse_date(since), parse_date(until)
    with erro_de_uso():
        data = cvm.documentos(ticker, inicio, fim, tipo)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — documentos (CVM)')


@app.command(help='Histórico de preços (Yahoo Finance). Aceita vários tickers: PETR4,VALE3.')
def precos(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(None, '--since', help='Data inicial.'),
    until: Optional[str] = typer.Option(None, '--until', help='Data final.'),
    periodo: str = typer.Option('1y', '--periodo'),
    intervalo: str = typer.Option('1d', '--intervalo'),
    campo: str = typer.Option(
        'Close', '--campo', help='Com vários tickers: Open | High | Low | Close | Volume.'
    ),
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    tickers, fmt, output = _resolve_multi(ctx, fmt, output)
    inicio = parse_date(since)
    fim = parse_date(until)
    df = _yf.precos(
        tickers,
        periodo=periodo if inicio is None else 'max',
        intervalo=intervalo,
        data_inicio=inicio,
        data_fim=fim,
    )
    logger.debug('precos: %d linhas para %s', len(df), tickers)
    emit(
        tabela_precos(df, tickers, campo),
        fmt=fmt,
        output=output,
        title=f'{", ".join(tickers)} — preços',
    )


@app.command(help='Resultados trimestrais (links CVM).')
def trimestrais(
    ctx: typer.Context,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    data = fundamentus.resultados_trimestrais(ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — resultados trimestrais')


@app.command(help='Apresentações ao investidor (links).')
def apresentacoes(
    ctx: typer.Context,
    fmt: Format = typer.Option(Format.auto, '--format', '-f'),
    output: Optional[Path] = typer.Option(None, '--output', '-o'),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    data = fundamentus.apresentacoes(ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — apresentações')
