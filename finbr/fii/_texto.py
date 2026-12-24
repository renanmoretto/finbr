from __future__ import annotations

import io
import logging
import re

from bs4 import BeautifulSoup
from pypdf import PdfReader
from pypdf.errors import PyPdfError

_BLOCOS = ['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'table']

logger = logging.getLogger(__name__)


def _linhas(texto: str) -> list[str]:
    linhas = (re.sub(r'\s+', ' ', linha).strip() for linha in texto.split('\n'))
    return [linha for linha in linhas if linha]


def _pdf(conteudo: bytes) -> list[str]:
    try:
        paginas = [pagina.extract_text() for pagina in PdfReader(io.BytesIO(conteudo)).pages]
    except PyPdfError as e:
        raise ValueError(f'não foi possível ler o PDF: {e}') from e
    return ['\n'.join(linha.rstrip() for linha in p.splitlines()).strip() for p in paginas]


def _html(conteudo: bytes) -> str:
    sopa = BeautifulSoup(conteudo, 'html.parser')
    for tag in sopa(['script', 'style', 'title']):
        tag.decompose()
    for trecho in sopa.find_all(string=True):
        trecho.replace_with(re.sub(r'\s+', ' ', trecho))
    for tag in sopa.find_all('br'):
        tag.replace_with('\n')
    for tag in sopa.find_all(_BLOCOS):
        tag.append('\n')
    for tr in reversed(sopa.find_all('tr')):
        celulas = [_linhas(c.get_text()) for c in tr.find_all(['td', 'th'], recursive=False)]
        celulas = [c for c in celulas if c]
        if len(celulas) == 1:
            texto = '\n'.join(celulas[0])
        else:
            texto = ' | '.join('; '.join(c) for c in celulas)
        tr.replace_with(f'\n{texto}\n')
    return '\n'.join(_linhas(sopa.get_text()))


def paginas(conteudo: bytes) -> list[str]:
    """Texto de cada página de um PDF; documentos em HTML viram uma página só."""
    inicio = conteudo[:1024].removeprefix(b'\xef\xbb\xbf').lstrip()
    if inicio.startswith(b'%PDF'):
        out = _pdf(conteudo)
    elif inicio.startswith(b'<'):
        out = [_html(conteudo)]
    else:
        raise ValueError('formato de documento não suportado (só PDF e HTML)')
    logger.debug('texto: %d páginas, %d caracteres', len(out), sum(map(len, out)))
    return out
