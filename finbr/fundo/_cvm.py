"""Arquivos de fundos da CVM: cadastro, informe diário e composição da carteira (CDA)."""

from __future__ import annotations

import datetime
import io
import logging
import zipfile
from concurrent.futures import ThreadPoolExecutor

import polars as pl

from .. import _cache
from ..cvm import _DIA, _download

_URL = 'https://dados.cvm.gov.br/dados/FI'
_PARALELOS = 4
_MB = {'mensal': 10, 'anual': 60}
_AVISO_ARQUIVOS = 3

logger = logging.getLogger(__name__)

_PREFIXO = {'INF_DIARIO': 'inf_diario_fi', 'CDA': 'cda_fi'}
_ULTIMO_ANO_ANUAL = {'INF_DIARIO': 2020, 'CDA': 2022}
_PRIMEIRO_MES = {'INF_DIARIO': '2000-01', 'CDA': '2005-01'}

_ESQUEMA_DIARIO = {
    'data': pl.Date,
    'subclasse': pl.String,
    'cota': pl.Float64,
    'patrimonio': pl.Float64,
    'captacao': pl.Float64,
    'resgate': pl.Float64,
    'cotistas': pl.Int64,
}
_CAMPOS_DIARIO = {
    'data': 'DT_COMPTC',
    'subclasse': 'ID_SUBCLASSE',
    'cota': 'VL_QUOTA',
    'patrimonio': 'VL_PATRIM_LIQ',
    'captacao': 'CAPTC_DIA',
    'resgate': 'RESG_DIA',
    'cotistas': 'NR_COTST',
}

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


def hoje() -> datetime.date:
    return datetime.date.today()


def soma_meses(mes: str, n: int) -> str:
    total = int(mes[:4]) * 12 + int(mes[5:7]) - 1 + n
    return f'{total // 12}-{total % 12 + 1:02d}'


def mes_de(data: datetime.date) -> str:
    return f'{data:%Y-%m}'


def meses_entre(inicio: str, fim: str) -> list[str]:
    meses = []
    while inicio <= fim:
        meses.append(inicio)
        inicio = soma_meses(inicio, 1)
    return meses


def _anual(doc: str, mes: str) -> bool:
    return int(mes[:4]) <= _ULTIMO_ANO_ANUAL[doc]


def _nome(doc: str, mes: str) -> str:
    periodo = mes[:4] if _anual(doc, mes) else mes.replace('-', '')
    return f'{_PREFIXO[doc]}_{periodo}.zip'


def _ttl(doc: str, mes: str) -> float:
    """Validade do arquivo do mês: a CVM reapresenta o último ano e abre as posições do CDA aos poucos."""
    atual = mes_de(hoje())
    if mes >= soma_meses(atual, -1):
        return 6 * _cache.HORA
    if mes >= soma_meses(atual, -12):
        return _DIA if doc == 'CDA' else 7 * _DIA
    return 90 * _DIA


def _zip(doc: str, mes: str) -> zipfile.ZipFile | None:
    nome = _nome(doc, mes)
    pasta = 'DADOS/HIST' if _anual(doc, mes) else 'DADOS'
    url = f'{_URL}/DOC/{doc}/{pasta}/{nome}'
    try:
        conteudo = _cache.obter(f'cvm/{nome}', _ttl(doc, mes), lambda: _download(url))
    except FileNotFoundError:
        logger.debug('cvm: %s não existe', url)
        return None
    return zipfile.ZipFile(io.BytesIO(conteudo))


def cadastro() -> dict[str, pl.DataFrame]:
    """Tabelas `fundo`, `classe` e `subclasse` do registro de fundos, com CNPJs só com dígitos."""
    nome = 'registro_fundo_classe.zip'
    url = f'{_URL}/CAD/DADOS/{nome}'
    conteudo = _cache.obter(f'cvm/{nome}', _DIA, lambda: _download(url))
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    return {t: _ler(z, f'registro_{t}.csv') for t in ('fundo', 'classe', 'subclasse')}


def _diario_do_arquivo(meses: list[str], cnpj: str) -> list[pl.DataFrame]:
    z = _zip('INF_DIARIO', meses[0])
    if z is None:
        logger.info('cvm: informe diário de %s ainda não publicado', meses[0])
        return []
    frames = []
    for mes in meses:
        nome = f'inf_diario_fi_{mes.replace("-", "")}.csv'
        if nome not in z.namelist():
            logger.debug('cvm: %s indisponível', nome)
            continue
        df = _ler(z, nome).filter(pl.col('CNPJ_FUNDO_CLASSE') == cnpj)
        if 'ID_SUBCLASSE' not in df.columns:
            df = df.with_columns(ID_SUBCLASSE=pl.lit(None, pl.String))
        frames.append(
            df.select(
                pl.col(origem).cast(_ESQUEMA_DIARIO[campo], strict=False).alias(campo)
                for campo, origem in _CAMPOS_DIARIO.items()
            )
        )
    return frames


def diario(cnpj: str, meses: list[str]) -> pl.DataFrame:
    """Cota, patrimônio, captação, resgate e cotistas por dia (e por subclasse) nos meses pedidos."""
    por_arquivo: dict[str, list[str]] = {}
    for mes in sorted(set(meses)):
        if mes >= _PRIMEIRO_MES['INF_DIARIO']:
            por_arquivo.setdefault(_nome('INF_DIARIO', mes), []).append(mes)
    logger.info('cvm: informe diário de %s em %d arquivo(s)', cnpj, len(por_arquivo))
    pasta = _cache.diretorio() / 'cvm'
    faltam = [
        ms[0] for n, ms in por_arquivo.items() if not (_cache.ativo() and (pasta / n).is_file())
    ]
    if len(faltam) > _AVISO_ARQUIVOS:
        mb = sum(_MB['anual' if _anual('INF_DIARIO', m) else 'mensal'] for m in faltam)
        logger.warning(
            'baixando %d arquivos da CVM (~%d MB); ficam em cache e servem para todos os fundos',
            len(faltam),
            mb,
        )
    with ThreadPoolExecutor(_PARALELOS) as pool:
        partes = list(pool.map(lambda m: _diario_do_arquivo(m, cnpj), por_arquivo.values()))
    frames = [f for parte in partes for f in parte]
    if not frames:
        return pl.DataFrame(schema=_ESQUEMA_DIARIO)
    return pl.concat(frames).sort('data', 'subclasse', maintain_order=True)
