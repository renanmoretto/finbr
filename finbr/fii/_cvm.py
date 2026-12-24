from __future__ import annotations

import datetime
import io
import logging
import zipfile
from typing import Literal

import pandas as pd

from .. import _cache
from ..cvm import _download, _ler_csv, _ttl

_URL = 'https://dados.cvm.gov.br/dados/FII/DOC'

logger = logging.getLogger(__name__)

Informe = Literal['mensal', 'trimestral']


def _zip(informe: Informe, ano: int) -> zipfile.ZipFile | None:
    nome = f'inf_{informe}_fii_{ano}.zip'
    url = f'{_URL}/INF_{informe.upper()}/DADOS/{nome}'
    try:
        conteudo = _cache.obter(f'cvm/{nome}', _ttl(ano), lambda: _download(url))
    except FileNotFoundError:
        logger.debug('cvm: %s não existe', url)
        return None
    return zipfile.ZipFile(io.BytesIO(conteudo))


def tabela(informe: Informe, nome: str, ano: int) -> pd.DataFrame:
    """Uma tabela do informe de todos os fundos no ano, com `CNPJ` e `Nome` no lugar dos nomes que mudaram."""
    z = _zip(informe, ano)
    arquivo = f'inf_{informe}_fii_{nome}_{ano}.csv'
    if z is None or arquivo not in z.namelist():
        logger.debug('cvm: %s indisponível', arquivo)
        return pd.DataFrame()
    return _ler_csv(z, arquivo).rename(
        columns={
            'CNPJ_Fundo': 'CNPJ',
            'CNPJ_Fundo_Classe': 'CNPJ',
            'Nome_Fundo': 'Nome',
            'Nome_Fundo_Classe': 'Nome',
        }
    )


def do_fundo(informe: Informe, nome: str, anos: range, cnpj: str) -> pd.DataFrame:
    """Linhas do fundo na última versão de cada data de referência, em ordem de data."""
    frames = []
    for ano in anos:
        df = tabela(informe, nome, ano)
        if not df.empty:
            frames.append(df[df['CNPJ'] == cnpj])
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    versao = df['Versao'].astype(int)
    df = df[versao == versao.groupby(df['Data_Referencia']).transform('max')]
    return df.sort_values('Data_Referencia', kind='stable').reset_index(drop=True)


def datas(informe: Informe, anos: range, cnpj: str) -> list[str]:
    geral = do_fundo(informe, 'geral', anos, cnpj)
    return [] if geral.empty else sorted(geral['Data_Referencia'].unique())


def por_isin(codigo: str) -> dict | None:
    """CNPJ e nome pelas 4 letras do ticker no ISIN informado pelo fundo à CVM.

    Alguns fundos informam o ISIN de outro; nesses casos vale o negociado em bolsa mais recente.
    """
    hoje = datetime.date.today()
    for ano in (hoje.year, hoje.year - 1):
        df = tabela('mensal', 'geral', ano)
        if df.empty:
            continue
        df = df[df['Codigo_ISIN'].fillna('').str.upper().str[2:6] == codigo]
        if df.empty:
            continue
        candidatos = df['CNPJ'].nunique()
        df = df.assign(bolsa=df['Mercado_Negociacao_Bolsa'] == 'S')
        linha = df.sort_values(['bolsa', 'Data_Referencia'], kind='stable').iloc[-1]
        if candidatos > 1:
            logger.warning(
                'cvm: %d fundos informam ISIN com %s; usando %s (%s)',
                candidatos,
                codigo,
                linha['Nome'],
                linha['CNPJ'],
            )
        return {'cnpj': linha['CNPJ'], 'nome': linha['Nome']}
    return None
