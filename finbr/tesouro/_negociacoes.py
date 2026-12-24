"""Negócios com títulos públicos no mercado secundário, registrados no Selic (Banco Central)."""

from __future__ import annotations

import datetime
import io
import logging
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from .. import _cache
from ._comum import baixar, data_iso, filtrar_vencimento, simplificar

_URL = 'https://www4.bcb.gov.br/pom/demab/negociacoes/download'
_PRIMEIRO_MES = (2003, 1)
_COLUNAS = {
    'DATA MOV': 'data',
    'SIGLA': 'titulo',
    'PARTE': 'parte',
    'VENCIMENTO': 'vencimento',
    'CODIGO': 'codigo',
    'CODIGO ISIN': 'isin',
    'EMISSAO': 'emissao',
    'NUM DE OPER': 'operacoes',
    'QUANT NEGOCIADA': 'quantidade',
    'VALOR NEGOCIADO': 'volume',
    'PU MIN': 'pu_min',
    'PU MED': 'pu_med',
    'PU MAX': 'pu_max',
    'PU LASTRO': 'pu_lastro',
    'VALOR PAR': 'valor_par',
    'TAXA MIN': 'taxa_min',
    'TAXA MED': 'taxa_med',
    'TAXA MAX': 'taxa_max',
    'NUM OPER COM CORRETAGEM': 'operacoes_corretagem',
    'QUANT NEG COM CORRETAGEM': 'quantidade_corretagem',
}
_FECHAMENTO = datetime.timedelta(days=10)
_TAXAS = ['taxa_min', 'taxa_med', 'taxa_max']
_SIGLAS_ANTIGAS = {'NTNB': 'NTN-B', 'NTNC': 'NTN-C', 'NTND': 'NTN-D'}
_SIGLAS = ['LFT', 'LTN', 'NTN-B', 'NTN-C', 'NTN-F']
_PARTES = {'760197': 'cupom', '760198': 'principal', '950197': 'cupom', '950198': 'principal'}

logger = logging.getLogger(__name__)


def _meses(inicio: datetime.date, fim: datetime.date) -> list[tuple[int, int]]:
    primeiro = max((inicio.year, inicio.month), _PRIMEIRO_MES)
    indices = range(primeiro[0] * 12 + primeiro[1] - 1, fim.year * 12 + fim.month)
    return [(i // 12, i % 12 + 1) for i in indices]


def _ttl(ano: int, mes: int) -> float:
    """Um arquivo baixado depois do fechamento do mês vale para sempre; antes disso, 3 horas."""
    fechamento = datetime.datetime(ano + mes // 12, mes % 12 + 1, 1) + _FECHAMENTO
    return max(3 * _cache.HORA, (datetime.datetime.now() - fechamento).total_seconds())


def _baixar_mes(url: str) -> bytes:
    conteudo = baixar(url)
    if not zipfile.is_zipfile(io.BytesIO(conteudo)):
        raise requests.RequestException(f'bcb: {url} não devolveu um ZIP')
    return conteudo


def _ler(conteudo: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        with z.open(z.namelist()[0]) as f:
            df = pd.read_csv(f, sep=';', decimal=',', encoding='latin1', dtype={'CODIGO': str})
    df = df.reindex(columns=list(_COLUNAS)).rename(columns=_COLUNAS)
    financeiro = (df['quantidade'] * df['pu_med']).round(2)
    return df.assign(
        data=data_iso(df['data']),
        titulo=df['titulo'].replace(_SIGLAS_ANTIGAS),
        parte=df['codigo'].map(_PARTES).fillna('inteiro'),
        vencimento=data_iso(df['vencimento']),
        emissao=data_iso(df['emissao']),
        volume=df['volume'].astype(float).fillna(financeiro),
        **df[_TAXAS].div(100).round(8),
    )


def _mes(ano: int, mes: int) -> pd.DataFrame | None:
    nome = f'NegT{ano}{mes:02d}.ZIP'
    url = f'{_URL}/{nome}'
    try:
        conteudo = _cache.obter(f'tesouro/{nome}', _ttl(ano, mes), lambda: _baixar_mes(url))
    except requests.HTTPError as e:
        if e.response is None or e.response.status_code != 404:
            raise
        logger.info('bcb: sem arquivo de negociações para %d-%02d', ano, mes)
        return None
    df = _ler(conteudo)
    logger.debug('bcb: %s com %d linhas, até %s', nome, len(df), df['data'].max())
    return df


def _periodo(inicio: datetime.date, fim: datetime.date) -> pd.DataFrame:
    meses = _meses(inicio, fim)
    with ThreadPoolExecutor(4) as pool:
        lidos = [df for df in pool.map(lambda m: _mes(*m), meses) if df is not None]
    if not lidos:
        raise ValueError(f'sem negociações publicadas pelo Banco Central entre {inicio} e {fim}')
    df = pd.concat(lidos, ignore_index=True)
    return df[df['data'].between(inicio.isoformat(), fim.isoformat())]


def _ultimo_dia(ate: datetime.date) -> pd.DataFrame:
    """Negócios do último dia publicado até `ate`, que pode estar no arquivo do mês anterior."""
    for ano, mes in reversed(_meses(ate - datetime.timedelta(days=45), ate)):
        df = _mes(ano, mes)
        if df is None:
            continue
        df = df[df['data'] <= ate.isoformat()]
        if not df.empty:
            return df[df['data'] == df['data'].max()]
    raise ValueError(f'sem negociações publicadas pelo Banco Central até {ate}')


def _filtrar_titulo(df: pd.DataFrame, titulo: str) -> pd.DataFrame:
    termo = simplificar(titulo)
    sigla = termo.removesuffix('principal')
    siglas = sorted({*df['titulo'], *_SIGLAS})
    encontrada = next((s for s in siglas if simplificar(s) == sigla), None)
    if encontrada is None:
        raise ValueError(f'título {titulo!r} não encontrado. Siglas: {", ".join(siglas)}')
    df = df[df['titulo'] == encontrada]
    return df[df['parte'] == 'principal'] if termo != sigla else df


def negociacoes(
    titulo: str | None = None,
    vencimento: int | str | datetime.date | None = None,
    data_inicio: datetime.date | None = None,
    data_fim: datetime.date | None = None,
) -> pd.DataFrame:
    """Negócios diários com títulos públicos federais no mercado secundário, desde janeiro de 2003.

    `titulo` é a sigla: LTN, LFT, NTN-B, NTN-B Principal, NTN-F, NTN-C. `vencimento` aceita ano,
    mês (AAAA-MM) ou dia (AAAA-MM-DD). Sem `data_inicio`, traz só o último dia publicado (até
    `data_fim`, se informada); em geral, o dia útil anterior.

    Uma linha por dia e papel. NTN-B e NTN-F também são negociadas desmembradas: `parte` diz se a
    linha é do título inteiro, só do principal ou de um cupom de juros. `volume` é em reais; o
    Banco Central deixou de publicá-lo, então nos arquivos recentes é quantidade × PU médio
    (vazio quando não há PU).
    As taxas são ao ano, em fração, e só existem para LTN e LFT (nesta, sobre a Selic).
    Colunas: data, titulo, parte, vencimento, codigo, isin, emissao, operacoes, quantidade, volume,
    pu_min, pu_med, pu_max, pu_lastro, valor_par, taxa_min, taxa_med, taxa_max,
    operacoes_corretagem, quantidade_corretagem.
    """
    data_fim = data_fim or datetime.date.today()
    if data_inicio is None:
        df = _ultimo_dia(data_fim)
    elif data_inicio > data_fim:
        raise ValueError(f'data inicial {data_inicio} depois da final {data_fim}')
    else:
        df = _periodo(data_inicio, data_fim)

    if titulo is not None:
        df = _filtrar_titulo(df, titulo)
    if vencimento is not None and not df.empty:
        df = filtrar_vencimento(df, vencimento)
    if df.empty:
        logger.warning('bcb: sem negócios de %s no período pedido', titulo or 'títulos públicos')

    logger.info('bcb: %d linhas de negociações em %d dias', len(df), df['data'].nunique())
    return df.sort_values(['data', 'titulo', 'vencimento', 'codigo'], ignore_index=True)
