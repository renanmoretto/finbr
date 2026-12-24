from __future__ import annotations

import base64
import json
import logging

import requests

from .. import _cache
from .._http import USER_AGENT

_URL = 'https://sistemaswebb3-listados.b3.com.br/fundsListedProxy/Search'
_POR_PAGINA = 120

logger = logging.getLogger(__name__)


def _get(metodo: str, parametros: dict) -> dict:
    codificado = base64.b64encode(json.dumps(parametros).encode()).decode()
    logger.debug('b3: %s %s', metodo, parametros)
    response = requests.get(
        f'{_URL}/{metodo}/{codificado}', headers={'User-Agent': USER_AGENT}, timeout=60
    )
    response.raise_for_status()
    if not response.content:
        raise requests.RequestException(f'b3: {metodo} devolveu resposta vazia')
    return response.json()


def _baixar_lista() -> bytes:
    fundos: list[dict] = []
    pagina, total = 1, 1
    while pagina <= total:
        dados = _get(
            'GetListFunds',
            {
                'language': 'pt-br',
                'typeFund': 'FII',
                'pageNumber': pagina,
                'pageSize': _POR_PAGINA,
            },
        )
        fundos += dados['results']
        total = dados['page']['totalPages']
        pagina += 1
    if not fundos:
        raise requests.RequestException('b3: lista de FIIs vazia')
    logger.info('b3: %d FIIs listados', len(fundos))
    return json.dumps(fundos).encode()


def lista() -> list[dict]:
    return json.loads(_cache.obter('b3/fiis.json', 24 * _cache.HORA, _baixar_lista))


def detalhe(codigo: str) -> dict | None:
    """Cadastro do FII na B3 pelas 4 letras do ticker, ou None se não estiver listado."""
    fundo = next((f for f in lista() if (f['acronym'] or '').strip().upper() == codigo), None)
    if fundo is None:
        logger.debug('b3: %s não está na lista de FIIs', codigo)
        return None

    def baixar() -> bytes:
        parametros = {
            'language': 'pt-br',
            'idFNET': fundo['id'],
            'idCEM': fundo['acronym'],
            'typeFund': 'FII',
        }
        return json.dumps(_get('GetDetailFund', parametros)).encode()

    return json.loads(_cache.obter(f'b3/fii_{codigo}.json', 24 * _cache.HORA, baixar))
