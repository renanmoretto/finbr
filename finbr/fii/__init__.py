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

from .. import fundamentus
from ..cvm import _normaliza
from . import _b3, _cvm, _fnet, _texto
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
_ATIVOS = {
    'Tipo': 'tipo',
    'Emissor': 'emissor',
    'CNPJ_Emissor': 'cnpj_emissor',
    'Nome_Ativo': 'nome',
    'Codigo_Acao': 'codigo',
    'Emissao': 'emissao',
    'Serie': 'serie',
    'Data_Vencimento': 'vencimento',
}
_ATIVOS_NUMEROS = {'Quantidade': 'quantidade', 'Valor': 'valor'}
_IMOVEIS = {
    'Classe': 'classe',
    'Nome_Imovel': 'imovel',
    'Endereco': 'endereco',
    'Outras_Caracteristicas_Relevantes': 'caracteristicas',
}
_IMOVEIS_NUMEROS = {
    'Area': 'area',
    'Numero_Unidades': 'unidades',
    'Percentual_Vacancia': 'vacancia',
    'Percentual_Inadimplencia': 'inadimplencia',
    'Percentual_Receitas_FII': 'receita_fii',
    'Percentual_Locado': 'locado',
    'Percentual_Vendido': 'vendido',
    'Percentual_Conclusao_Obras_Realizado': 'obras_realizado',
    'Percentual_Conclusao_Obras_Previsto': 'obras_previsto',
    'Custo_Construcao_Realizado': 'custo_realizado',
    'Custo_Construcao_Previsto': 'custo_previsto',
    'Percentual_Imovel_Total_Investido': 'total_investido',
}
_INQUILINOS = {'Nome_Imovel': 'imovel', 'Setor_Atuacao': 'setor'}
_INQUILINOS_NUMEROS = {
    'Percentual_Receita_Imovel': 'receita_imovel',
    'Percentual_Receitas_FII': 'receita_fii',
}
COLUNAS_ATIVOS = ['ticker', 'data', *_ATIVOS.values(), *_ATIVOS_NUMEROS.values()]
COLUNAS_IMOVEIS = [
    'ticker',
    'data',
    'classe',
    'imovel',
    'endereco',
    *_IMOVEIS_NUMEROS.values(),
    'caracteristicas',
]
COLUNAS_INQUILINOS = ['ticker', 'data', *_INQUILINOS.values(), *_INQUILINOS_NUMEROS.values()]
COLUNAS_PROVENTOS = ['ticker', 'data_com', 'data_pagamento', 'tipo', 'valor']
COLUNAS_DOCUMENTOS = [
    'ticker',
    'id',
    'data',
    'data_referencia',
    'categoria',
    'tipo',
    'especie',
    'situacao',
    'versao',
    'link',
]
_SITUACOES = {'A': 'ativo', 'I': 'inativo', 'C': 'cancelado'}
COLUNAS_RESULTADOS = ['ticker', 'data', 'descricao', 'contabil', 'financeiro']


def _cnpj(digitos: str) -> str:
    d = re.sub(r'\D', '', digitos)
    if len(d) < 11:
        return ''
    d = d.zfill(14)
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


def _trimestral(
    ticker: str,
    cnpj: str,
    nome: str,
    textos: dict[str, str],
    numeros: dict[str, str],
    ano_inicio: int | None,
    ano_fim: int | None,
) -> pd.DataFrame:
    """Linhas de uma tabela do informe trimestral, uma por ativo, com `data` ainda como na CVM."""
    datas = _datas('trimestral', ticker, cnpj, ano_inicio, ano_fim)
    df = _cvm.do_fundo('trimestral', nome, _anos(ano_inicio, ano_fim), cnpj)
    if not df.empty:
        df = df[df['Data_Referencia'].isin(datas)]
    logger.debug('fii: %s tabela %s em %s -> %d linhas', ticker, nome, datas, len(df))
    if df.empty:
        return pd.DataFrame(columns=['ticker', 'data', *textos.values(), *numeros.values()])
    out = _numeros(df, numeros)
    for coluna, novo in textos.items():
        out[novo] = df[coluna].fillna('').str.strip().replace('-', '')
    return out.assign(ticker=ticker, data=_fim_do_mes(df['Data_Referencia']))


def ativos(ticker: str, ano_inicio: int | None = None, ano_fim: int | None = None) -> pd.DataFrame:
    """Títulos na carteira pelo informe trimestral da CVM: CRIs, cotas de FIIs, ações de SPEs etc.

    Imóveis ficam em `imoveis`. Default: só o último trimestre; com `ano_inicio`/`ano_fim`,
    todos os trimestres do período. Maiores valores primeiro, em reais.
    Colunas: ticker, data, tipo, emissor, cnpj_emissor, nome, codigo, emissao, serie, vencimento,
    quantidade, valor.
    """
    ticker = ticker.strip().upper()
    cnpj = fundo(ticker)['cnpj']
    df = _trimestral(ticker, cnpj, 'ativo', _ATIVOS, _ATIVOS_NUMEROS, ano_inicio, ano_fim)
    df = df.assign(
        cnpj_emissor=df['cnpj_emissor'].map(_cnpj),
        vencimento=df['vencimento'].replace('1899-12-31', ''),
    )
    df = df.sort_values(['data', 'valor'], ascending=[True, False], kind='stable')
    return df[COLUNAS_ATIVOS].reset_index(drop=True)


def imoveis(ticker: str, ano_inicio: int | None = None, ano_fim: int | None = None) -> pd.DataFrame:
    """Imóveis e terrenos do informe trimestral da CVM: área, vacância, inadimplência e receita.

    Percentuais são frações: `receita_fii` é a parte do imóvel na receita do fundo e
    `total_investido` a parte no total investido. Cada classe preenche só os campos dela, ex.
    `vacancia` nos imóveis para renda e `obras_*` nos em construção. Imóveis de SPEs podem não
    aparecer; as SPEs ficam em `ativos`. Default: só o último trimestre.
    Colunas: ticker, data, classe, imovel, endereco, area (m²), unidades, vacancia, inadimplencia,
    receita_fii, locado, vendido, obras_realizado, obras_previsto, custo_realizado,
    custo_previsto, total_investido, caracteristicas.
    """
    ticker = ticker.strip().upper()
    cnpj = fundo(ticker)['cnpj']
    predios = _trimestral(ticker, cnpj, 'imovel', _IMOVEIS, _IMOVEIS_NUMEROS, ano_inicio, ano_fim)
    terrenos = _trimestral(
        ticker,
        cnpj,
        'terreno',
        {k: v for k, v in _IMOVEIS.items() if k not in ('Classe', 'Nome_Imovel')},
        {'Area': 'area', 'Percentual_Terreno_Total_Investido': 'total_investido'},
        ano_inicio,
        ano_fim,
    ).assign(classe='Terrenos', imovel='')
    partes = [df for df in (predios, terrenos) if not df.empty]
    if not partes:
        return pd.DataFrame(columns=COLUNAS_IMOVEIS)
    df = pd.concat(partes, ignore_index=True).reindex(columns=COLUNAS_IMOVEIS)
    df = df.sort_values(['data', 'classe', 'receita_fii'], ascending=[True, True, False])
    return df.reset_index(drop=True)


def inquilinos(
    ticker: str, ano_inicio: int | None = None, ano_fim: int | None = None
) -> pd.DataFrame:
    """Setor dos inquilinos de cada imóvel e a parte deles na receita, pelo informe trimestral.

    A CVM não divulga o nome dos inquilinos. `receita_imovel` e `receita_fii` são frações da
    receita do imóvel e do fundo. Default: só o último trimestre.
    Colunas: ticker, data, imovel, setor, receita_imovel, receita_fii.
    """
    ticker = ticker.strip().upper()
    cnpj = fundo(ticker)['cnpj']
    df = _trimestral(
        ticker,
        cnpj,
        'imovel_renda_acabado_inquilino',
        _INQUILINOS,
        _INQUILINOS_NUMEROS,
        ano_inicio,
        ano_fim,
    )
    modelo = df['setor'].str.fullmatch(r'Setor\s?(\d+|N)').astype(bool)
    zerado = (df[list(_INQUILINOS_NUMEROS.values())].fillna(0) == 0).all(axis=1)
    df = df[~(modelo & zerado)]
    df = df.sort_values(['data', 'receita_fii'], ascending=[True, False], kind='stable')
    return df[COLUNAS_INQUILINOS].reset_index(drop=True)


def proventos(ticker: str) -> pd.DataFrame:
    """Rendimentos e amortizações por cota, em reais, do mais recente ao mais antigo (Fundamentus).

    `data_com` é o último dia para ter a cota e receber o provento.
    Colunas: ticker, data_com, data_pagamento, tipo, valor.
    """
    ticker = ticker.strip().upper()
    fundo(ticker)
    df = pd.DataFrame(fundamentus.proventos_fii(ticker), columns=COLUNAS_PROVENTOS[1:])
    return df.assign(ticker=ticker)[COLUNAS_PROVENTOS]


def _data_iso(texto: str) -> str:
    """'17/12/2026 18:49' -> '2026-12-17'; '11/2026' -> '2026-11'."""
    return '-'.join(reversed(texto.split(' ')[0].split('/')))


def _tabela_documentos(ticker: str, brutos: list[dict]) -> pd.DataFrame:
    linhas = []
    for bruto in brutos:
        d = {k: v.strip() if isinstance(v, str) else v for k, v in bruto.items()}
        linhas.append(
            {
                'ticker': ticker,
                'id': d['id'],
                'data': _data_iso(d['dataEntrega'] or ''),
                'data_referencia': _data_iso(d['dataReferencia'] or ''),
                'categoria': d['categoriaDocumento'] or '',
                'tipo': d['tipoDocumento'] or '',
                'especie': d['especieDocumento'] or '',
                'situacao': _SITUACOES.get(d['situacaoDocumento'], d['situacaoDocumento'] or ''),
                'versao': d['versao'],
                'link': _fnet.link(d['id']),
            }
        )
    return pd.DataFrame(linhas, columns=COLUNAS_DOCUMENTOS)


def _filtra_tipo(df: pd.DataFrame, tipo: str) -> pd.DataFrame:
    """Nome exato de categoria, tipo ou espécie; se não houver nenhum, trecho do nome."""
    alvo = _normaliza(tipo)
    if not alvo:
        raise ValueError(f'tipo de documento inválido: {tipo!r}')
    nomes = df[['categoria', 'tipo', 'especie']].apply(lambda coluna: coluna.map(_normaliza))
    exato = (nomes == alvo).any(axis=1)
    if exato.any():
        return df[exato]
    return df[nomes.apply(lambda coluna: coluna.str.contains(alvo, regex=False)).any(axis=1)]


def _tipos(df: pd.DataFrame) -> str:
    return ', '.join(sorted(set(df['tipo'].where(df['tipo'] != '', df['categoria']))))


def documentos(
    ticker: str,
    data_inicio: datetime.date | None = None,
    data_fim: datetime.date | None = None,
    tipo: str | None = None,
) -> pd.DataFrame:
    """Documentos do fundo no FNET (relatórios, fatos relevantes, assembleias, informes...).

    `tipo` filtra por categoria, tipo ou espécie, sem diferenciar acentos e maiúsculas:
    'relatório gerencial', 'fato relevante', 'demonstrações financeiras'. O período é o da data
    de entrega; default: últimos 12 meses. `situacao` é 'inativo' quando uma versão mais nova
    substituiu o documento. O texto de qualquer um sai com `relatorio(ticker, id_documento=id)`.
    Mais recentes primeiro.
    Colunas: ticker, id, data, data_referencia, categoria, tipo, especie, situacao, versao, link.
    """
    ticker = ticker.strip().upper()
    data_fim = data_fim or datetime.date.today()
    data_inicio = data_inicio or data_fim - datetime.timedelta(days=365)
    if data_inicio > data_fim:
        raise ValueError(f'data inicial {data_inicio} depois da final {data_fim}')

    cnpj = fundo(ticker)['cnpj']
    df = _tabela_documentos(ticker, _fnet.listar(cnpj, data_inicio, data_fim))
    if df.empty:
        logger.warning('fnet: %s sem documentos entre %s e %s', ticker, data_inicio, data_fim)
    elif tipo is not None:
        filtrado = _filtra_tipo(df, tipo)
        if filtrado.empty:
            logger.warning(
                'fnet: %s sem %r entre %s e %s. Tipos no período: %s',
                ticker,
                tipo,
                data_inicio,
                data_fim,
                _tipos(df),
            )
        df = filtrado
    logger.debug('fnet: %s documentos -> %d linhas', ticker, len(df))
    return df.reset_index(drop=True)


def _mais_recente(df: pd.DataFrame) -> pd.Series:
    """O de referência mais nova; a reentrega de um relatório antigo não passa na frente."""
    referencia = df['data_referencia'].where(df['data_referencia'] != '', df['data'])
    referencia = referencia.where(referencia <= df['data'], df['data']).str[:7]
    ordem = df.assign(referencia=referencia)
    return ordem.sort_values(['referencia', 'data', 'id'], ascending=False).iloc[0]


def relatorio(ticker: str, tipo: str | None = None, id_documento: int | None = None) -> dict:
    """Texto do último relatório gerencial do fundo, ou de qualquer documento do FNET.

    `tipo` troca o relatório gerencial pelo documento ativo mais recente de outro tipo
    ('fato relevante', 'demonstrações financeiras'); `id_documento` pega um documento específico
    da lista de `documentos`. Lê PDF e os informes em HTML. PDF só com imagens sai sem texto.
    Chaves: as colunas de `documentos` mais `paginas` (lista com o texto de cada página).
    """
    if tipo is not None and id_documento is not None:
        raise ValueError('use tipo ou id, não os dois')
    ticker = ticker.strip().upper()
    df = _tabela_documentos(ticker, _fnet.listar(fundo(ticker)['cnpj']))
    if id_documento is not None:
        escolhidos = df[df['id'] == id_documento]
        if escolhidos.empty:
            raise ValueError(f'documento {id_documento} não encontrado entre os de {ticker}')
    else:
        tipo = tipo or 'Relatório Gerencial'
        vigentes = df[df['situacao'] == 'ativo']
        escolhidos = _filtra_tipo(vigentes, tipo) if not vigentes.empty else vigentes
        if escolhidos.empty:
            raise ValueError(
                f'{ticker} sem {tipo!r} no FNET. Tipos: {_tipos(vigentes) or "nenhum"}'
            )

    documento = _mais_recente(escolhidos)[COLUNAS_DOCUMENTOS].to_dict()
    documento = {k: v.item() if hasattr(v, 'item') else v for k, v in documento.items()}
    logger.debug('fnet: %s documento %s (%s)', ticker, documento['id'], documento['tipo'])
    paginas = _texto.paginas(_fnet.baixar(documento['id']))
    if not any(paginas):
        logger.warning(
            'fnet: documento %s sem texto (provavelmente imagens); abra %s',
            documento['id'],
            documento['link'],
        )
    return {**documento, 'paginas': paginas}
