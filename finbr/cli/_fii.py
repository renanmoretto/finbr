"""Comandos `finbr fii <ticker> <verbo>`, com o ticker no nível do grupo como em `finbr acao`."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

import pandas as pd
import requests
import typer

from .. import fii
from ._acao import _parse_tickers, _resolve
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit

logger = logging.getLogger(__name__)

app = typer.Typer(cls=grupo_com_verbo_padrao('info'), no_args_is_help=True)

_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')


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
