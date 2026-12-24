import datetime
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from typing import Generator

import requests
from requests.exceptions import ReadTimeout
import pandas as pd
import polars as pl
from unidecode import unidecode

from .. import _cache
from .._http import USER_AGENT


_URL = 'https://api.bcb.gov.br'
_URL_SOAP = 'https://www3.bcb.gov.br/wssgs/services/FachadaWSSGS'
_URL_CATALOGO = 'https://dadosabertos.bcb.gov.br/api/3/action/package_search'
DEFAULT_TIMEOUT = 20
_ESPERAS_CATALOGO = (1, 3)
_ERRO_JANELA_10_ANOS = 'O sistema aceita uma janela de consulta de, no máximo, 10 anos em séries de periodicidade diária'

logger = logging.getLogger(__name__)


def _make_chunks(
    inicio: datetime.date | None = None,
    fim: datetime.date | None = None,
    chunk_size: int = 360 * 10,
) -> Generator[tuple[datetime.date, datetime.date], None, None]:
    """chunk_size is in number of days"""
    inicio = inicio or datetime.date(1900, 1, 1)
    fim = fim or datetime.date.today()

    # check if range fits chunk size
    date_range = fim - inicio
    if date_range.days <= chunk_size:
        yield inicio, fim
        return

    chunk_inicio = fim - datetime.timedelta(days=chunk_size)
    chunk_fim = fim
    while chunk_inicio >= inicio:
        yield chunk_inicio, chunk_fim
        chunk_fim = chunk_inicio - datetime.timedelta(days=1)
        chunk_inicio = chunk_inicio - datetime.timedelta(days=chunk_size)

    yield inicio, chunk_fim


def _get_data_in_chunks(
    codigo: int,
    inicio: datetime.date | None = None,
    fim: datetime.date | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> list[dict]:
    def _safe_get(url, session, timeout=DEFAULT_TIMEOUT, retries=3, backoff=2):
        for i in range(retries):
            try:
                return session.get(url, timeout=timeout)
            except ReadTimeout:
                time.sleep(backoff**i)
        raise ReadTimeout(f'Falha ao obter {url} após {retries} tentativas')

    if session is None:
        session = requests.Session()

    data = []
    for chunk_inicio, chunk_fim in _make_chunks(inicio, fim):
        url = f'{_URL}/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={chunk_inicio:%d/%m/%Y}&dataFinal={chunk_fim:%d/%m/%Y}'

        # às vezes a API do sgs é lenta para responder, então precisamos tentar novamente
        # mas após a primeira tentativa, geralmente será mais rápido
        response = _safe_get(url, session, timeout=timeout)

        if (
            response.status_code == 404
        ):  # 404 significa que a série não foi encontrada, então podemos interromper
            break

        if response.status_code != 200:
            raise requests.HTTPError(f'Status code {response.status_code}: {response.text}')

        sgs_data = response.json()
        data.extend(sgs_data)

    session.close()

    # ordena os dados pela data
    sorted_data = (
        pl.DataFrame(data)
        .with_columns(data_dt=pl.col('data').str.strptime(pl.Datetime, '%d/%m/%Y'))
        .sort('data_dt')
        .drop('data_dt')
        .to_dicts()
    )

    return sorted_data


def _get_raw_data(
    codigo: int,
    inicio: datetime.date | None = None,
    fim: datetime.date | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> list[dict]:
    chave = f'sgs/{codigo}_{inicio or "inicio"}_{fim or "fim"}.json'
    conteudo = _cache.obter(
        chave,
        _cache.HORA,
        lambda: json.dumps(_fetch_raw_data(codigo, inicio, fim, timeout, session)).encode(),
    )
    return json.loads(conteudo)


def _fetch_raw_data(
    codigo: int,
    inicio: datetime.date | None = None,
    fim: datetime.date | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> list[dict]:
    fim = fim or datetime.date.today()
    query = 'formato=json'
    if inicio:
        query += f'&dataInicial={inicio:%d/%m/%Y}'
    query += f'&dataFinal={fim:%d/%m/%Y}'

    url = f'{_URL}/dados/serie/bcdata.sgs.{codigo}/dados?{query}'
    logger.debug('sgs: GET %s', url)

    if session is None:
        response = requests.get(url, timeout=timeout)
    else:
        response = session.get(url, timeout=timeout)

    try:
        response_json = response.json()
    except ValueError:
        response_json = None

    if isinstance(response_json, dict) and response_json.get('error') == _ERRO_JANELA_10_ANOS:
        logger.debug('sgs: série %s excede janela de 10 anos, buscando em blocos', codigo)
        return _get_data_in_chunks(codigo, inicio, fim, timeout, session)

    if response.status_code != 200:
        raise requests.HTTPError(f'Status code {response.status_code}: {response.text}')

    if isinstance(response_json, list):
        return response_json

    raise ValueError(f'Formato de resposta inesperado: {response_json}')


def _get_data(
    codigo: int,
    inicio: datetime.date | None = None,
    fim: datetime.date | None = None,
    renomear_para: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> pd.Series:
    data = _get_raw_data(codigo, inicio, fim, timeout, session)
    valores = [v['valor'] for v in data]
    s = pd.Series(
        pd.to_numeric(valores),
        index=pd.to_datetime([v['data'] for v in data], format='%d/%m/%Y'),
    )
    s.index.name = 'data'
    s.name = renomear_para or codigo
    return s


def get(
    codigo: int | list[int] | dict[int, str],
    data_inicio: datetime.date | str | None = None,
    data_fim: datetime.date | str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> pd.DataFrame:
    """Busca uma ou múltiplas séries temporais do SGS do Banco Central do Brasil como um DataFrame.

    Parâmetros
    ----------
    codigo : int ou list ou dict
        Se int, busca uma única série.
        Se list, busca múltiplas séries usando os códigos na lista.
        Se dict, busca séries usando os códigos como chaves e usa os valores como nomes das colunas.
    data_inicio : datetime.date ou str, opcional
        Data inicial para os dados da série. Se string, deve estar no formato 'YYYY-MM-DD'.
        Se None, busca desde a data mais antiga disponível.
    data_fim : datetime.date ou str, opcional
        Data final para os dados da série. Se string, deve estar no formato 'YYYY-MM-DD'.
        Se None, busca até a data mais recente disponível.
    timeout : int, padrão 20
        Timeout para a requisição.
        NOTA: Recomendamos usar timeouts altos para séries diárias. A API do SGS pode ser lenta às vezes.

    Retorno
    -------
    pandas.DataFrame
        Um DataFrame com datas como índice e valores das séries como colunas.
        Os nomes das colunas serão os códigos inteiros ou os nomes especificados para entrada do tipo dict.

    Exemplos
    --------
    >>> sgs.get(12)  # Série única
    >>> sgs.get([12, 433])  # Múltiplas séries
    >>> sgs.get({12: 'cdi', 433: 'poupanca'})  # Múltiplas séries com nomes customizados
    >>> sgs.get(12, start='2020-01-01')  # A partir de uma data específica
    >>> sgs.get(12, start='2015-01-01', end='2020-01-01')  # Intervalo de datas
    """
    if isinstance(data_inicio, str):
        data_inicio = datetime.datetime.strptime(data_inicio, '%Y-%m-%d').date()
    if isinstance(data_fim, str):
        data_fim = datetime.datetime.strptime(data_fim, '%Y-%m-%d').date()

    if isinstance(codigo, int):
        data = _get_data(codigo, data_inicio, data_fim, timeout=timeout)

    # on list and dicts, use a session to avoid cookies issues and speed up requests
    elif isinstance(codigo, list):
        with requests.Session() as session:
            data = pd.DataFrame()
            for c in codigo:
                single_data = _get_data(
                    c,
                    data_inicio,
                    data_fim,
                    timeout=timeout,
                    session=session,
                )
                data = pd.concat([data, single_data], axis=1)

    elif isinstance(codigo, dict):
        with requests.Session() as session:
            data = pd.DataFrame()
            for c, nome in codigo.items():
                single_data = _get_data(
                    c,
                    data_inicio,
                    data_fim,
                    renomear_para=nome,
                    timeout=timeout,
                    session=session,
                )
                data = pd.concat([data, single_data], axis=1)

    data.index = pd.to_datetime(data.index)
    data.index.name = 'data'

    if isinstance(data, pd.Series):
        return pd.DataFrame(data)
    return data


# search/metadata


_PERIODICIDADES = {'D': 'diária', 'M': 'mensal', 'T': 'trimestral', 'S': 'semestral', 'A': 'anual'}

_SOAP_ULTIMO_VALOR = (
    '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
    'xmlns:pub="http://publico.ws.casosdeuso.sgs.pec.bcb.gov.br"><soapenv:Body>'
    '<pub:getUltimoValorXML><in0>{codigo}</in0></pub:getUltimoValorXML>'
    '</soapenv:Body></soapenv:Envelope>'
)

POPULARES = [
    {
        'codigo': 12,
        'nome': 'Taxa de juros - CDI',
        'periodicidade': 'diária',
        'unidade': '% a.d.',
        'termos': 'cdi di juros',
    },
    {
        'codigo': 4389,
        'nome': 'Taxa de juros - CDI anualizada base 252',
        'periodicidade': 'diária',
        'unidade': '% a.a.',
        'termos': 'cdi di juros anual',
    },
    {
        'codigo': 11,
        'nome': 'Taxa de juros - Selic',
        'periodicidade': 'diária',
        'unidade': '% a.d.',
        'termos': 'selic juros',
    },
    {
        'codigo': 432,
        'nome': 'Taxa de juros - Meta Selic definida pelo Copom',
        'periodicidade': 'diária',
        'unidade': '% a.a.',
        'termos': 'selic meta copom juros',
    },
    {
        'codigo': 1178,
        'nome': 'Taxa de juros - Selic anualizada base 252',
        'periodicidade': 'diária',
        'unidade': '% a.a.',
        'termos': 'selic juros anual',
    },
    {
        'codigo': 433,
        'nome': 'Índice nacional de preços ao consumidor-amplo (IPCA)',
        'periodicidade': 'mensal',
        'unidade': 'Var. % mensal',
        'termos': 'ipca inflacao',
    },
    {
        'codigo': 13522,
        'nome': 'Índice nacional de preços ao consumidor - amplo (IPCA) - em 12 meses',
        'periodicidade': 'mensal',
        'unidade': '%',
        'termos': 'ipca inflacao 12 meses',
    },
    {
        'codigo': 189,
        'nome': 'Índice geral de preços do mercado (IGP-M)',
        'periodicidade': 'mensal',
        'unidade': 'Var. % mensal',
        'termos': 'igpm igp-m inflacao aluguel',
    },
    {
        'codigo': 188,
        'nome': 'Índice nacional de preços ao consumidor (INPC)',
        'periodicidade': 'mensal',
        'unidade': 'Var. % mensal',
        'termos': 'inpc inflacao',
    },
    {
        'codigo': 190,
        'nome': 'Índice geral de preços-disponibilidade interna (IGP-DI)',
        'periodicidade': 'mensal',
        'unidade': 'Var. % mensal',
        'termos': 'igpdi igp-di inflacao',
    },
    {
        'codigo': 1,
        'nome': 'Taxa de câmbio - Livre - Dólar americano (venda) - diário',
        'periodicidade': 'diária',
        'unidade': 'u.m.c./US$',
        'termos': 'dolar cambio usd ptax',
    },
    {
        'codigo': 10813,
        'nome': 'Taxa de câmbio - Livre - Dólar americano (compra)',
        'periodicidade': 'diária',
        'unidade': 'u.m.c./US$',
        'termos': 'dolar cambio usd ptax',
    },
    {
        'codigo': 21619,
        'nome': 'Taxa de câmbio - Livre - Euro (venda)',
        'periodicidade': 'diária',
        'unidade': 'R$/u.m.c.',
        'termos': 'euro cambio eur',
    },
    {
        'codigo': 226,
        'nome': 'Taxa referencial (TR)',
        'periodicidade': 'diária',
        'unidade': '% a.m.',
        'termos': 'tr taxa referencial',
    },
    {
        'codigo': 25,
        'nome': 'Depósitos de poupança até 03.05.2012 - Rentabilidade no período',
        'periodicidade': 'diária',
        'unidade': '% a.m.',
        'termos': 'poupanca',
    },
    {
        'codigo': 4380,
        'nome': 'PIB mensal - Valores correntes (R$ milhões)',
        'periodicidade': 'mensal',
        'unidade': 'R$ (milhões)',
        'termos': 'pib produto interno bruto',
    },
    {
        'codigo': 7326,
        'nome': 'Produto Interno Bruto - Taxa de variação real no ano',
        'periodicidade': 'anual',
        'unidade': 'Var. % anual',
        'termos': 'pib produto interno bruto crescimento',
    },
    {
        'codigo': 24369,
        'nome': 'Taxa de desocupação - PNADC',
        'periodicidade': 'mensal',
        'unidade': '%',
        'termos': 'desemprego desocupacao pnad',
    },
]


def _normaliza(texto: str) -> str:
    return unidecode(texto).lower()


def _numero_br(texto: str) -> float:
    return float(texto.replace('.', '').replace(',', '.'))


def metadata(codigo: int, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Nome, periodicidade, unidade e último valor de uma série do SGS (webservice SOAP do BCB)."""
    logger.debug('sgs: SOAP getUltimoValorXML %s', codigo)
    response = requests.post(
        _URL_SOAP,
        data=_SOAP_ULTIMO_VALOR.format(codigo=int(codigo)),
        headers={
            'Content-Type': 'text/xml; charset=utf-8',
            'SOAPAction': '""',
            'User-Agent': USER_AGENT,
        },
        timeout=timeout,
    )
    logger.debug('sgs: SOAP %s -> %s', codigo, response.status_code)
    if response.status_code == 500:
        raise ValueError(f'série {codigo} não encontrada no SGS')
    response.raise_for_status()

    envelope = ET.fromstring(response.content)
    retorno = next(
        (e.text for e in envelope.iter() if e.tag.endswith('getUltimoValorXMLReturn')), None
    )
    if not retorno:
        raise ValueError(f'resposta inesperada do SGS para a série {codigo}')
    serie = ET.fromstring(re.sub(r'^<\?xml[^>]*\?>', '', retorno.strip())).find('SERIE')
    if serie is None:
        raise ValueError(f'série {codigo} não encontrada no SGS')

    data = datetime.date(
        int(serie.findtext('DATA/ANO')),
        int(serie.findtext('DATA/MES')),
        int(serie.findtext('DATA/DIA')),
    )
    periodicidade = serie.findtext('PERIODICIDADE', '').strip()
    return {
        'codigo': int(serie.findtext('CODIGO')),
        'nome': serie.findtext('NOME', '').strip(),
        'periodicidade': _PERIODICIDADES.get(periodicidade, periodicidade),
        'unidade': serie.findtext('UNIDADE', '').strip(),
        'ultima_data': data.isoformat(),
        'ultimo_valor': _numero_br(serie.findtext('VALOR', '').strip()),
    }


def _get_catalogo(params: dict, timeout: int) -> dict:
    for espera in (*_ESPERAS_CATALOGO, None):
        logger.debug('sgs: catálogo %s %s', _URL_CATALOGO, params)
        response = requests.get(
            _URL_CATALOGO, params=params, headers={'User-Agent': USER_AGENT}, timeout=timeout
        )
        response.raise_for_status()
        try:
            return response.json()['result']
        except ValueError:
            logger.warning(
                'sgs: catálogo do BCB devolveu resposta que não é JSON (status %s, %d bytes)',
                response.status_code,
                len(response.content),
            )
        if espera is not None:
            logger.warning('sgs: nova tentativa em %ds', espera)
            time.sleep(espera)
    raise requests.RequestException(
        'sgs: o catálogo do BCB não devolveu JSON; tente de novo em instantes'
    )


def _catalogo(texto: str, limite: int, timeout: int) -> list[dict]:
    params = {'q': texto, 'fq': 'codigo_sgs:[* TO *]', 'rows': limite}
    resultado = _get_catalogo(params, timeout)
    logger.debug(
        'sgs: catálogo %r -> %d de %d', texto, len(resultado['results']), resultado['count']
    )

    series = []
    for pacote in resultado['results']:
        try:
            codigo = int(pacote.get('codigo_sgs'))
        except (TypeError, ValueError):
            continue
        series.append(
            {
                'codigo': codigo,
                'nome': pacote.get('title', ''),
                'periodicidade': (pacote.get('periodicidade') or '').lower(),
                'unidade': pacote.get('unidade_medida') or '',
                'inicio': pacote.get('inicio_periodo') or '',
            }
        )
    return series


def pesquisar(query: int | str, limite: int = 50, timeout: int = DEFAULT_TIMEOUT) -> list[dict]:
    """Busca séries do SGS por código ou texto.

    Código: metadados da série. Texto: séries populares embutidas (CDI, SELIC, IPCA, dólar...)
    seguidas do catálogo de dados abertos do BCB.
    """
    if isinstance(query, int) or str(query).strip().isdigit():
        return [metadata(int(query), timeout=timeout)]

    termos = _normaliza(str(query)).split()
    populares = [
        {k: v for k, v in s.items() if k != 'termos'}
        for s in POPULARES
        if all(t in _normaliza(f'{s["nome"]} {s["termos"]}') for t in termos)
    ]
    logger.debug('sgs: %d séries populares para %r', len(populares), query)

    vistos = {s['codigo'] for s in populares}
    catalogo = [s for s in _catalogo(str(query), limite, timeout) if s['codigo'] not in vistos]
    return (populares + catalogo)[:limite]
