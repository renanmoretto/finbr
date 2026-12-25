from __future__ import annotations

import json
import logging
import re
from functools import partial

from .. import _cache, _listados

_get = partial(_listados.get, 'listedCompaniesProxy/CompanyCall')

logger = logging.getLogger(__name__)


def emissor(codigo: str) -> dict | None:
    """CNPJ (só dígitos) e nome da companhia pelas 4 letras do ticker, ou None se a B3 não a lista."""
    if not re.fullmatch(r'[A-Z0-9]{4}', codigo):
        return None

    def baixar() -> bytes:
        parametros = {'language': 'pt-br', 'company': codigo}
        return json.dumps(
            _listados.paginado(_get, 'GetInitialCompanies', parametros, aceita_vazio=True)
        ).encode()

    achados = json.loads(_cache.obter(f'b3/emissor_{codigo}.json', 24 * _cache.HORA, baixar))
    achado = next((e for e in achados if e['issuingCompany'].strip().upper() == codigo), None)
    if achado is None:
        logger.info('b3: %s não está na lista de companhias', codigo)
        return None
    return {'cnpj': achado['cnpj'].zfill(14), 'nome': achado['companyName'].strip()}
