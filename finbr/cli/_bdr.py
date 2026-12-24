"""Comandos `finbr bdr <ticker> <verbo>`, com o ticker no nível do grupo como em `finbr acao`."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import typer

from .. import bdr
from . import _acao
from ._acao import _parse_tickers, _resolve
from ._erros import erro_de_uso
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit

logger = logging.getLogger(__name__)

app = typer.Typer(cls=grupo_com_verbo_padrao('info'), no_args_is_help=True)

_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    ticker: Optional[str] = typer.Argument(None, help='Ticker do BDR, ex. AAPL34.'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    """Sem verbo: resumo do BDR. Com verbo: roteia para subcomando."""
    ctx.obj = {'tickers': _parse_tickers([ticker or '']), 'fmt': fmt, 'output': output}
    if ctx.invoked_subcommand is not None:
        return
    if not ctx.obj['tickers']:
        typer.echo(ctx.get_help())
        raise typer.Exit()
    _info(ctx, fmt, output)


def _info(ctx: typer.Context, fmt: Format, output: Optional[Path]) -> None:
    ticker, fmt, output = _resolve(ctx, fmt, output)
    with erro_de_uso():
        data = bdr.info(ticker)
    logger.debug('bdr: info de %s com %d campos', ticker, len(data))
    emit(data, fmt=fmt, output=output, title=f'{ticker} — info')


@app.command(
    help='Cadastro na B3 e liquidez nos últimos 21 pregões: volume, negócios e spread no fechamento.'
)
def info(ctx: typer.Context, fmt: Format = _FMT, output: Optional[Path] = _OUTPUT) -> None:
    _info(ctx, fmt, output)


app.command(help='Preços históricos (Yahoo). Aceita vários tickers: AAPL34,MSFT34.')(_acao.precos)
