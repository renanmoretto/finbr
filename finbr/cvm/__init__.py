"""Demonstrações, capital e documentos de companhias abertas a partir dos dados abertos da CVM.

Fonte: https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ (DFP anual, ITR trimestral, FCA cadastro, FRE formulário de
referência, IPE documentos periódicos e eventuais).
"""

from __future__ import annotations

import datetime
import io
import logging
import math
import re
import unicodedata
import zipfile
from typing import Literal

import pandas as pd
import requests

from .. import _cache
from .._http import USER_AGENT
from . import _b3

_URL = 'https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC'
_DIA = 24 * _cache.HORA

logger = logging.getLogger(__name__)

Tipo = Literal['resultados', 'balanco', 'fluxo']
Periodo = Literal['anual', 'trimestral']

DEMONSTRACOES: dict[str, tuple[list[str], bool]] = {
    'resultados': (['DRE'], False),
    'balanco': (['BPA', 'BPP'], True),
    'fluxo': (['DFC_MI', 'DFC_MD'], False),
}

COLUNAS = ['ticker', 'data', 'conta', 'descricao', 'valor']

_QUANTIDADES = {
    'QT_ACAO_ORDIN_CAP_INTEGR': 'on',
    'QT_ACAO_PREF_CAP_INTEGR': 'pn',
    'QT_ACAO_TOTAL_CAP_INTEGR': 'total',
    'QT_ACAO_ORDIN_TESOURO': 'tesouro_on',
    'QT_ACAO_PREF_TESOURO': 'tesouro_pn',
    'QT_ACAO_TOTAL_TESOURO': 'tesouro_total',
}
COLUNAS_CAPITAL = ['ticker', 'data', *_QUANTIDADES.values()]

_CAMPOS_IPE = {
    'Data_Entrega': 'data',
    'Data_Referencia': 'data_referencia',
    'Categoria': 'categoria',
    'Tipo': 'tipo',
    'Especie': 'especie',
    'Assunto': 'assunto',
    'Versao': 'versao',
    'Link_Download': 'link',
}
COLUNAS_DOCUMENTOS = ['ticker', *_CAMPOS_IPE.values()]


def _ttl(ano: int) -> float:
    return _DIA if ano >= datetime.date.today().year - 1 else 30 * _DIA


def _download(url: str) -> bytes:
    logger.info('cvm: baixando %s', url)
    response = requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=300)
    if response.status_code == 404:
        raise FileNotFoundError(url)
    response.raise_for_status()
    logger.debug('cvm: %s (%d bytes)', url, len(response.content))
    return response.content


def _zip(doc: str, ano: int) -> zipfile.ZipFile | None:
    nome = f'{doc.lower()}_cia_aberta_{ano}.zip'
    url = f'{_URL}/{doc}/DADOS/{nome}'
    try:
        conteudo = _cache.obter(f'cvm/{nome}', _ttl(ano), lambda: _download(url))
    except FileNotFoundError:
        logger.debug('cvm: %s não existe', url)
        return None
    return zipfile.ZipFile(io.BytesIO(conteudo))


def _ler_csv(z: zipfile.ZipFile, nome: str) -> pd.DataFrame:
    with z.open(nome) as f:
        df = pd.read_csv(f, sep=';', encoding='latin-1', dtype=str)
    logger.debug('cvm: %s com %d linhas', nome, len(df))
    return df


def empresa(ticker: str) -> dict:
    """CNPJ e nome da companhia de um ticker, pelo FCA da CVM e, se faltar nele, pela lista da B3."""
    ticker = ticker.strip().upper()
    hoje = datetime.date.today()
    cadastros = []
    for ano in (hoje.year, hoje.year - 1):
        z = _zip('FCA', ano)
        if z is None:
            continue
        df = _ler_csv(z, f'fca_cia_aberta_valor_mobiliario_{ano}.csv')
        cadastros.append(df)
        codigos = df['Codigo_Negociacao'].fillna('').str.strip().str.upper()
        linhas = df[codigos == ticker]
        if linhas.empty:
            linhas = df[codigos.str[:4] == ticker[:4]]
        if not linhas.empty:
            linha = linhas.iloc[-1]
            logger.debug('cvm: %s -> %s (FCA %d)', ticker, linha['CNPJ_Companhia'], ano)
            return {'cnpj': linha['CNPJ_Companhia'], 'nome': linha['Nome_Empresarial']}

    emissor = _b3.emissor(ticker[:4])
    if emissor is not None:
        logger.info('cvm: %s sem ticker no FCA; pela B3 é %s', ticker, emissor['nome'])
        return _empresa_do_emissor(emissor, cadastros)

    dica = f'; se for um FII, use `finbr fii {ticker}`' if ticker.endswith('11') else ''
    raise ValueError(f'ticker {ticker} não encontrado no cadastro da CVM (FCA) nem na B3{dica}')


def _empresa_do_emissor(emissor: dict, cadastros: list[pd.DataFrame]) -> dict:
    """Troca o CNPJ da B3, que pode ser de uma filial, pelo que a companhia usa na CVM."""
    raiz = emissor['cnpj'][:8]
    for df in cadastros:
        linhas = df[df['CNPJ_Companhia'].str.replace(r'\D', '', regex=True).str[:8] == raiz]
        if not linhas.empty:
            linha = linhas.iloc[-1]
            return {'cnpj': linha['CNPJ_Companhia'], 'nome': linha['Nome_Empresarial']}
    c = emissor['cnpj']
    logger.warning('cvm: %s não está no FCA; usando o CNPJ da B3', emissor['nome'])
    return {'cnpj': f'{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}', 'nome': emissor['nome']}


def _bruto(
    cnpj: str, siglas: list[str], docs: list[str], anos: range, consolidado: bool
) -> pd.DataFrame:
    sufixo = 'con' if consolidado else 'ind'
    frames = []
    for ano in anos:
        for doc in docs:
            z = _zip(doc, ano)
            if z is None:
                continue
            nomes = set(z.namelist())
            for sigla in siglas:
                nome = f'{doc.lower()}_cia_aberta_{sigla}_{sufixo}_{ano}.csv'
                if nome not in nomes:
                    continue
                df = _ler_csv(z, nome)
                df = df[df['CNPJ_CIA'] == cnpj]
                if not df.empty:
                    frames.append(df.assign(DOC=doc, SIGLA=sigla))
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _limpa(df: pd.DataFrame, siglas: list[str], completo: bool) -> pd.DataFrame:
    df = df[df['ORDEM_EXERC'] == 'ÚLTIMO']

    if siglas == ['DFC_MI', 'DFC_MD']:
        usada = 'DFC_MI' if (df['SIGLA'] == 'DFC_MI').any() else 'DFC_MD'
        df = df[df['SIGLA'] == usada]
        logger.debug('cvm: fluxo de caixa pelo método %s', usada)

    versao = df['VERSAO'].astype(int)
    df = df[versao == versao.groupby([df['DOC'], df['DT_REFER']]).transform('max')]

    if not completo:
        df = df[df['ST_CONTA_FIXA'] == 'S']

    valor = pd.to_numeric(df['VL_CONTA'], errors='coerce')
    escala = df['ESCALA_MOEDA'].map({'MIL': 1000.0, 'UNIDADE': 1.0}).fillna(1.0)
    por_acao = df['CD_CONTA'].str.startswith('3.99')
    datas = {'DT_FIM_EXERC': pd.to_datetime(df['DT_FIM_EXERC'])}
    if 'DT_INI_EXERC' in df.columns:
        datas['DT_INI_EXERC'] = pd.to_datetime(df['DT_INI_EXERC'])
    return df.assign(valor=valor.where(por_acao, valor * escala), **datas)


def _meses(inicio: pd.Timestamp, fim: pd.Timestamp) -> int:
    return (fim.year - inicio.year) * 12 + fim.month - inicio.month + 1


def _trimestres(df: pd.DataFrame) -> pd.DataFrame:
    """Converte fluxos acumulados no ano (ITR 3M/6M/9M + DFP 12M) em valores de cada trimestre."""
    acumulado = df[
        df['DT_INI_EXERC']
        == df.groupby(['CD_CONTA', 'DT_FIM_EXERC'])['DT_INI_EXERC'].transform('min')
    ]
    acumulado = acumulado.sort_values(['CD_CONTA', 'DT_INI_EXERC', 'DT_FIM_EXERC'])

    grupo = acumulado.groupby(['CD_CONTA', 'DT_INI_EXERC'])
    anterior_valor = grupo['valor'].shift()
    anterior_fim = grupo['DT_FIM_EXERC'].shift()

    meses_ytd = [_meses(i, f) for i, f in zip(acumulado['DT_INI_EXERC'], acumulado['DT_FIM_EXERC'])]
    meses_gap = [
        None if pd.isna(a) else _meses(a + pd.Timedelta(days=1), f)
        for a, f in zip(anterior_fim, acumulado['DT_FIM_EXERC'])
    ]
    primeiro = anterior_fim.isna()
    valido = [
        (p and m == 3) or (not p and g == 3) for p, m, g in zip(primeiro, meses_ytd, meses_gap)
    ]

    acumulado = acumulado.assign(
        valor=acumulado['valor'].where(primeiro, acumulado['valor'] - anterior_valor)
    )
    descartados = len(acumulado) - sum(valido)
    if descartados:
        logger.debug(
            'cvm: %d linhas sem trimestre anterior para descontar, descartadas', descartados
        )
    return acumulado[valido]


def demonstracao(
    ticker: str,
    tipo: Tipo,
    periodo: Periodo = 'anual',
    ano_inicio: int | None = None,
    ano_fim: int | None = None,
    consolidado: bool = True,
    completo: bool = False,
) -> pd.DataFrame:
    """Demonstração financeira de uma companhia aberta, em reais, formato longo.

    tipo: resultados (DRE) | balanco (BPA + BPP) | fluxo (DFC, método indireto ou direto).
    periodo: anual (DFP) ou trimestral (ITR; o 4º trimestre de DRE e DFC é DFP menos 9 meses).
    Default: ano corrente e os 5 anteriores no anual, e os 2 anteriores no trimestral. Só contas padronizadas da CVM, a menos
    que completo=True. Consolidado, com fallback para individual quando a companhia não consolida.
    Colunas: ticker, data, conta, descricao, valor.
    """
    if tipo not in DEMONSTRACOES:
        raise ValueError(f'tipo inválido: {tipo!r}. Use: {", ".join(DEMONSTRACOES)}')
    if periodo not in ('anual', 'trimestral'):
        raise ValueError(f'periodo inválido: {periodo!r}. Use: anual | trimestral')

    ticker = ticker.strip().upper()
    ano_fim = ano_fim or datetime.date.today().year
    if ano_inicio is None:
        ano_inicio = ano_fim - (5 if periodo == 'anual' else 2)
    anos = range(ano_inicio, ano_fim + 1)
    docs = ['DFP'] if periodo == 'anual' else ['DFP', 'ITR']
    siglas, estoque = DEMONSTRACOES[tipo]

    emp = empresa(ticker)
    logger.debug(
        'cvm: %s %s %s %d-%d (%s)', ticker, tipo, periodo, ano_inicio, ano_fim, emp['nome']
    )

    bruto = _bruto(emp['cnpj'], siglas, docs, anos, consolidado)
    if bruto.empty and consolidado:
        logger.info('cvm: %s sem demonstração consolidada, usando a individual', ticker)
        bruto = _bruto(emp['cnpj'], siglas, docs, anos, consolidado=False)
    if bruto.empty:
        return pd.DataFrame(columns=COLUNAS)

    df = _limpa(bruto, siglas, completo)
    if not estoque and periodo == 'trimestral':
        df = _trimestres(df)

    df = df.drop_duplicates(['DT_FIM_EXERC', 'CD_CONTA'], keep='last')
    out = pd.DataFrame(
        {
            'ticker': ticker,
            'data': df['DT_FIM_EXERC'].dt.date.astype(str),
            'conta': df['CD_CONTA'],
            'descricao': df['DS_CONTA'],
            'valor': df['valor'],
        }
    )
    out = out.sort_values(['data', 'conta']).reset_index(drop=True)
    logger.debug('cvm: %s %s -> %d linhas', ticker, tipo, len(out))
    return out


def _csv_empresa(doc: str, tabela: str, ano: int, coluna_cnpj: str, cnpj: str) -> pd.DataFrame:
    z = _zip(doc, ano)
    nome = f'{doc.lower()}_cia_aberta_{tabela}_{ano}.csv'
    if z is None or nome not in z.namelist():
        logger.debug('cvm: %s indisponível', nome)
        return pd.DataFrame()
    df = _ler_csv(z, nome)
    return df[df[coluna_cnpj] == cnpj]


def _referencias_capital(cnpj: str, anos: range) -> list[float]:
    """Totais de ações da companhia no FRE, que sempre informa em unidades."""
    totais: set[float] = set()
    for ano in anos:
        df = _csv_empresa('FRE', 'capital_social', ano, 'CNPJ_Companhia', cnpj)
        if df.empty:
            continue
        df = df[df['Tipo_Capital'] != 'Capital Autorizado']
        valores = pd.to_numeric(df['Quantidade_Total_Acoes'], errors='coerce')
        totais.update(valores[valores > 0])
    return sorted(totais)


def _escala_acoes(total: float, referencias: list[float]) -> int:
    """1 ou 1000: a escala que deixa o total mais próximo de algum total do FRE."""
    if not referencias or not total > 0:
        return 1

    def distancia(escala: int) -> float:
        return min(abs(math.log10(total * escala / r)) for r in referencias)

    return min((1, 1000), key=distancia)


def capital(ticker: str, ano_inicio: int | None = None, ano_fim: int | None = None) -> pd.DataFrame:
    """Número de ações do capital integralizado e em tesouraria por trimestre (ITR e DFP).

    Parte das companhias informa em milhares sem indicar isso no arquivo. A escala é inferida
    pelo total de ações do FRE e o resultado sai sempre em unidades; nesses casos a precisão é
    de mil ações. Sem FRE para comparar, os valores saem como informados, com um aviso no log.
    Default: ano corrente e o anterior.
    Algumas companhias (ex. Vale em 2026) informam o total já sem as ações em tesouraria.
    Colunas: ticker, data, on, pn, total, tesouro_on, tesouro_pn, tesouro_total.
    """
    ticker = ticker.strip().upper()
    ano_fim = ano_fim or datetime.date.today().year
    if ano_inicio is None:
        ano_inicio = ano_fim - 1
    anos = range(ano_inicio, ano_fim + 1)

    emp = empresa(ticker)
    logger.debug('cvm: %s capital %d-%d (%s)', ticker, ano_inicio, ano_fim, emp['nome'])

    frames = [
        _csv_empresa(doc, 'composicao_capital', ano, 'CNPJ_CIA', emp['cnpj'])
        for ano in anos
        for doc in ('ITR', 'DFP')
    ]
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=COLUNAS_CAPITAL)

    df = pd.concat(frames, ignore_index=True)
    df = df.assign(VERSAO=df['VERSAO'].astype(int)).sort_values(['DT_REFER', 'VERSAO'])
    df = df.drop_duplicates('DT_REFER', keep='last')

    quantidades = df[list(_QUANTIDADES)].apply(pd.to_numeric, errors='coerce').fillna(0)
    referencias = _referencias_capital(emp['cnpj'], anos)
    if not referencias:
        logger.warning(
            'cvm: %s sem FRE para conferir a escala; ações como informadas (podem estar em milhares)',
            ticker,
        )
    escala = quantidades['QT_ACAO_TOTAL_CAP_INTEGR'].map(lambda t: _escala_acoes(t, referencias))
    if (escala == 1000).any():
        logger.info(
            'cvm: %s informa ações em milhares em %d de %d datas, convertido para unidades',
            ticker,
            (escala == 1000).sum(),
            len(escala),
        )

    out = quantidades.mul(escala, axis=0).astype('int64').rename(columns=_QUANTIDADES)
    out.insert(0, 'data', df['DT_REFER'])
    out.insert(0, 'ticker', ticker)
    out = out[COLUNAS_CAPITAL].reset_index(drop=True)
    logger.debug('cvm: %s capital -> %d linhas', ticker, len(out))
    return out


def _normaliza(texto: str) -> str:
    sem_acento = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', ' ', sem_acento.lower()).strip()


def _filtra_tipo(df: pd.DataFrame, tipo: str) -> pd.DataFrame:
    """Nome exato de categoria, tipo ou espécie; se não houver nenhum, trecho do nome."""
    alvo = _normaliza(tipo)
    campos = ['Categoria', 'Tipo', 'Especie']
    nomes = {v: _normaliza(v) for c in campos for v in df[c].dropna().unique()}
    aceitos = {v for v, n in nomes.items() if n == alvo}
    if not aceitos and alvo:
        aceitos = {v for v, n in nomes.items() if alvo in n}
    if not aceitos:
        categorias = ', '.join(sorted(df['Categoria'].dropna().unique()))
        raise ValueError(f'tipo de documento {tipo!r} não encontrado. Categorias: {categorias}')
    logger.debug('cvm: tipo %r -> %s', tipo, sorted(aceitos))
    return df[df[campos].isin(aceitos).any(axis=1)]


def documentos(
    ticker: str,
    data_inicio: datetime.date | None = None,
    data_fim: datetime.date | None = None,
    tipo: str | None = None,
) -> pd.DataFrame:
    """Documentos entregues à CVM (fatos relevantes, releases, comunicados, atas...) com link do PDF.

    `tipo` filtra por categoria, tipo ou espécie, sem diferenciar acentos e maiúsculas: 'fato
    relevante', 'release', 'comunicado ao mercado', 'ata'. O período é o da data de entrega;
    default: últimos 12 meses. A CVM atualiza o arquivo uma vez por semana, então os documentos
    dos últimos dias podem faltar. Reapresentações aparecem como linhas próprias, com `versao`
    maior. Mais recentes primeiro.
    Colunas: ticker, data, data_referencia, categoria, tipo, especie, assunto, versao, link.
    """
    ticker = ticker.strip().upper()
    data_fim = data_fim or datetime.date.today()
    data_inicio = data_inicio or data_fim - datetime.timedelta(days=365)
    if data_inicio > data_fim:
        raise ValueError(f'data inicial {data_inicio} depois da final {data_fim}')

    emp = empresa(ticker)
    logger.debug('cvm: %s documentos %s a %s (%s)', ticker, data_inicio, data_fim, emp['nome'])

    frames = []
    for ano in range(data_inicio.year, data_fim.year + 1):
        z = _zip('IPE', ano)
        if z is not None:
            frames.append(_ler_csv(z, f'ipe_cia_aberta_{ano}.csv'))
    if not frames:
        logger.warning('cvm: sem arquivo de documentos entre %s e %s', data_inicio, data_fim)
        return pd.DataFrame(columns=COLUNAS_DOCUMENTOS)

    df = pd.concat(frames, ignore_index=True)
    ultima = df['Data_Entrega'].max()
    logger.info('cvm: documentos disponíveis até %s (atualização semanal)', ultima)
    if tipo is not None:
        df = _filtra_tipo(df, tipo)

    entrega = df['Data_Entrega']
    df = df[
        (df['CNPJ_Companhia'] == emp['cnpj'])
        & (entrega >= data_inicio.isoformat())
        & (entrega <= data_fim.isoformat())
    ].drop_duplicates()
    if df.empty:
        logger.warning(
            'cvm: %s sem documentos entre %s e %s; o arquivo da CVM vai até %s',
            ticker,
            data_inicio,
            data_fim,
            ultima,
        )

    out = df[list(_CAMPOS_IPE)].rename(columns=_CAMPOS_IPE).fillna('')
    out = out.assign(assunto=out['assunto'].str.replace('||', '; ', regex=False), ticker=ticker)
    out = out.sort_values('data', ascending=False, kind='stable')
    out = out[COLUNAS_DOCUMENTOS].reset_index(drop=True)
    logger.debug('cvm: %s documentos -> %d linhas', ticker, len(out))
    return out
