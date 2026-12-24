import io
import re
import logging
import zipfile
import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import pandas as pd
import polars as pl

from .. import _cache, dias_uteis

logger = logging.getLogger(__name__)


# metadata
# https://github.com/codigoquant/b3fileparser/blob/main/b3fileparser/b3_meta_data.py
# thanks to codigoquant https://github.com/codigoquant
FIELD_SIZES = {
    'TIPO_DE_REGISTRO': 2,
    'DATA_DO_PREGAO': 8,
    'CODIGO_BDI': 2,
    'CODIGO_DE_NEGOCIACAO': 12,
    'TIPO_DE_MERCADO': 3,
    'NOME_DA_EMPRESA': 12,
    'ESPECIFICACAO_DO_PAPEL': 10,
    'PRAZO_EM_DIAS_DO_MERCADO_A_TERMO': 3,
    'MOEDA_DE_REFERENCIA': 4,
    'PRECO_DE_ABERTURA': 13,
    'PRECO_MAXIMO': 13,
    'PRECO_MINIMO': 13,
    'PRECO_MEDIO': 13,
    'PRECO_ULTIMO_NEGOCIO': 13,
    'PRECO_MELHOR_OFERTA_DE_COMPRA': 13,
    'PRECO_MELHOR_OFERTA_DE_VENDAS': 13,
    'NUMERO_DE_NEGOCIOS': 5,
    'QUANTIDADE_NEGOCIADA': 18,
    'VOLUME_TOTAL_NEGOCIADO': 18,
    'PRECO_DE_EXERCICIO': 13,
    'INDICADOR_DE_CORRECAO_DE_PRECOS': 1,
    'DATA_DE_VENCIMENTO': 8,
    'FATOR_DE_COTACAO': 7,
    'PRECO_DE_EXERCICIO_EM_PONTOS': 13,
    'CODIGO_ISIN': 12,
    'NUMERO_DE_DISTRIBUICAO': 3,
}

_TAMANHO_DA_LINHA = sum(FIELD_SIZES.values())
_FECHAMENTO_DO_ANO = datetime.timedelta(days=10)
_UTF8_EM_LATIN1 = re.compile('[\xc2\xc3][\x80-\xbf]')

DATE_COLUMNS = (
    'DATA_DO_PREGAO',
    'DATA_DE_VENCIMENTO',
)

FLOAT32_COLUMNS = (
    'PRECO_DE_ABERTURA',
    'PRECO_MAXIMO',
    'PRECO_MINIMO',
    'PRECO_MEDIO',
    'PRECO_ULTIMO_NEGOCIO',
    'PRECO_MELHOR_OFERTA_DE_COMPRA',
    'PRECO_MELHOR_OFERTA_DE_VENDAS',
    'PRECO_DE_EXERCICIO',
)

FLOAT64_COLUMNS = ('QUANTIDADE_NEGOCIADA',)

UINT32_COLUMNS = (
    'FATOR_DE_COTACAO',
    'PRAZO_EM_DIAS_DO_MERCADO_A_TERMO',
    'NUMERO_DE_NEGOCIOS',
    'NUMERO_DE_DISTRIBUICAO',
    'TIPO_DE_REGISTRO',
)

STRING_COLUMNS = (
    'CODIGO_DE_NEGOCIACAO',
    'NOME_DA_EMPRESA',
    'CODIGO_ISIN',
)

CATEGORY_COLUMNS = (
    'INDICADOR_DE_CORRECAO_DE_PRECOS',
    'TIPO_DE_MERCADO',
    'CODIGO_BDI',
    'MOEDA_DE_REFERENCIA',
    'ESPECIFICACAO_DO_PAPEL',
)

MARKETS = {
    '010': 'VISTA',
    '012': 'EXERCICIO_DE_OPCOES_DE_COMPRA',
    '013': 'EXERCÍCIO_DE_OPCOES_DE_VENDA',
    '017': 'LEILAO',
    '020': 'FRACIONARIO',
    '030': 'TERMO',
    '050': 'FUTURO_COM_RETENCAO_DE_GANHO',
    '060': 'FUTURO_COM_MOVIMENTACAO_CONTINUA',
    '070': 'OPCOES_DE_COMPRA',
    '080': 'OPCOES_DE_VENDA',
}

INDOPC = {
    '0': '0',
    '1': 'US$',
    '2': 'TJLP',
    '8': 'IGPM',
    '9': 'URV',
}

CODBDI = {
    '00': '0',
    '02': 'LOTE_PADRAO',
    '05': 'SANCIONADAS PELOS REGULAMENTOS BMFBOVESPA',
    '06': 'CONCORDATARIAS',
    '07': 'RECUPERACAO_EXTRAJUDICIAL',
    '08': 'RECUPERAÇÃO_JUDICIAL',
    '09': 'REGIME_DE_ADMINISTRACAO_ESPECIAL_TEMPORARIA',
    '10': 'DIREITOS_E_RECIBOS',
    '11': 'INTERVENCAO',
    '12': 'FUNDOS_IMOBILIARIOS',
    '13': '13',
    '14': 'CERT.INVEST/TIT.DIV.PUBLICA',
    '18': 'OBRIGACÕES',
    '22': 'BÔNUS(PRIVADOS)',
    '26': 'APOLICES/BÔNUS/TITULOS PUBLICOS',
    '32': 'EXERCICIO_DE_OPCOES_DE_COMPRA_DE_INDICES',
    '33': 'EXERCICIO_DE_OPCOES_DE_VENDA_DE_INDICES',
    '34': '34',
    '35': '35',
    '36': '36',
    '37': '37',
    '38': 'EXERCICIO_DE_OPCOES_DE_COMPRA',
    '42': 'EXERCICIO_DE_OPCOES_DE_VENDA',
    '46': 'LEILAO_DE_NAO_COTADOS',
    '48': 'LEILAO_DE_PRIVATIZACAO',
    '49': 'LEILAO_DO_FUNDO_RECUPERACAO_ECONOMICA_ESPIRITO_SANTO',
    '50': 'LEILAO',
    '51': 'LEILAO_FINOR',
    '52': 'LEILAO_FINAM',
    '53': 'LEILAO_FISET',
    '54': 'LEILAO_DE_ACÕES_EM_MORA',
    '56': 'VENDAS_POR_ALVARA_JUDICIAL',
    '58': 'OUTROS',
    '60': 'PERMUTA_POR_ACÕES',
    '61': 'META',
    '62': 'MERCADO_A_TERMO',
    '66': 'DEBENTURES_COM_DATA_DE_VENCIMENTO_ATE_3_ANOS',
    '68': 'DEBENTURES_COM_DATA_DE_VENCIMENTO_MAIOR_QUE_3_ANOS',
    '70': 'FUTURO_COM_RETENCAO_DE_GANHOS',
    '71': 'MERCADO_DE_FUTURO',
    '74': 'OPCOES_DE_COMPRA_DE_INDICES',
    '75': 'OPCOES_DE_VENDA_DE_INDICES',
    '78': 'OPCOES_DE_COMPRA',
    '82': 'OPCOES_DE_VENDA',
    '83': 'BOVESPAFIX',
    '84': 'SOMA_FIX',
    '90': 'TERMO_VISTA_REGISTRADO',
    '96': 'MERCADO_FRACIONARIO',
    '99': 'TOTAL_GERAL',
}


def _get_txt_from_zip(zip_file: zipfile.ZipFile) -> bytes:
    file_name = zip_file.namelist()[0]
    with zip_file.open(file_name) as f:
        return f.read()


def _download_zip(url: str, ssl_error: bool) -> bytes:
    r = requests.get(url, verify=ssl_error)
    r.raise_for_status()
    return r.content


def _ttl_dia(data: datetime.date) -> float:
    fim_do_dia = datetime.datetime(data.year, data.month, data.day) + datetime.timedelta(days=1)
    return _cache.ttl_fechado(fim_do_dia, _cache.HORA)


def _ttl_ano(ano: int) -> float:
    fechamento = datetime.datetime(ano + 1, 1, 1) + _FECHAMENTO_DO_ANO
    return _cache.ttl_fechado(fechamento, 6 * _cache.HORA)


def _requests_get_txt(data: datetime.date, ssl_error: bool = False) -> bytes:
    nome = f'COTAHIST_D{data.strftime("%d%m%Y")}.ZIP'
    url = f'https://bvmf.bmfbovespa.com.br/InstDados/SerHist/{nome}'
    conteudo = _cache.obter(
        f'cotahist/{nome}', _ttl_dia(data), lambda: _download_zip(url, ssl_error)
    )
    with zipfile.ZipFile(io.BytesIO(conteudo)) as thezip:
        return _get_txt_from_zip(thezip)


def _requests_get_txt_anual(ano: int, ssl_error: bool = False) -> bytes:
    nome = f'COTAHIST_A{ano}.ZIP'
    url = f'https://bvmf.bmfbovespa.com.br/InstDados/SerHist/{nome}'
    conteudo = _cache.obter(
        f'cotahist/{nome}', _ttl_ano(ano), lambda: _download_zip(url, ssl_error)
    )
    with zipfile.ZipFile(io.BytesIO(conteudo)) as thezip:
        return _get_txt_from_zip(thezip)


def _repara_acentos(linha: str) -> str:
    return _UTF8_EM_LATIN1.sub(lambda m: m[0].encode('latin1').decode('utf-8'), linha)


def _repara_linhas_longas(df_raw: pl.DataFrame) -> pl.DataFrame:
    linhas = df_raw['full_str']
    longas = linhas.filter(linhas.str.len_chars() > _TAMANHO_DA_LINHA).to_list()
    if not longas:
        return df_raw
    logger.warning('cotahist: %d linha(s) da B3 com acento mal codificado, reparando', len(longas))
    reparadas = {linha: _repara_acentos(linha) for linha in longas}
    return df_raw.with_columns(pl.col('full_str').replace(reparadas))


def _filtra_tickers(corpo: pl.DataFrame, tickers: list[str], avisar: bool = True) -> pl.DataFrame:
    inicio = sum(FIELD_SIZES[c] for c in ('TIPO_DE_REGISTRO', 'DATA_DO_PREGAO', 'CODIGO_BDI'))
    codigo = pl.col('full_str').str.slice(inicio, FIELD_SIZES['CODIGO_DE_NEGOCIACAO'])
    pedidos = [t.strip().upper() for t in tickers]
    filtrado = corpo.with_columns(codigo.str.strip_chars().alias('codigo')).filter(
        pl.col('codigo').is_in(pedidos)
    )
    logger.debug('cotahist: %d de %d linhas para %s', len(filtrado), len(corpo), pedidos)
    achados = set(filtrado['codigo'])
    faltando = [t for t in pedidos if t not in achados]
    if faltando and avisar:
        logger.warning('cotahist: sem negócios no arquivo para %s', ', '.join(faltando))
    return filtrado.drop('codigo')


def _read_bytes(
    dados: bytes | io.BytesIO, tickers: list[str] | None = None, avisar: bool = True
) -> pl.DataFrame:
    df_raw = pl.read_csv(
        dados,
        has_header=False,
        new_columns=['full_str'],
        encoding='latin1',
        truncate_ragged_lines=True,
    )
    df_raw = _repara_linhas_longas(df_raw).slice(1, -1)  # dropa cabeçalho erodapé
    if tickers:
        df_raw = _filtra_tickers(df_raw, tickers, avisar)

    slices = {}
    start = 0
    for col_name, width in FIELD_SIZES.items():
        slices[col_name] = (start, width)
        start += width

    df = (
        df_raw.with_columns(
            [
                pl.col('full_str')
                .str.slice(slice_tuple[0], slice_tuple[1])
                .str.strip_chars()
                .alias(col)
                for col, slice_tuple in slices.items()
            ]
        )
        .drop(['full_str'])
        .with_columns(
            pl.col(DATE_COLUMNS).replace('', None).str.to_date(format='%Y%m%d'),
            pl.col(FLOAT32_COLUMNS).replace('', None).cast(pl.Float64).truediv(100).round(4),
            pl.col('VOLUME_TOTAL_NEGOCIADO')
            .replace('', None)
            .cast(pl.Float64)
            .truediv(100)
            .round(2),
            pl.col('PRECO_DE_EXERCICIO_EM_PONTOS')
            .replace('', None)
            .cast(pl.Float64)
            .truediv(1_000_000),
            pl.col(FLOAT64_COLUMNS).replace('', None).cast(pl.Float64),
            pl.col(UINT32_COLUMNS).replace('', None).cast(pl.UInt32, strict=False),
            pl.col('CODIGO_BDI').map_elements(lambda x: CODBDI.get(x, x), return_dtype=pl.Utf8),
            pl.col('TIPO_DE_MERCADO').map_elements(
                lambda x: MARKETS.get(x, x), return_dtype=pl.Utf8
            ),
            pl.col('INDICADOR_DE_CORRECAO_DE_PRECOS').map_elements(
                lambda x: INDOPC.get(x, x), return_dtype=pl.Utf8
            ),
        )
    )

    return df


def get_ano(ano: int, ssl_error: bool = False, tickers: list[str] | None = None) -> pd.DataFrame:
    """Obtém o arquivo COTAHIST da B3 para o ano inteiro especificado.
    Para dados anteriores a 2014, a B3 não possui mais arquivos diários, apenas anuais.

    Parâmetros
    ----------
    ano : int
        Ano para o qual os dados devem ser obtidos.
    ssl_error : bool, default=False
        Se True, levanta erros SSL durante o download.
    tickers : list[str], opcional
        Códigos de negociação exatos, ex. ['PETR4', 'AAPL34']. Padrão: todos.

    Retorna
    -------
    pandas.DataFrame
        DataFrame contendo o arquivo COTAHIST da B3.
    """
    bytes_data = _requests_get_txt_anual(ano, ssl_error=ssl_error)
    df_polars = _read_bytes(bytes_data, tickers)
    return df_polars.to_pandas()


def get(
    data: datetime.date | str, ssl_error: bool = False, tickers: list[str] | None = None
) -> pd.DataFrame:
    """Obtém o arquivo COTAHIST da B3 para uma data específica via download.

    Parâmetros
    ----------
    data : datetime.date
        Data para a qual os dados devem ser obtidos.
    ssl_error : bool, default=False
        Se True, levanta erros SSL durante o download.
    tickers : list[str], opcional
        Códigos de negociação exatos, ex. ['PETR4', 'AAPL34']. Padrão: todos.

    Retorna
    -------
    pandas.DataFrame
        DataFrame contendo o arquivo COTAHIST da B3.
    """
    if isinstance(data, str):
        data = datetime.datetime.strptime(data, '%Y-%m-%d').date()
    bytes_data = _requests_get_txt(data, ssl_error=ssl_error)
    df_polars = _read_bytes(bytes_data, tickers)
    return df_polars.to_pandas()


def _le_pregao(data: datetime.date, tickers: list[str]) -> pl.DataFrame | None:
    try:
        dados = _requests_get_txt(data)
    except requests.HTTPError as e:
        if e.response is None or e.response.status_code != 404:
            raise
        logger.debug('cotahist: sem arquivo da B3 para %s', data)
        return None
    return _read_bytes(dados, tickers, avisar=False)


def get_ultimos(tickers: list[str], pregoes: int = 21) -> tuple[pd.DataFrame, list[datetime.date]]:
    """Negócios de `tickers` nos últimos pregões, a partir dos arquivos diários da B3.

    Parâmetros
    ----------
    tickers : list[str]
        Códigos de negociação exatos, ex. ['PETR4', 'AAPL34'].
    pregoes : int, default=21
        Quantidade de pregões, contados para trás a partir do último publicado.

    Retorna
    -------
    tuple[pandas.DataFrame, list[datetime.date]]
        As linhas do COTAHIST em ordem de data e as datas dos pregões lidos. Um ticker sem
        negócios em um pregão não tem linha nele, mas a data continua na lista.
    """
    if pregoes < 1:
        raise ValueError(f'número de pregões inválido: {pregoes}')
    hoje = datetime.date.today()
    dias = [hoje - datetime.timedelta(k) for k in range(2 * pregoes + 10)]
    dias = [d for d in dias if dias_uteis.dia_util(d)]

    lidos: dict[datetime.date, pl.DataFrame] = {}
    with ThreadPoolExecutor(4) as pool:
        while dias and len(lidos) < pregoes:
            falta = pregoes - len(lidos)
            lote, dias = dias[:falta], dias[falta:]
            linhas = pool.map(lambda d: _le_pregao(d, tickers), lote)
            lidos |= {d: df for d, df in zip(lote, linhas) if df is not None}
    if not lidos:
        raise requests.RequestException('cotahist: nenhum arquivo diário da B3 disponível')

    datas = sorted(lidos)
    df = pl.concat([lidos[d] for d in datas])
    logger.info(
        'cotahist: %d linhas em %d pregões, de %s a %s', len(df), len(datas), datas[0], datas[-1]
    )
    return df.to_pandas(), datas


def read_bytes(dados: bytes | io.BytesIO) -> pd.DataFrame:
    """Lê o arquivo COTAHIST da B3 a partir de bytes ou BytesIO.

    Parâmetros
    ----------
    dados : bytes ou io.BytesIO
        Dados em formato bytes ou BytesIO contendo o arquivo da B3.

    Retorna
    -------
    pandas.DataFrame
        DataFrame contendo dados históricos da B3.
    """
    df_polars = _read_bytes(dados)
    return df_polars.to_pandas()


def read_zip(path: str | Path) -> pd.DataFrame:
    """Lê o arquivo COTAHIST da B3 a partir de um arquivo ZIP.

    Parâmetros
    ----------
    path : str ou Path
        Caminho para o arquivo ZIP contendo os dados da B3.

    Retorna
    -------
    pandas.DataFrame
        DataFrame contendo dados históricos da B3.
    """
    with zipfile.ZipFile(path) as thezip:
        df_polars = _read_bytes(io.BytesIO(_get_txt_from_zip(thezip)))

    return df_polars.to_pandas()


def read_txt(path: str | Path) -> pd.DataFrame:
    """Lê o arquivo COTAHIST da B3 a partir de um arquivo TXT.

    Parâmetros
    ----------
    path : str ou Path
        Caminho para o arquivo TXT contendo os dados da B3.

    Retorna
    -------
    pandas.DataFrame
        DataFrame contendo dados históricos da B3.
    """
    if isinstance(path, str):
        path = Path(path)

    if not path.suffix.lower() == '.txt':
        raise ValueError('arquivo deve ser .txt')

    with open(path, 'rb') as f:
        df_polars = _read_bytes(io.BytesIO(f.read()))

    return df_polars.to_pandas()
