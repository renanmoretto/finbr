"""Comandos `finbr di1 <ticker> <verbo>`."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import typer

from ..b3 import di1
from ._dates import parse_date
from ._grupo import grupo_com_verbo_padrao
from ._output import Format, emit_valor

app = typer.Typer(cls=grupo_com_verbo_padrao('vencimento'), no_args_is_help=True)

_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    ticker: Optional[str] = typer.Argument(None, help='Ticker DI1, ex. DI1F26.'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    if ticker is None:
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())
            raise typer.Exit()
        ctx.obj = {'ticker': None, 'fmt': fmt, 'output': output}
        return
    ctx.obj = {'ticker': ticker.upper(), 'fmt': fmt, 'output': output}
    if ctx.invoked_subcommand is None:
        # default: vencimento
        _emit(ctx, 'vencimento', di1.vencimento(ticker.upper()).isoformat(), fmt, output)


def _t(ctx: typer.Context) -> str:
    obj = ctx.obj or {}
    t = obj.get('ticker')
    if not t:
        raise typer.BadParameter('ticker é obrigatório (use `finbr di1 <TICKER> <verbo>`)')
    return t


def _emit(ctx: typer.Context, nome: str, valor: Any, fmt: Format, output: Optional[Path]) -> None:
    fmt = fmt if fmt != Format.auto else ctx.obj['fmt']
    emit_valor(nome, valor, fmt, output or ctx.obj['output'])


@app.command(help='Data de vencimento do contrato DI1.')
def vencimento(
    ctx: typer.Context,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    _emit(ctx, 'vencimento', di1.vencimento(_t(ctx)).isoformat(), fmt, output)


@app.command(help='Dias até o vencimento.')
def dias(
    ctx: typer.Context,
    data: Optional[str] = typer.Option(None, '--data', help='Data de referência.'),
    corridos: bool = typer.Option(False, '--corridos', help='Dias corridos (default: úteis).'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    valor = di1.dias_vencimento(_t(ctx), parse_date(data), dias_uteis=not corridos)
    _emit(ctx, 'dias', valor, fmt, output)


@app.command(help='Calcula a taxa a partir do PU.')
def taxa(
    ctx: typer.Context,
    pu: float = typer.Argument(..., help='Preço unitário.'),
    data: Optional[str] = typer.Option(None, '--data'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    _emit(ctx, 'taxa', di1.taxa(_t(ctx), pu, parse_date(data)), fmt, output)


@app.command(help='Calcula o PU a partir da taxa.')
def pu(
    ctx: typer.Context,
    taxa: float = typer.Argument(..., help='Taxa em decimal (ex. 0.12 para 12%).'),
    data: Optional[str] = typer.Option(None, '--data'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    _emit(ctx, 'pu', di1.preco_unitario(_t(ctx), taxa, parse_date(data)), fmt, output)


@app.command(help='DV01 do contrato.')
def dv01(
    ctx: typer.Context,
    taxa: float = typer.Argument(...),
    data: Optional[str] = typer.Option(None, '--data'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    _emit(ctx, 'dv01', di1.dv01(_t(ctx), taxa, parse_date(data)), fmt, output)
