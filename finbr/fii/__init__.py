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
from ._contas import BALANCO, RESULTADOS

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
COLUNAS_BALANCO = ['ticker', 'data', 'conta', 'descricao', 'valor']
COLUNAS_RESULTADOS = ['ticker', 'data', 'descricao', 'contabil', 'financeiro']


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


def _datas(
    informe: _cvm.Informe, ticker: str, cnpj: str, ano_inicio: int | None, ano_fim: int | None
) -> list[str]:
    """Datas de referência entregues no período; sem período, só a última."""
    anos = _anos(ano_inicio, ano_fim)
    datas = _cvm.datas(informe, anos, cnpj)
    if not datas:
        raise ValueError(f'{ticker} sem informe {informe} na CVM em {anos[0]}-{anos[-1]}')
    return datas[-1:] if ano_inicio is None and ano_fim is None else datas


def _valor(linha: pd.Series, colunas: tuple[str, ...]) -> float:
    valores = [pd.to_numeric(linha[c], errors='coerce') for c in colunas if c in linha.index]
    preenchidos = [float(v) for v in valores if not pd.isna(v)]
    return next((v for v in preenchidos if v != 0), preenchidos[0] if preenchidos else float('nan'))


def balanco(
    ticker: str,
    ano_inicio: int | None = None,
    ano_fim: int | None = None,
    completo: bool = False,
) -> pd.DataFrame:
    """Ativos e passivos do informe mensal da CVM, em reais, com a numeração do formulário.

    Default: só o último mês; com `ano_inicio`/`ano_fim`, todos os meses do período. Contas
    zeradas ficam de fora, a menos que `completo=True`.
    Colunas: ticker, data, conta, descricao, valor.
    """
    ticker = ticker.strip().upper()
    cnpj = fundo(ticker)['cnpj']
    datas = _datas('mensal', ticker, cnpj, ano_inicio, ano_fim)
    anos = _anos(ano_inicio, ano_fim)

    por_data: dict[str, list[pd.Series]] = {}
    for nome in ('complemento', 'ativo_passivo'):
        for _, linha in _cvm.do_fundo('mensal', nome, anos, cnpj).iterrows():
            por_data.setdefault(linha['Data_Referencia'], []).append(linha)

    linhas = []
    for data in datas:
        if data not in por_data:
            logger.warning('fii: %s sem balanço no informe de %s', ticker, data)
            continue
        juntas = pd.concat(por_data[data])
        juntas = juntas[~juntas.index.duplicated(keep='last')]
        linhas += [(data, conta, desc, _valor(juntas, cols)) for conta, desc, cols in BALANCO]
    df = pd.DataFrame(linhas, columns=COLUNAS_BALANCO[1:])
    if not completo:
        df = df[df['valor'].fillna(0) != 0]
    df = df.assign(ticker=ticker, data=_fim_do_mes(df['data']))
    logger.debug('fii: %s balanco -> %d linhas', ticker, len(df))
    return df[COLUNAS_BALANCO].reset_index(drop=True)


def resultados(
    ticker: str,
    ano_inicio: int | None = None,
    ano_fim: int | None = None,
    completo: bool = False,
) -> pd.DataFrame:
    """Resultado do informe trimestral da CVM, em reais: aluguéis, vendas, títulos, despesas e distribuição.

    `contabil` segue a competência e `financeiro` o caixa, que é a base da distribuição. As
    linhas a partir de 'Resultado líquido acumulado no trimestre/semestre' acumulam o semestre
    no 2º e no 4º trimestre; as demais são só do trimestre. 'Fração do resultado financeiro
    declarada' é uma fração (0.95 = 95%). Default: ano corrente e o anterior. Linhas zeradas
    ficam de fora, a menos que `completo=True`.
    Colunas: ticker, data, descricao, contabil, financeiro.
    """
    ticker = ticker.strip().upper()
    cnpj = fundo(ticker)['cnpj']
    informes = _cvm.do_fundo(
        'trimestral', 'resultado_contabil_financeiro', _anos(ano_inicio, ano_fim), cnpj
    )
    if informes.empty:
        return pd.DataFrame(columns=COLUNAS_RESULTADOS)
    informes = informes.drop_duplicates('Data_Referencia', keep='last')

    linhas = [
        (
            linha['Data_Referencia'],
            descricao,
            _valor(linha, (contabil,) if contabil else ()),
            _valor(linha, (financeiro,) if financeiro else ()),
        )
        for _, linha in informes.iterrows()
        for descricao, contabil, financeiro in RESULTADOS
    ]
    df = pd.DataFrame(linhas, columns=COLUNAS_RESULTADOS[1:])
    if not completo:
        df = df[(df[['contabil', 'financeiro']].fillna(0) != 0).any(axis=1)]
    df = df.assign(ticker=ticker, data=_fim_do_mes(df['data']))
    logger.debug('fii: %s resultados -> %d linhas', ticker, len(df))
    return df[COLUNAS_RESULTADOS].reset_index(drop=True)
