from __future__ import annotations

import json
import logging
from functools import partial

from .. import _cache, _listados

_get = partial(_listados.get, 'listedCompaniesProxy/CompanyCall')

logger = logging.getLogger(__name__)


def _baixar_lista() -> bytes:
    return json.dumps(_listados.paginado(_get, 'GetCompaniesBDR', {'language': 'pt-br'})).encode()


def lista() -> list[dict]:
    return json.loads(_cache.obter('b3/bdrs.json', 24 * _cache.HORA, _baixar_lista))


def empresa(codigo: str) -> dict | None:
    """Registro da lista de BDRs da B3 pelas 4 letras do ticker, ou None se não estiver nela."""
    achada = next((e for e in lista() if e['issuingCompany'].strip().upper() == codigo), None)
    if achada is None:
        logger.debug('b3: %s não está na lista de BDRs', codigo)
    return achada


def detalhe(codigo: str, codigo_cvm: str) -> dict:
    """Códigos de negociação, banco depositário e site; vazio quando a B3 não tem o registro."""

    def baixar() -> bytes:
        parametros = {'codeCVM': codigo_cvm, 'language': 'pt-br'}
        return json.dumps(_get('GetDetail', parametros)).encode()

    registro = json.loads(_cache.obter(f'b3/bdr_{codigo}.json', 24 * _cache.HORA, baixar))
    if not registro or not registro.get('code'):
        logger.warning('b3: %s está na lista de BDRs, mas sem o cadastro detalhado', codigo)
        return {}
    return registro
