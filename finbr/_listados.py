"""Cliente do site de empresas e fundos listados da B3 (sistemaswebb3-listados.b3.com.br)."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any, Callable

import requests

from ._http import USER_AGENT

_URL = 'https://sistemaswebb3-listados.b3.com.br'
_POR_PAGINA = 120

logger = logging.getLogger(__name__)


def get(caminho: str, metodo: str, parametros: dict) -> Any:
    codificado = base64.b64encode(json.dumps(parametros).encode()).decode()
    logger.debug('b3: %s %s', metodo, parametros)
    response = requests.get(
        f'{_URL}/{caminho}/{metodo}/{codificado}', headers={'User-Agent': USER_AGENT}, timeout=60
    )
    response.raise_for_status()
    if not response.content:
        raise requests.RequestException(f'b3: {metodo} devolveu resposta vazia')
    return response.json()


def paginado(
    buscar: Callable[[str, dict], dict],
    metodo: str,
    parametros: dict,
    aceita_vazio: bool = False,
) -> list[dict]:
    """Junta os resultados de todas as páginas de `metodo`."""
    resultados: list[dict] = []
    pagina, total = 1, 1
    while pagina <= total:
        dados = buscar(metodo, {**parametros, 'pageNumber': pagina, 'pageSize': _POR_PAGINA})
        resultados += dados['results']
        total = dados['page']['totalPages']
        pagina += 1
    if not resultados and not aceita_vazio:
        raise requests.RequestException(f'b3: {metodo} devolveu lista vazia')
    logger.info('b3: %s -> %d registros', metodo, len(resultados))
    return resultados
