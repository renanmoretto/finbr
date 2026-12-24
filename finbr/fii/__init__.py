"""Fundos imobiliários (FIIs): cadastro, informes da CVM, proventos, documentos e relatórios.

Fontes: B3 (ticker e CNPJ), CVM (https://dados.cvm.gov.br/dados/FII/DOC/, informes mensal e
trimestral), FNET (documentos) e Fundamentus (proventos).
"""

from __future__ import annotations

import datetime
import logging
import re

import pandas as pd
import requests

from . import _b3, _cvm

logger = logging.getLogger(__name__)

_CADASTRO = {
    'Codigo_ISIN': 'isin',
    'Segmento_Atuacao': 'segmento',
    'Tipo_Gestao': 'gestao',
    'Mandato': 'mandato',
    'Publico_Alvo': 'publico_alvo',
    'Prazo_Duracao': 'prazo',
    'Data_Funcionamento': 'inicio',
    'Nome_Administrador': 'administrador',
    'CNPJ_Administrador': 'cnpj_administrador',
    'Site': 'site',
}

_INDICADORES = {
    'Patrimonio_Liquido': 'patrimonio_liquido',
    'Valor_Patrimonial_Cotas': 'valor_patrimonial_cota',
    'Cotas_Emitidas': 'cotas',
    'Total_Numero_Cotistas': 'cotistas',
    'Valor_Ativo': 'ativo',
    'Percentual_Dividend_Yield_Mes': 'dy_patrimonial',
    'Percentual_Rentabilidade_Efetiva_Mes': 'rentabilidade_efetiva',
    'Percentual_Rentabilidade_Patrimonial_Mes': 'rentabilidade_patrimonial',
    'Percentual_Amortizacao_Cotas_Mes': 'amortizacao',
    'Percentual_Despesas_Taxa_Administracao': 'taxa_administracao',
}
_RESUMO = [
    'patrimonio_liquido',
    'valor_patrimonial_cota',
    'cotas',
    'cotistas',
    'ativo',
    'dy_patrimonial',
]
COLUNAS_INDICADORES = ['ticker', 'data', *_INDICADORES.values()]


def _cnpj(digitos: str) -> str:
    if not digitos:
        return ''
    d = re.sub(r'\D', '', digitos).zfill(14)
    return f'{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}'


def fundo(ticker: str) -> dict:
    """CNPJ, nome e classificação de um FII: lista da B3 e, se não estiver lá, ISIN na CVM."""
    ticker = ticker.strip().upper()
    if not re.fullmatch(r'[A-Z0-9]{4}\d{0,2}[A-Z]?', ticker):
        raise ValueError(f'ticker de FII inválido: {ticker!r}. Exemplo: HGLG11')
    codigo = ticker[:4]

    try:
        b3 = _b3.detalhe(codigo)
    except requests.RequestException as e:
        logger.warning('b3: consulta de %s falhou (%s); usando o ISIN da CVM', ticker, e)
        b3 = None
    if b3 is not None and b3.get('cnpj'):
        out = {
            'cnpj': _cnpj(b3['cnpj']),
            'nome': (b3.get('fundName') or '').strip(),
            'classificacao': (b3.get('classification') or '').strip(),
        }
        logger.debug('fii: %s -> %s (B3)', ticker, out['cnpj'])
        return out

    cvm = _cvm.por_isin(codigo)
    if cvm is None:
        raise ValueError(f'{ticker} não encontrado entre os FIIs da B3 e da CVM')
    logger.info('fii: %s fora da lista da B3, encontrado pelo ISIN na CVM', ticker)
    return {**cvm, 'classificacao': ''}


def _anos(ano_inicio: int | None, ano_fim: int | None) -> range:
    fim = ano_fim or datetime.date.today().year
    inicio = ano_inicio if ano_inicio is not None else fim - 1
    if inicio > fim:
        raise ValueError(f'ano inicial {inicio} depois do final {fim}')
    return range(inicio, fim + 1)


def _fim_do_mes(datas: pd.Series) -> pd.Series:
    return (pd.to_datetime(datas) + pd.offsets.MonthEnd(0)).dt.date.astype(str)


def _numeros(df: pd.DataFrame, colunas: dict[str, str]) -> pd.DataFrame:
    return df[list(colunas)].apply(pd.to_numeric, errors='coerce').rename(columns=colunas)


def indicadores(
    ticker: str, ano_inicio: int | None = None, ano_fim: int | None = None
) -> pd.DataFrame:
    """Histórico mensal do informe mensal da CVM: patrimônio, valor patrimonial da cota, cotistas e retornos.

    `data` é o fim do mês de referência. Percentuais são frações (0.0071 = 0,71%) e do mês;
    `dy_patrimonial` é sobre o valor patrimonial da cota, não sobre o preço em bolsa.
    Default: ano corrente e o anterior. Valores como informados pelo administrador.
    Colunas: ticker, data, patrimonio_liquido, valor_patrimonial_cota, cotas, cotistas, ativo,
    dy_patrimonial, rentabilidade_efetiva, rentabilidade_patrimonial, amortizacao,
    taxa_administracao.
    """
    ticker = ticker.strip().upper()
    emp = fundo(ticker)
    df = _cvm.do_fundo('mensal', 'complemento', _anos(ano_inicio, ano_fim), emp['cnpj'])
    if df.empty:
        return pd.DataFrame(columns=COLUNAS_INDICADORES)
    df = df.drop_duplicates('Data_Referencia', keep='last')
    out = _numeros(df, _INDICADORES).assign(ticker=ticker, data=_fim_do_mes(df['Data_Referencia']))
    out = out[COLUNAS_INDICADORES].reset_index(drop=True)
    logger.debug('fii: %s indicadores -> %d linhas', ticker, len(out))
    return out


def info(ticker: str) -> dict:
    """Cadastro do FII e os números do último informe mensal: patrimônio, valor da cota e cotistas."""
    ticker = ticker.strip().upper()
    emp = fundo(ticker)
    out = {'ticker': ticker, **emp}

    anos = _anos(None, None)
    geral = _cvm.do_fundo('mensal', 'geral', anos, emp['cnpj'])
    numeros = _cvm.do_fundo('mensal', 'complemento', anos, emp['cnpj'])
    if geral.empty or numeros.empty:
        logger.warning('fii: %s sem informe mensal na CVM em %d-%d', ticker, anos[0], anos[-1])
        return out

    cadastro = geral.iloc[-1]
    out.update({v: '' if pd.isna(cadastro[k]) else cadastro[k] for k, v in _CADASTRO.items()})
    out['cnpj_administrador'] = _cnpj(out['cnpj_administrador'])
    ultimo = numeros.tail(1)
    out['data'] = _fim_do_mes(ultimo['Data_Referencia']).iloc[0]
    valores = _numeros(ultimo, _INDICADORES).iloc[0]
    for campo in _RESUMO:
        valor = None if pd.isna(valores[campo]) else float(valores[campo])
        out[campo] = int(valor) if valor is not None and valor.is_integer() else valor
    logger.debug('fii: %s info com dados de %s', ticker, out['data'])
    return out
