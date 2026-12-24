from __future__ import annotations

import json
import logging
from functools import partial

from .. import _cache, _listados

_get = partial(_listados.get, 'fundsListedProxy/Search')

logger = logging.getLogger(__name__)


def _baixar_lista() -> bytes:
    fundos = _listados.paginado(_get, 'GetListFunds', {'language': 'pt-br', 'typeFund': 'FII'})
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
