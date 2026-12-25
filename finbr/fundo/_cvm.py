"""Arquivos de fundos da CVM: cadastro, informe diário e composição da carteira (CDA)."""

from __future__ import annotations

import io
import logging
import zipfile

import polars as pl

from .. import _cache
from ..cvm import _DIA, _download

_URL = 'https://dados.cvm.gov.br/dados/FI'
logger = logging.getLogger(__name__)

_NOMES_ANTIGOS = {
    'CNPJ_FUNDO': 'CNPJ_FUNDO_CLASSE',
    'CNPJ_FUNDO_COTA': 'CNPJ_FUNDO_CLASSE_COTA',
    'NM_FUNDO_COTA': 'NM_FUNDO_CLASSE_SUBCLASSE_COTA',
}


def _ler(z: zipfile.ZipFile, nome: str) -> pl.DataFrame:
    df = pl.read_csv(
        z.read(nome),
        separator=';',
        encoding='latin-1',
        quote_char=None,
        infer_schema=False,
    )
    logger.debug('cvm: %s com %d linhas', nome, df.height)
    return df.rename({c: _NOMES_ANTIGOS[c] for c in df.columns if c in _NOMES_ANTIGOS})


def cadastro() -> dict[str, pl.DataFrame]:
    """Tabelas `fundo`, `classe` e `subclasse` do registro de fundos, com CNPJs só com dígitos."""
    nome = 'registro_fundo_classe.zip'
    url = f'{_URL}/CAD/DADOS/{nome}'
    conteudo = _cache.obter(f'cvm/{nome}', _DIA, lambda: _download(url))
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    return {t: _ler(z, f'registro_{t}.csv') for t in ('fundo', 'classe', 'subclasse')}
