import datetime
import logging
import re
import time

import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

from .._http import USER_AGENT, LimiteDeRequisicoes


URL = 'https://fundamentus.com.br'
_ESPERAS = (6, 12)

logger = logging.getLogger(__name__)


def _request(url: str) -> requests.Response:
    for espera in (*_ESPERAS, None):
        logger.debug('fundamentus: GET %s', url)
        response = requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=30)
        logger.debug(
            'fundamentus: %s -> %s (%d bytes)', url, response.status_code, len(response.content)
        )
        if response.status_code != 429:
            response.raise_for_status()
            if response.content:
                return response
        if espera is not None:
            logger.warning('fundamentus: limite de requisições; nova tentativa em %ds', espera)
            time.sleep(espera)
    raise LimiteDeRequisicoes(
        f'limite de requisições do Fundamentus: {url} sem resposta após '
        f'{len(_ESPERAS) + 1} tentativas em {sum(_ESPERAS)}s'
    )


_COLUNAS_RESULTADO = {
    'Papel': 'ticker',
    'Cotação': 'price',
    'P/L': 'p_l',
    'P/VP': 'p_vp',
    'PSR': 'psr',
    'Div.Yield': 'dy',
    'P/Ativo': 'p_ativo',
    'P/Cap.Giro': 'p_cap_giro',
    'P/EBIT': 'p_ebit',
    'P/Ativ Circ.Liq': 'p_ativ_circ_liq',
    'EV/EBIT': 'ev_ebit',
    'EV/EBITDA': 'ev_ebitda',
    'Mrg Bruta': 'margem_bruta',
    'Mrg Ebit': 'margem_ebit',
    'Mrg. Líq.': 'margem_liquida',
    'Liq. Corr.': 'liquidez_corrente',
    'ROIC': 'roic',
    'ROE': 'roe',
    'Liq.2meses': 'liquidez_2meses',
    'Patrim. Líq': 'patrimonio_liquido',
    'Dív.Líq/ Patrim.': 'div_liq_patrimonio',
    'Cresc. Rec.5a': 'cresc_receita_5a',
}


def _numero_br(texto: str) -> float | None:
    texto = texto.strip().replace('.', '').replace(',', '.').replace('%', '')
    try:
        return float(texto)
    except ValueError:
        return None


def resultado() -> list[dict]:
    response = _request(f'{URL}/resultado.php')
    soup = BeautifulSoup(response.content, 'html.parser')
    tabela = soup.find('table')
    if tabela is None:
        raise ValueError('fundamentus: tabela não encontrada em resultado.php')

    cabecalho = [th.get_text(strip=True) for th in tabela.find_all('th')]
    faltando = [c for c in cabecalho if c not in _COLUNAS_RESULTADO]
    if faltando:
        logger.warning('fundamentus: colunas desconhecidas em resultado.php: %s', faltando)
    chaves = [_COLUNAS_RESULTADO.get(c, c) for c in cabecalho]

    data = []
    for tr in tabela.find_all('tr')[1:]:
        celulas = [td.get_text(strip=True) for td in tr.find_all('td')]
        if len(celulas) != len(chaves):
            continue
        linha = {'ticker': celulas[0]}
        for chave, texto in zip(chaves[1:], celulas[1:]):
            linha[chave] = _numero_br(texto)
        data.append(linha)

    logger.debug('fundamentus: resultado.php com %d ações', len(data))
    return data


def detalhes(ticker: str) -> dict:
    response = _request(f'{URL}/detalhes.php?papel={ticker}')

    soup = BeautifulSoup(response.text, 'html.parser')
    textos = [label.find('span', class_='txt') for label in soup.find_all('td', class_='label')]
    labels = [texto.text for texto in textos if texto is not None]
    if not labels:
        raise ValueError(f'{ticker} não encontrado no Fundamentus')
    if labels[0].strip() == 'FII':
        raise ValueError(f'{ticker} é um fundo imobiliário; use `finbr fii {ticker}`')

    data = {}
    for label in labels:
        if not label:
            continue
        value = ' '.join(soup.find(string=label).find_next('span').text.split())
        dict_key = (
            label.lower()
            .replace(' ', '_')
            .replace('/', '_')
            .replace('.', '')
            .replace('í', 'i')
            .replace('___', '_')
            .replace('_$_', '_')
        )
        dict_key = re.sub(r'\(|\)', '', dict_key)
        dict_key = unidecode(dict_key)
        data[dict_key] = value

    # values to float
    for k, v in data.items():
        try:
            # Skip if string contains 2 or more letters (real string value)
            letter_count = sum(c.isalpha() for c in v)
            if letter_count > 2:
                continue

            v = v.replace('.', '').replace(',', '.').replace(' ', '').replace('M', '')
            if '%' in v:
                v = float(v.replace('%', '')) / 100
            else:
                v = float(v)
            data[k] = round(v, 4)
        except Exception:
            pass

    return data


def proventos(ticker: str) -> list[dict]:
    response = _request(f'{URL}/proventos.php?papel={ticker}')

    soup = BeautifulSoup(response.text, 'html.parser')
    tables = soup.find_all('table')
    if not tables:
        return []

    table = tables[0]

    data = []
    for r in table.find_all('tr')[1:]:
        _tds = r.find_all('td')
        try:
            data.append(
                {
                    'data': datetime.datetime.strptime(
                        _tds[0].text.replace('\xa0', ' '), '%d/%m/%Y'
                    )
                    .date()
                    .isoformat(),
                    'tipo': _tds[2].text,
                    'data_pagamento': datetime.datetime.strptime(
                        _tds[3].text.replace('\t', '').replace(' ', ''), '%d/%m/%Y'
                    )
                    .date()
                    .isoformat(),
                    'valor': float(
                        _tds[1].text.replace('.', '').replace(',', '.').replace(' ', '')
                    ),
                    'por_quantas_acoes': int(
                        _tds[4].text.replace('.', '').replace(',', '.').replace(' ', '')
                    ),
                }
            )
        except Exception as _:
            pass

    return data


def _data_br(texto: str) -> str:
    return datetime.datetime.strptime(texto.strip(), '%d/%m/%Y').date().isoformat()


def proventos_fii(ticker: str) -> list[dict]:
    """Rendimentos e amortizações de um FII, em reais por cota, do mais recente ao mais antigo."""
    response = _request(f'{URL}/fii_proventos.php?papel={ticker}&tipo=2')
    tabela = BeautifulSoup(response.text, 'html.parser').find('table')
    if tabela is None:
        logger.debug('fundamentus: sem proventos para %s', ticker)
        return []

    data = []
    for tr in tabela.find_all('tr'):
        celulas = [td.get_text(strip=True) for td in tr.find_all('td')]
        if not celulas:
            continue
        try:
            data_com, tipo, pagamento, valor = celulas
            data.append(
                {
                    'data_com': _data_br(data_com),
                    'data_pagamento': _data_br(pagamento) if pagamento.strip('- ') else None,
                    'tipo': tipo,
                    'valor': float(valor.replace('.', '').replace(',', '.')),
                }
            )
        except ValueError as e:
            logger.warning('fundamentus: provento ignorado de %s: %s (%s)', ticker, celulas, e)
    logger.debug('fundamentus: %d proventos de %s', len(data), ticker)
    return data


def resultados_trimestrais(ticker: str) -> list[dict]:
    response = _request(f'{URL}/resultados_trimestrais.php?papel={ticker}')

    soup = BeautifulSoup(response.text, 'html.parser')
    tables = soup.find_all('table')
    if not tables:
        raise ValueError(f'{ticker} sem resultados trimestrais no Fundamentus; confira o ticker')
    table = tables[0]

    data = []
    for r in table.find_all('tr')[1:]:
        _tds = r.find_all('td')
        try:
            link_cvm = _tds[1].find('a')['href']
        except Exception as _:
            link_cvm = None
        try:
            download_link = _tds[2].find('a')['href']
        except Exception as _:
            download_link = None
        data.append(
            {
                'data': datetime.datetime.strptime(
                    _tds[0].text.replace('\xa0', ' '), '%d/%m/%Y'
                ).isoformat(),
                'link_cvm': link_cvm,
                'download_link': download_link,
            }
        )

    return data


def apresentacoes(ticker: str) -> list[dict]:
    response = _request(f'{URL}/apresentacoes.php?papel={ticker}')

    soup = BeautifulSoup(response.text, 'html.parser')
    tables = soup.find_all('table')
    if not tables:
        raise ValueError(f'{ticker} sem apresentações no Fundamentus; confira o ticker')
    table = tables[0]

    data = []
    for r in table.find_all('tr')[1:]:
        _tds = r.find_all('td')
        try:
            download_link = _tds[2].find('a')['href']
        except Exception as _:
            download_link = None
        data.append(
            {
                'data': datetime.datetime.strptime(
                    _tds[0].text.replace('\xa0', ' '), '%d/%m/%Y %H:%M'
                ).isoformat(),
                'descricao': _tds[1].text,
                'download_link': download_link,
            }
        )

    return data
