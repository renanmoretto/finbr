"""Preços e taxas do Tesouro Direto (Tesouro Transparente, Tesouro Nacional)."""

from __future__ import annotations

import datetime
import io
import logging

import pandas as pd
import requests

from .. import _cache
from ._comum import baixar, data_iso, filtrar_vencimento, simplificar

_URL = (
    'https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3'
    '/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv'
)
_COLUNAS = {
    'Data Base': 'data',
    'Tipo Titulo': 'titulo',
    'Data Vencimento': 'vencimento',
    'Taxa Compra Manha': 'taxa_compra',
    'Taxa Venda Manha': 'taxa_venda',
    'PU Compra Manha': 'pu_compra',
    'PU Venda Manha': 'pu_venda',
    'PU Base Manha': 'pu_base',
}
_TAXAS = ['taxa_compra', 'taxa_venda']
_PUS = ['pu_compra', 'pu_venda', 'pu_base']
_RENDA = 'Tesouro Renda+ Aposentadoria Extra'
_EDUCA = 'Tesouro Educa+'
_ANOS_DE_RENDA = {_RENDA: 19, _EDUCA: 4}
_SIGLAS = {
    'lft': ['Tesouro Selic'],
    'ltn': ['Tesouro Prefixado'],
    'ntnf': ['Tesouro Prefixado com Juros Semestrais'],
    'ntnb': ['Tesouro IPCA+ com Juros Semestrais'],
    'ntnbprincipal': ['Tesouro IPCA+'],
    'ntnb1': [_RENDA, _EDUCA],
    'ntnc': ['Tesouro IGPM+ com Juros Semestrais'],
}

logger = logging.getLogger(__name__)


def _baixar_precos() -> bytes:
    conteudo = baixar(_URL)
    if not conteudo.startswith(b'Tipo Titulo;'):
        raise requests.RequestException('tesouro: o arquivo de preços veio em formato inesperado')
    return conteudo


def _precos() -> pd.DataFrame:
    conteudo = _cache.obter('tesouro/precotaxatesourodireto.csv', 3 * _cache.HORA, _baixar_precos)
    df = pd.read_csv(io.BytesIO(conteudo), sep=';', decimal=',').rename(columns=_COLUNAS)
    df = df[list(_COLUNAS.values())]

    pus = df[_PUS].mask(df[_PUS] == 0)
    sem_preco = pus.isna().all(axis=1)
    taxas = df[_TAXAS].mask(sem_preco).div(100).round(6)
    df = df.assign(data=data_iso(df['data']), vencimento=data_iso(df['vencimento']), **taxas, **pus)
    logger.info(
        'tesouro: %d preços de %s a %s, %d sem preço',
        len(df),
        df['data'].min(),
        df['data'].max(),
        sem_preco.sum(),
    )
    return df


def _tipos(titulo: str, disponiveis: list[str]) -> list[str]:
    """Tipos do Tesouro Direto que correspondem a uma sigla (NTN-B) ou a parte do nome (ipca)."""
    termo = simplificar(titulo)
    if termo in _SIGLAS:
        tipos = [t for t in _SIGLAS[termo] if t in disponiveis]
    else:
        tipos = [t for t in disponiveis if termo and termo in simplificar(t)]
    if not tipos:
        raise ValueError(
            f'título {titulo!r} não encontrado no Tesouro Direto. '
            f'Disponíveis: {", ".join(disponiveis)}'
        )
    logger.debug('tesouro: %r corresponde a %s', titulo, tipos)
    return tipos


def _nomes(df: pd.DataFrame) -> pd.Series:
    anos = df['vencimento'].str[:4].astype(int) - df['titulo'].map(_ANOS_DE_RENDA).fillna(0)
    return df['titulo'] + ' ' + anos.astype(int).astype(str)


def titulos(
    titulo: str | None = None, vencimento: int | str | datetime.date | None = None
) -> pd.DataFrame:
    """Taxas e preços mais recentes dos títulos do Tesouro Direto.

    `titulo` aceita parte do nome ('ipca', 'prefixado', 'selic') ou a sigla ('NTN-B', 'LTN').
    `vencimento` aceita ano, mês (AAAA-MM) ou dia (AAAA-MM-DD).

    São os preços da manhã do último dia publicado, em geral o dia útil anterior. Compra é o lado
    de quem investe; venda, o de quem resgata antes do vencimento. As taxas são ao ano, em fração
    (0.1379 = 13,79%): nominal nos prefixados, acima da inflação nos IPCA+ e IGPM+, e acima da
    Selic no Tesouro Selic. `nome` traz o ano usado na venda do título, que no Renda+ e no Educa+
    é o do início dos pagamentos, e não o do vencimento.
    Colunas: data, titulo, nome, vencimento, taxa_compra, taxa_venda, pu_compra, pu_venda, pu_base.
    """
    df = _precos()
    df = df[df['data'] == df['data'].max()]
    if titulo is not None:
        df = df[df['titulo'].isin(_tipos(titulo, sorted(df['titulo'].unique())))]
    if vencimento is not None:
        df = filtrar_vencimento(df, vencimento)

    df = df.sort_values(['titulo', 'vencimento'], ignore_index=True)
    df.insert(2, 'nome', _nomes(df))
    logger.info('tesouro: %d títulos em %s', len(df), df['data'].iloc[0])
    return df


def historico(
    titulo: str,
    vencimento: int | str | datetime.date,
    data_inicio: datetime.date | None = None,
    data_fim: datetime.date | None = None,
) -> pd.DataFrame:
    """Taxas e preços diários de um título do Tesouro Direto, desde dezembro de 2004.

    Aceita os mesmos valores de `titulos`, inclusive títulos já vencidos, mas precisa chegar a um
    título só: um nome exato ('Tesouro IPCA+' ou 'IPCA+') ganha dos que apenas o contêm, e quando
    há mais de um vencimento no ano é preciso informar o mês ou o dia. Mesmas colunas e unidades de
    `titulos`; um preço que o Tesouro publica como zero vem vazio.
    """
    if data_inicio and data_fim and data_inicio > data_fim:
        raise ValueError(f'data inicial {data_inicio} depois da final {data_fim}')

    df = _precos()
    tipos = _tipos(titulo, sorted(df['titulo'].unique()))
    termo = simplificar(titulo).removeprefix('tesouro')
    exatos = [t for t in tipos if simplificar(t).removeprefix('tesouro') == termo]
    df = filtrar_vencimento(df[df['titulo'].isin(exatos or tipos)], vencimento)

    encontrados = (
        df[['titulo', 'vencimento']].drop_duplicates().sort_values(['titulo', 'vencimento'])
    )
    if len(encontrados) > 1:
        opcoes = '; '.join(f'{t} {v}' for t, v in encontrados.itertuples(index=False))
        raise ValueError(f'{titulo!r} com vencimento em {vencimento} é ambíguo: {opcoes}')

    primeira, ultima = df['data'].min(), df['data'].max()
    if data_inicio is not None:
        df = df[df['data'] >= data_inicio.isoformat()]
    if data_fim is not None:
        df = df[df['data'] <= data_fim.isoformat()]
    if df.empty:
        logger.warning('tesouro: período sem preços; o título tem de %s a %s', primeira, ultima)

    df = df.sort_values('data', ignore_index=True)
    df.insert(2, 'nome', _nomes(df))
    logger.info('tesouro: %d dias de %s', len(df), ' '.join(encontrados.iloc[0]))
    return df
