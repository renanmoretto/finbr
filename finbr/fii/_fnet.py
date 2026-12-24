from __future__ import annotations

import datetime
import logging

import requests

from .. import _cache
from .._http import USER_AGENT

_URL = 'https://fnet.bmfbovespa.com.br/fnet/publico'
_POR_PAGINA = 200
_INDISPONIVEL = 'não está disponível para visualização'.encode()

logger = logging.getLogger(__name__)


def link(id_documento: int) -> str:
    return f'{_URL}/exibirDocumento?id={id_documento}'


def listar(
    cnpj: str, inicio: datetime.date | None = None, fim: datetime.date | None = None
) -> list[dict]:
    """Documentos do fundo no FNET, do último entregue ao primeiro."""
    documentos: list[dict] = []
    while True:
        parametros = {
            'd': 1,
            's': len(documentos),
            'l': _POR_PAGINA,
            'o[0][dataEntrega]': 'desc',
            'tipoFundo': 1,
            'cnpjFundo': ''.join(c for c in cnpj if c.isdigit()),
            'idCategoriaDocumento': 0,
            'idTipoDocumento': 0,
            'idEspecieDocumento': 0,
        }
        if inicio is not None:
            parametros['dataInicial'] = inicio.strftime('%d/%m/%Y')
        if fim is not None:
            parametros['dataFinal'] = fim.strftime('%d/%m/%Y')
        response = requests.get(
            f'{_URL}/pesquisarGerenciadorDocumentosDados',
            params=parametros,
            headers={'User-Agent': USER_AGENT},
            timeout=60,
        )
        response.raise_for_status()
        pagina = response.json()
        documentos += pagina['data']
        logger.debug('fnet: %s %d de %d', cnpj, len(documentos), pagina['recordsFiltered'])
        if not pagina['data'] or len(documentos) >= pagina['recordsFiltered']:
            return documentos


def baixar(id_documento: int) -> bytes:
    """Conteúdo de um documento: PDF ou, nos informes estruturados, HTML."""

    def buscar() -> bytes:
        url = link(id_documento)
        logger.info('fnet: baixando %s', url)
        response = requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=300)
        response.raise_for_status()
        if not response.content or _INDISPONIVEL in response.content:
            raise ValueError(f'documento {id_documento} não está disponível no FNET')
        logger.debug('fnet: documento %d (%d bytes)', id_documento, len(response.content))
        return response.content

    return _cache.obter(f'fnet/{id_documento}', None, buscar)
