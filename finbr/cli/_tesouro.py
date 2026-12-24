"""Comandos `finbr tesouro <verbo>`."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from .. import tesouro
from ._dates import parse_date
from ._erros import erro_de_uso
from ._output import Format, emit

app = typer.Typer(no_args_is_help=True)

_FMT = typer.Option(Format.auto, '--format', '-f', help='Formato de saída.')
_OUTPUT = typer.Option(None, '--output', '-o', help='Salvar em arquivo.')
_VENCIMENTO = typer.Option(None, '--vencimento', help='AAAA, AAAA-MM ou AAAA-MM-DD.')
_RESUMO = [
    'data',
    'titulo',
    'parte',
    'vencimento',
    'operacoes',
    'quantidade',
    'volume',
    'pu_med',
    'taxa_med',
]


@app.command(help='Taxas e preços mais recentes do Tesouro Direto.')
def titulos(
    titulo: Optional[str] = typer.Option(
        None, '--titulo', help='Parte do nome ou sigla: ipca, prefixado, selic, NTN-B, LTN.'
    ),
    vencimento: Optional[str] = _VENCIMENTO,
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    with erro_de_uso():
        data = tesouro.titulos(titulo, vencimento)
    emit(
        data,
        fmt=fmt,
        output=output,
        title=f'Tesouro Direto — {data["data"].iloc[0]}',
        opcionais=['data', 'titulo', 'pu_base'],
    )


@app.command(help='Taxas e preços diários de um título do Tesouro Direto, desde 2004.')
def historico(
    titulo: str = typer.Argument(..., help='Nome ou sigla: "IPCA+", prefixado, selic, NTN-B.'),
    vencimento: str = typer.Argument(..., help='AAAA, AAAA-MM ou AAAA-MM-DD.'),
    since: Optional[str] = typer.Option(None, '--since', help='Data inicial.'),
    until: Optional[str] = typer.Option(None, '--until', help='Data final.'),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    with erro_de_uso():
        data = tesouro.historico(titulo, vencimento, parse_date(since), parse_date(until))
    nome = f'{titulo} {vencimento}' if data.empty else data['nome'].iloc[0]
    emit(
        data,
        fmt=fmt,
        output=output,
        title=f'{nome} — histórico',
        opcionais=['titulo', 'nome', 'vencimento'],
    )


@app.command(help='Negócios e volume no mercado secundário (Banco Central), desde 2003.')
def negociacoes(
    titulo: Optional[str] = typer.Option(
        None, '--titulo', help='Sigla: LTN, LFT, NTN-B, "NTN-B Principal", NTN-F, NTN-C.'
    ),
    vencimento: Optional[str] = _VENCIMENTO,
    since: Optional[str] = typer.Option(
        None, '--since', help='Data inicial. Default: só o último dia publicado.'
    ),
    until: Optional[str] = typer.Option(None, '--until', help='Data final. Default: hoje.'),
    completo: bool = typer.Option(
        False, '--completo', help='Inclui código, ISIN, mínimos, máximos e corretagem.'
    ),
    fmt: Format = _FMT,
    output: Optional[Path] = _OUTPUT,
) -> None:
    with erro_de_uso():
        data = tesouro.negociacoes(titulo, vencimento, parse_date(since), parse_date(until))
    if not completo:
        data = data[_RESUMO]
    titulo_tabela = 'Negociações no mercado secundário'
    opcionais = [c for c in reversed(data.columns) if c not in _RESUMO]
    if data['data'].nunique() == 1:
        titulo_tabela += f' — {data["data"].iloc[0]}'
        opcionais.append('data')
    emit(
        data,
        fmt=fmt,
        output=output,
        title=titulo_tabela,
        opcionais=[*opcionais, 'operacoes', 'quantidade', 'pu_med'],
    )
