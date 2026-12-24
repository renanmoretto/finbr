"""BDRs (recibos de ativos estrangeiros negociados na B3): cadastro da B3 e liquidez pelo COTAHIST."""

from __future__ import annotations

import logging
import re

from ..b3 import cotahist
from . import _b3

PREGOES = 21

logger = logging.getLogger(__name__)

_TIPOS = {
    'DRN': 'BDR não patrocinado',
    'DRE': 'BDR de ETF',
    'DR1': 'BDR patrocinado nível I',
    'DR2': 'BDR patrocinado nível II',
    'DR3': 'BDR patrocinado nível III',
}


def cadastro(ticker: str) -> dict:
    """Nome, tipo, ISIN, banco depositário e site de um BDR, segundo a B3."""
    ticker = ticker.strip().upper()
    if not re.fullmatch(r'[A-Z0-9]{4}\d{2}', ticker):
        raise ValueError(f'ticker de BDR inválido: {ticker!r}. Exemplo: AAPL34')
    empresa = _b3.empresa(ticker[:4])
    if empresa is None:
        raise ValueError(f'{ticker} não encontrado entre os BDRs da B3')

    detalhe = _b3.detalhe(ticker[:4], empresa['codeCVM'])
    isins = {c['code']: c['isin'] for c in detalhe.get('otherCodes') or []}
    if isins and ticker not in isins:
        raise ValueError(f'{ticker} não existe; na B3 esse BDR é {", ".join(isins)}')

    tipo = empresa['typeBDR']
    out = {
        'ticker': ticker,
        'nome': empresa['companyName'].strip(),
        'tipo': tipo,
        'descricao': _TIPOS.get(tipo),
        'isin': isins.get(ticker),
        'banco_depositario': (detalhe.get('institutionPreferred') or '').strip() or None,
        'site': (detalhe.get('website') or '').strip() or None,
    }
    logger.debug('bdr: %s -> %s (%s)', ticker, out['nome'], tipo)
    return out


def liquidez(ticker: str, pregoes: int = PREGOES) -> dict:
    """Volume, negócios e spread de um BDR nos últimos pregões, segundo o COTAHIST.

    As médias dividem por todos os pregões do período, inclusive os sem negócio. O spread é
    uma fração do preço médio (0.004 = 0,4%) e vem das melhores ofertas no fechamento de cada
    pregão com negócio; não é uma média ao longo do dia.
    """
    ticker = ticker.strip().upper()
    df, datas = cotahist.get_ultimos([ticker], pregoes)
    out = {
        'data': None,
        'fechamento': None,
        'pregoes': len(datas),
        'pregoes_com_negocio': len(df),
        'volume_medio': round(float(df['VOLUME_TOTAL_NEGOCIADO'].sum()) / len(datas), 2),
        'negocios_medio': round(int(df['NUMERO_DE_NEGOCIOS'].sum()) / len(datas), 1),
        'spread_fechamento_mediano': None,
        'spread_fechamento_maximo': None,
    }
    if df.empty:
        logger.warning('bdr: %s sem negócios de %s a %s', ticker, datas[0], datas[-1])
        return out

    ultimo = df.iloc[-1]
    out['data'] = ultimo['DATA_DO_PREGAO'].date().isoformat()
    out['fechamento'] = float(ultimo['PRECO_ULTIMO_NEGOCIO'])

    compra, venda = df['PRECO_MELHOR_OFERTA_DE_COMPRA'], df['PRECO_MELHOR_OFERTA_DE_VENDAS']
    spread = ((venda - compra) / ((venda + compra) / 2))[(compra > 0) & (venda >= compra)]
    if len(spread) < len(df):
        logger.info('bdr: %s sem as duas ofertas em %d pregões', ticker, len(df) - len(spread))
    if not spread.empty:
        out['spread_fechamento_mediano'] = round(float(spread.median()), 6)
        out['spread_fechamento_maximo'] = round(float(spread.max()), 6)
    logger.debug('bdr: %s liquidez -> %s', ticker, out)
    return out


def info(ticker: str) -> dict:
    """Cadastro do BDR e a liquidez dos últimos 21 pregões."""
    dados = cadastro(ticker)
    return {**dados, **liquidez(dados['ticker'])}
