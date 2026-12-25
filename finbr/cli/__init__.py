"""CLI do finbr — dados do mercado financeiro brasileiro no terminal."""

from __future__ import annotations

import typer

from . import (
    _acao,
    _b3,
    _bdr,
    _cache,
    _di1,
    _dus,
    _fii,
    _fundo,
    _indice,
    _macro,
    _screener,
    _tesouro,
)
from ._json import GrupoRaiz

app = typer.Typer(
    name='finbr',
    cls=GrupoRaiz,
    help='finbr — dados do mercado financeiro brasileiro no terminal. '
    'Todo comando aceita --json (o mesmo que -f json).',
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode='rich',
)

app.add_typer(_acao.app, name='acao', help='Dados de ações (preço, fundamentos, dividendos).')
app.add_typer(
    _fii.app,
    name='fii',
    help='Fundos imobiliários (informes da CVM, proventos, documentos, relatórios).',
)
app.add_typer(
    _fundo.app,
    name='fundo',
    help='Fundos de investimento (busca por nome, cotas, rentabilidade, carteira).',
)
app.add_typer(_bdr.app, name='bdr', help='BDRs (cadastro na B3, liquidez, preços).')
app.add_typer(_indice.app, name='indice', help='Preços e composição de índices da B3.')
app.add_typer(_macro.app, name='macro', help='Indicadores macro (CDI, SELIC, IPCA, séries SGS).')
app.add_typer(
    _tesouro.app,
    name='tesouro',
    help='Títulos públicos (taxas, preços, negociações).',
)
app.add_typer(_di1.app, name='di1', help='Contratos futuros de DI1.')
app.add_typer(_b3.app, name='b3', help='Dados direto da B3 (cotahist, notícias).')
app.add_typer(
    _cache.app,
    name='cache',
    help='Cache em disco dos downloads (COTAHIST, SGS, CVM, FIIs, fundos, BDRs, Tesouro).',
)
app.add_typer(_dus.app, name='dus', help='Utilitários de dias úteis (calendário B3).')
app.command('screener', help='Screener de ações da B3.')(_screener.screener)


if __name__ == '__main__':
    app()
