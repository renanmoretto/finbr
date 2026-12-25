"""Comandos `finbr fundo <cnpj ou nome> <verbo>` e `finbr fundo buscar <nome>`."""

from __future__ import annotations

import calendar
import datetime
import logging
import re
from pathlib import Path
from typing import List, Optional

import typer

from .. import fundo
from ._dates import parse_date
from ._erros import erro_de_uso
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit

logger = logging.getLogger(__name__)


class _Grupo(grupo_com_verbo_padrao('info')):
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        if args and args[0] == 'buscar':
            args = ['', *args]
        return super().parse_args(ctx, args)

    def resolve_command(self, ctx: typer.Context, args: list[str]):
        if not args[0].startswith('-') and args[0] not in self.commands:
            raise typer.BadParameter(
                f'verbo desconhecido: {args[0]!r} (use {", ".join(self.commands)}). '
                'Nome de fundo com mais de uma palavra vai entre aspas'
            )
        return super().resolve_command(ctx, args)


app = typer.Typer(cls=_Grupo, no_args_is_help=True)

_LIMITE_BUSCA = 20
_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')
_SUBCLASSE = typer.Option(
    None, '--subclasse', help='ID ou parte do nome da subclasse, se o fundo tiver várias.'
)


def _saida(
    ctx: typer.Context, fmt: Format, output: Optional[Path]
) -> tuple[Format, Optional[Path]]:
    obj = ctx.obj or {}
    return (
        fmt if fmt != Format.auto else obj.get('fmt', Format.auto),
        output if output is not None else obj.get('output'),
    )


def _alvo(ctx: typer.Context) -> str:
    alvo = (ctx.obj or {}).get('fundo')
    if not alvo:
        raise typer.BadParameter('informe o fundo: `finbr fundo <CNPJ ou nome> <verbo>`')
    return alvo


def _ate(valor: Optional[str]) -> Optional[datetime.date]:
    """Como `parse_date`, mas 'AAAA-MM' vai até o último dia do mês."""
    data = parse_date(valor)
    if data is not None and re.fullmatch(r'\d{4}-\d{2}', valor.strip()):
        data = data.replace(day=calendar.monthrange(data.year, data.month)[1])
    return data


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    fundo: Optional[str] = typer.Argument(
        None, help='CNPJ, com ou sem pontuação, ou um nome que só o fundo tenha (entre aspas).'
    ),
    subclasse: Optional[str] = _SUBCLASSE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    """Sem verbo: resumo do fundo. Com verbo: roteia para subcomando."""
    ctx.obj = {
        'fundo': (fundo or '').strip(),
        'subclasse': subclasse,
        'fmt': fmt,
        'output': output,
    }
    if ctx.invoked_subcommand is not None:
        return
    if not ctx.obj['fundo']:
        typer.echo(ctx.get_help())
        raise typer.Exit()
    _info(ctx, subclasse, fmt, output)


def _info(
    ctx: typer.Context, subclasse: Optional[str], fmt: Format, output: Optional[Path]
) -> None:
    alvo = _alvo(ctx)
    fmt, output = _saida(ctx, fmt, output)
    with erro_de_uso():
        data = fundo.info(alvo, subclasse or ctx.obj['subclasse'])
    emit(data, fmt=fmt, output=output, title=f'{data["nome"]} (CVM)')


@app.command(help='Patrimônio, cota, cotistas, gestor e retornos ao lado do CDI.')
def info(
    ctx: typer.Context,
    subclasse: Optional[str] = _SUBCLASSE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    _info(ctx, subclasse, fmt, output)


@app.command(help='Retorno mês a mês e acumulado, ao lado do CDI (default: 12 meses).')
def rentabilidade(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(
        None, '--since', help='Primeiro mês: AAAA-MM, AAAA-MM-DD, -2y... (default: 12 meses).'
    ),
    until: Optional[str] = typer.Option(
        None, '--until', help='Último mês ou dia (default: última cota publicada).'
    ),
    subclasse: Optional[str] = _SUBCLASSE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    alvo = _alvo(ctx)
    fmt, output = _saida(ctx, fmt, output)
    inicio, fim = parse_date(since), _ate(until)
    with erro_de_uso():
        data = fundo.rentabilidade(alvo, inicio, fim, subclasse or ctx.obj['subclasse'])
    if data.empty:
        logger.warning('sem cotas na CVM para %s no período pedido', alvo)
    emit(data, fmt=fmt, output=output, title=f'{alvo} — rentabilidade (CVM)')


@app.command(help='Cota, patrimônio, captação, resgate e cotistas por dia (default: 30 dias).')
def cotas(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(
        None, '--since', help='Data inicial: AAAA-MM-DD, AAAA-MM, -5d, -3m... (default: 30 dias).'
    ),
    until: Optional[str] = typer.Option(None, '--until', help='Data final (default: hoje).'),
    subclasse: Optional[str] = _SUBCLASSE,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    alvo = _alvo(ctx)
    fmt, output = _saida(ctx, fmt, output)
    inicio, fim = parse_date(since), _ate(until)
    with erro_de_uso():
        data = fundo.cotas(alvo, inicio, fim, subclasse or ctx.obj['subclasse'])
    if data.empty:
        logger.warning('sem cotas na CVM para %s no período pedido', alvo)
    emit(data, fmt=fmt, output=output, title=f'{alvo} — cotas (CVM)')


@app.command(help='Posições da carteira mais recente já aberta pela CVM, ou da de --mes.')
def carteira(
    ctx: typer.Context,
    mes: Optional[str] = typer.Option(
        None, '--mes', help='Mês AAAA-MM; posições ocultas saem só somadas por tipo.'
    ),
    abrir: bool = typer.Option(
        False, '--abrir', help='Mostra o que há dentro dos fundos investidos (ex.: o master).'
    ),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    alvo = _alvo(ctx)
    fmt, output = _saida(ctx, fmt, output)
    with erro_de_uso():
        data = fundo.carteira(alvo, mes, abrir=abrir)
    if data.empty:
        logger.warning('carteira sem posições na CVM para %s', alvo)
        titulo = f'{alvo} — carteira (CVM)'
    else:
        titulo = f'{alvo} — carteira de {data["data"].iloc[0]} (CVM)'
    emit(
        data,
        fmt=fmt,
        output=output,
        title=titulo,
        opcionais=['data', 'emissor', 'tipo', 'vencimento', 'quantidade'],
    )


@app.command(help='Procura fundos pelo nome: CNPJ, gestor e patrimônio.')
def buscar(
    ctx: typer.Context,
    nome: List[str] = typer.Argument(..., help='Palavras do nome, em qualquer ordem.'),
    limite: int = typer.Option(
        _LIMITE_BUSCA,
        '--limite',
        min=0,
        help='Máximo de fundos, dos maiores para os menores; 0 traz todos.',
    ),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    fmt, output = _saida(ctx, fmt, output)
    texto = ' '.join(nome)
    with erro_de_uso():
        data = fundo.buscar(texto)
    if data.empty:
        logger.warning('nenhum fundo ativo com %r no nome na CVM', texto)
    if limite and len(data) > limite:
        logger.warning(
            '%d fundos com %r no nome; aqui estão os %d maiores (--limite 0 traz todos)',
            len(data),
            texto,
            limite,
        )
        data = data.head(limite)
    emit(
        data,
        fmt=fmt,
        output=output,
        title=f'Fundos com {texto!r} (CVM)',
        opcionais=['data_patrimonio', 'situacao', 'gestor'],
    )
