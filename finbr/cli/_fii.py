"""Comandos `finbr fii <ticker> <verbo>`, com o ticker no nível do grupo como em `finbr acao`."""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

import pandas as pd
import requests
import typer

from .. import fii
from . import _acao
from ._acao import _parse_tickers, _resolve
from ._dates import parse_date
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit

logger = logging.getLogger(__name__)

app = typer.Typer(cls=grupo_com_verbo_padrao('info'), no_args_is_help=True)

_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')
_ANO_INICIO = typer.Option(None, '--ano-inicio', help='Default: ano anterior.')
_ANO_FIM = typer.Option(None, '--ano-fim', help='Default: ano corrente.')
_DESDE = typer.Option(None, '--ano-inicio', help='Traz o histórico. Default: só a última data.')
_ATE = typer.Option(None, '--ano-fim', help='Traz o histórico. Default: só a última data.')
_COMPLETO = typer.Option(False, '--completo', help='Inclui as linhas zeradas do formulário.')


@contextmanager
def _erro_de_uso() -> Iterator[None]:
    try:
        yield
    except requests.RequestException:
        raise
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e


def _emit_informe(
    data: pd.DataFrame, titulo: str, ticker: str, fmt: Format, output: Optional[Path]
) -> None:
    if data.empty:
        logger.warning('sem %s na CVM para %s no período pedido', titulo, ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — {titulo} (CVM)')


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    ticker: Optional[str] = typer.Argument(None, help='Ticker do FII, ex. HGLG11.'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    """Sem verbo: resumo do FII. Com verbo: roteia para subcomando."""
    ctx.obj = {'tickers': _parse_tickers([ticker or '']), 'fmt': fmt, 'output': output}
    if ctx.invoked_subcommand is not None:
        return
    if not ctx.obj['tickers']:
        typer.echo(ctx.get_help())
        raise typer.Exit()
    _info(ctx, fmt, output)


def _info(ctx: typer.Context, fmt: Format, output: Optional[Path]) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.info(ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — info')


@app.command(help='Cadastro, patrimônio, valor patrimonial da cota e cotistas.')
def info(ctx: typer.Context, fmt: Format = _FMT, output: Optional[Path] = _OUTPUT) -> None:
    _info(ctx, fmt, output)


@app.command(help='Histórico mensal: patrimônio, valor da cota, cotistas e retornos.')
def indicadores(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _ANO_INICIO,
    ano_fim: Optional[int] = _ANO_FIM,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.indicadores(ticker, ano_inicio, ano_fim)
    _emit_informe(data, 'indicadores', ticker, fmt, output)


@app.command(help='Ativos e passivos do informe mensal, em reais.')
def balanco(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _DESDE,
    ano_fim: Optional[int] = _ATE,
    completo: bool = _COMPLETO,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.balanco(ticker, ano_inicio, ano_fim, completo=completo)
    _emit_informe(data, 'balanço', ticker, fmt, output)


@app.command(help='Resultado trimestral: aluguéis, vendas, títulos, despesas e distribuição.')
def resultados(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _ANO_INICIO,
    ano_fim: Optional[int] = _ANO_FIM,
    completo: bool = _COMPLETO,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.resultados(ticker, ano_inicio, ano_fim, completo=completo)
    _emit_informe(data, 'resultados', ticker, fmt, output)


@app.command(help='Títulos na carteira: CRIs, cotas de FIIs, ações de SPEs etc.')
def ativos(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _DESDE,
    ano_fim: Optional[int] = _ATE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.ativos(ticker, ano_inicio, ano_fim)
    _emit_informe(data, 'ativos', ticker, fmt, output)


@app.command(help='Imóveis: área, vacância, inadimplência e parte na receita.')
def imoveis(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _DESDE,
    ano_fim: Optional[int] = _ATE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.imoveis(ticker, ano_inicio, ano_fim)
    _emit_informe(data, 'imóveis', ticker, fmt, output)


@app.command(help='Setor dos inquilinos e parte na receita, por imóvel.')
def inquilinos(
    ctx: typer.Context,
    ano_inicio: Optional[int] = _DESDE,
    ano_fim: Optional[int] = _ATE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.inquilinos(ticker, ano_inicio, ano_fim)
    _emit_informe(data, 'inquilinos', ticker, fmt, output)


@app.command(help='Rendimentos e amortizações por cota: data com, pagamento e valor.')
def proventos(ctx: typer.Context, fmt: Format = _FMT, output: Optional[Path] = _OUTPUT) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with _erro_de_uso():
        data = fii.proventos(ticker)
    if data.empty:
        logger.warning('sem proventos no Fundamentus para %s', ticker)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — proventos')


@app.command(
    help='Documentos no FNET: relatórios, fatos relevantes, assembleias, informes... '
    'O texto de cada um sai com `relatorio --id`.'
)
def documentos(
    ctx: typer.Context,
    tipo: Optional[str] = typer.Option(
        None,
        '--tipo',
        help="Categoria ou tipo: 'relatório gerencial', 'fato relevante', assembleia...",
    ),
    since: Optional[str] = typer.Option(
        None, '--since', help='Data de entrega inicial (default: 12 meses antes da final).'
    ),
    until: Optional[str] = typer.Option(
        None, '--until', help='Data de entrega final (default: hoje).'
    ),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    inicio, fim = parse_date(since), parse_date(until)
    with _erro_de_uso():
        data = fii.documentos(ticker, inicio, fim, tipo)
    emit(data, fmt=fmt, output=output, title=f'{ticker} — documentos (FNET)')


def _texto_relatorio(documento: dict) -> str:
    campos = ('ticker', 'categoria', 'tipo', 'especie', 'data_referencia', 'data', 'id', 'link')
    linhas = [f'{campo}: {documento[campo]}' for campo in campos if documento[campo] != '']
    paginas = documento['paginas']
    for i, pagina in enumerate(paginas, 1):
        separador = [f'--- página {i} de {len(paginas)} ---'] if len(paginas) > 1 else []
        linhas += ['', *separador, pagina]
    return '\n'.join(linhas)


@app.command(
    help='Texto do último relatório gerencial, ou de qualquer documento com --tipo ou --id. '
    'Sai como texto; -f json separa os campos e as páginas.'
)
def relatorio(
    ctx: typer.Context,
    tipo: Optional[str] = typer.Option(
        None,
        '--tipo',
        help="O mais recente de outro tipo: 'fato relevante', 'demonstrações financeiras'...",
    ),
    id_documento: Optional[int] = typer.Option(
        None, '--id', help='Um documento específico; veja os ids em `documentos`.'
    ),
    fmt: Format = _FMT,
    output: Optional[Path] = typer.Option(
        None, '--output', '-o', help='Salvar em arquivo .txt, .md ou .json.'
    ),
) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    extensao = output.suffix.lower() if output is not None else ''
    if fmt not in (Format.auto, Format.json):
        raise typer.BadParameter(f'relatorio sai como texto ou json, não {fmt.value}')
    if output is not None and extensao not in ('.txt', '.md', '.json'):
        raise typer.BadParameter(f'use um arquivo .txt, .md ou .json, não {output.name}')
    with _erro_de_uso():
        data = fii.relatorio(ticker, tipo, id_documento)
    if extensao == '.json' or (fmt == Format.json and output is None):
        texto = json.dumps(data, ensure_ascii=False, indent=2)
    else:
        texto = _texto_relatorio(data)
    if output is None:
        print(texto)
        return
    output.write_text(texto, encoding='utf-8')
    logger.info('relatório %s salvo em %s', data['id'], output)


app.command(help='Preços históricos (Yahoo). Aceita vários tickers: HGLG11,KNCR11.')(_acao.precos)
