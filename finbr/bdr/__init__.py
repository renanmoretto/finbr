"""BDRs (recibos de ativos estrangeiros negociados na B3): cadastro da B3."""

from __future__ import annotations

import logging
import re

from . import _b3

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
