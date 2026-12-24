"""Download e filtros compartilhados pelas fontes de títulos públicos."""

from __future__ import annotations

import datetime
import logging
import re
import time

import pandas as pd
import requests
from unidecode import unidecode

from .._http import USER_AGENT

logger = logging.getLogger(__name__)

_ESPERAS = (3, 10)
_VENCIMENTO = re.compile(r'\d{4}(-\d{2}){0,2}')


def _get(url: str) -> requests.Response:
    for espera in _ESPERAS:
        try:
            return requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=120)
        except (requests.ConnectionError, requests.Timeout) as e:
            logger.warning('tesouro: conexão falhou (%s); nova tentativa em %ds', e, espera)
            time.sleep(espera)
    return requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=120)


def baixar(url: str) -> bytes:
    logger.info('tesouro: baixando %s', url)
    response = _get(url)
    response.raise_for_status()
    logger.debug('tesouro: %s (%d bytes)', url, len(response.content))
    return response.content


def simplificar(texto: str) -> str:
    """'Tesouro IPCA+' -> 'tesouroipca'; 'NTN-B' -> 'ntnb'."""
    return re.sub(r'[^a-z0-9]', '', unidecode(texto).lower())


def data_iso(coluna: pd.Series) -> pd.Series:
    """'23/12/2026' -> '2026-12-23'."""
    return coluna.str[6:] + '-' + coluna.str[3:5] + '-' + coluna.str[:2]


def filtrar_vencimento(df: pd.DataFrame, vencimento: int | str | datetime.date) -> pd.DataFrame:
    """Linhas que vencem no ano (2035), no mês ('2035-05') ou no dia ('2035-05-15')."""
    prefixo = str(vencimento).strip()
    if not _VENCIMENTO.fullmatch(prefixo):
        raise ValueError(f'vencimento inválido: {prefixo!r}. Use AAAA, AAAA-MM ou AAAA-MM-DD')
    out = df[df['vencimento'].str.startswith(prefixo)]
    if out.empty:
        opcoes = ', '.join(sorted(df['vencimento'].unique()))
        raise ValueError(f'sem vencimento em {prefixo}. Disponíveis: {opcoes or "nenhum"}')
    return out
