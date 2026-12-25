"""Fundos de investimento (ações, multimercado, renda fixa e cambial) pelos dados abertos da CVM.

Fonte: https://dados.cvm.gov.br/dados/FI/ (registro de fundos e classes, informe diário, CDA).
O fundo é indicado pelo CNPJ, com ou sem pontuação, ou por um nome que só ele tenha.
"""

from __future__ import annotations

import datetime
import logging
import re

import pandas as pd
import polars as pl
import requests

from .. import correcao
from ..cvm import _normaliza
from . import _cvm

logger = logging.getLogger(__name__)

COLUNAS_BUSCA = [
    'cnpj',
    'nome',
    'classificacao',
    'situacao',
    'gestor',
    'patrimonio',
    'data_patrimonio',
]
COLUNAS_COTAS = [
    'data',
    'subclasse',
    'cota',
    'patrimonio',
    'captacao',
    'resgate',
    'cotistas',
]
COLUNAS_RENTABILIDADE = ['data', 'cota', 'retorno', 'cdi', 'acumulado', 'cdi_acumulado']
COLUNAS_CARTEIRA = [
    'data',
    'tipo',
    'ativo',
    'codigo',
    'descricao',
    'emissor',
    'vencimento',
    'quantidade',
    'valor',
    'percentual',
]

_CADASTRO = (
    'cnpj',
    'nome',
    'classificacao',
    'classificacao_anbima',
    'situacao',
    'inicio',
    'publico_alvo',
    'condominio',
    'exclusivo',
    'gestor',
    'administrador',
)
_CNPJ = re.compile(r'[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?[0-9]{2}')
_MAX_OPCOES = 10
_OCULTO_ACEITO = 0.05
_MAX_ARQUIVOS_CARTEIRA = 6
_MAX_NIVEIS = 5
_EMENDA_DIAS = 15
_EMENDA_SALTO = 0.03
_EMENDA_NOTAVEL = 0.005
_REPETICAO_DIAS = 3


def _pontua(cnpj: str) -> str:
    return f'{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}'


def _data(valor: datetime.date | str | None) -> datetime.date | None:
    return datetime.date.fromisoformat(valor) if isinstance(valor, str) else valor


def _classes(cadastro: dict[str, pl.DataFrame]) -> pl.DataFrame:
    """Uma linha por classe não cancelada de qualquer tipo, com os dados do fundo a que pertence."""
    fundos = cadastro['fundo'].select(
        'ID_Registro_Fundo',
        'CNPJ_Fundo',
        gestor='Gestor',
        administrador='Administrador',
        inicio='Data_Constituicao',
    )
    return (
        cadastro['classe']
        .filter(pl.col('Situacao') != 'Cancelado')
        .sort('Data_Registro', nulls_last=False)
        .unique('CNPJ_Classe', keep='last', maintain_order=True)
        .join(fundos, on='ID_Registro_Fundo', how='left')
        .select(
            'CNPJ_Fundo',
            'gestor',
            'administrador',
            'inicio',
            digitos='CNPJ_Classe',
            id_classe='ID_Registro_Classe',
            nome='Denominacao_Social',
            tipo='Tipo_Classe',
            classificacao='Classificacao',
            classificacao_anbima='Classificacao_Anbima',
            situacao='Situacao',
            publico_alvo='Publico_Alvo',
            condominio='Forma_Condominio',
            exclusivo='Exclusivo',
            patrimonio=pl.col('Patrimonio_Liquido').cast(pl.Float64, strict=False),
            data_patrimonio='Data_Patrimonio_Liquido',
        )
        .with_columns(
            cnpj=pl.col('digitos').map_elements(_pontua, return_dtype=pl.String),
            coberto=pl.col('tipo').str.contains('FIF'),
        )
    )


def _por_nome(classes: pl.DataFrame, nome: str) -> pl.DataFrame:
    palavras = _normaliza(nome).split()
    if not palavras:
        raise ValueError('informe o CNPJ ou parte do nome do fundo')
    nomes = [_normaliza(n or '') for n in classes['nome']]
    achados = classes.filter([all(p in n for p in palavras) for n in nomes])
    logger.debug('fundo: %d nomes com %s', achados.height, palavras)
    return achados.sort('patrimonio', descending=True, nulls_last=True)


def buscar(nome: str) -> pd.DataFrame:
    """Fundos com todas as palavras no nome, sem diferenciar acentos, do maior para o menor.

    Colunas: cnpj, nome, classificacao, situacao, gestor, patrimonio, data_patrimonio.
    """
    classes = _classes(_cvm.cadastro()).filter('coberto')
    return _por_nome(classes, nome).select(COLUNAS_BUSCA).to_pandas()


def _milhoes(valor: float | None) -> str:
    if valor is None:
        return 'patrimônio não informado'
    texto = f'{valor / 1e6:,.1f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return f'R$ {texto} mi'


def _varios(texto: str, achados: pl.DataFrame) -> ValueError:
    linhas = [
        f'{f["cnpj"]}  {_milhoes(f["patrimonio"])}  {f["nome"]}'
        for f in achados.head(_MAX_OPCOES).iter_rows(named=True)
    ]
    if achados.height > _MAX_OPCOES:
        linhas.append(f'e mais {achados.height - _MAX_OPCOES}: veja `finbr fundo buscar`')
    return ValueError(f'{achados.height} fundos para {texto!r}; use o CNPJ:\n' + '\n'.join(linhas))


def _nao_coberto(achado: dict) -> ValueError:
    tipo = achado['tipo'].replace('Classes de Cotas de Fundos ', '')
    if tipo == 'FII':
        dica = 'fundo imobiliário sai em `finbr fii <TICKER>`'
    else:
        dica = 'só há dados de fundos de ações, multimercado, renda fixa e cambiais'
    return ValueError(f'{achado["nome"]} ({achado["cnpj"]}) é {tipo}: {dica}')


def _sem_classe(cadastro: dict[str, pl.DataFrame], digitos: str) -> dict:
    """Fundo que saiu do registro ou ainda não se adaptou à Resolução 175: só há o cadastro antigo."""
    linhas = cadastro['fundo'].filter(pl.col('CNPJ_Fundo') == digitos).sort('Data_Registro')
    if linhas.is_empty():
        raise ValueError(f'CNPJ {_pontua(digitos)} não encontrado no registro de fundos da CVM')
    linha = linhas.row(-1, named=True)
    achado = {'cnpj': _pontua(digitos), 'nome': linha['Denominacao_Social']}
    if linha['Tipo_Fundo'] not in ('FI', 'FIF', 'FAPI', 'FACFIF'):
        raise _nao_coberto({**achado, 'tipo': linha['Tipo_Fundo']})
    logger.warning('%s consta como %r na CVM', achado['nome'], linha['Situacao'])
    vazio = dict.fromkeys((*_CADASTRO, 'id_classe', 'patrimonio', 'data_patrimonio'))
    return {
        **vazio,
        **achado,
        'situacao': linha['Situacao'],
        'inicio': linha['Data_Constituicao'],
        'gestor': linha['Gestor'],
        'administrador': linha['Administrador'],
    }


def _localiza(cadastro: dict[str, pl.DataFrame], identificador: str) -> dict:
    texto = identificador.strip()
    classes = _classes(cadastro)
    codigo = texto.upper()
    if _CNPJ.fullmatch(codigo) and any(c.isdigit() for c in codigo[:12]):
        digitos = re.sub(r'[^0-9A-Z]', '', codigo)
        achados = classes.filter(pl.col('digitos') == digitos)
        if achados.is_empty():
            achados = classes.filter(pl.col('CNPJ_Fundo') == digitos)
        if achados.is_empty():
            return _sem_classe(cadastro, digitos)
    elif re.fullmatch(r'[\d./\s-]+', texto):
        raise ValueError(f'CNPJ inválido: {texto!r} (são 14 dígitos, com ou sem pontuação)')
    else:
        achados = _por_nome(classes, texto)
        if achados.is_empty():
            fii = re.fullmatch(r'[A-Z]{4}11', codigo)
            dica = f'; se for um FII, use `finbr fii {codigo}`' if fii else ''
            raise ValueError(f'nenhum fundo ativo com {texto!r} no nome na CVM{dica}')
        cobertos = achados.filter('coberto')
        achados = achados if cobertos.is_empty() else cobertos
        exatos = achados.filter([_normaliza(n) == _normaliza(texto) for n in achados['nome']])
        achados = exatos if exatos.height == 1 else achados
    if achados.height > 1:
        raise _varios(texto, achados)
    achado = achados.row(0, named=True)
    if not achado['coberto']:
        raise _nao_coberto(achado)
    logger.info('fundo: %r -> %s (%s)', texto, achado['nome'], achado['cnpj'])
    return achado


def fundo(identificador: str) -> dict:
    """Cadastro do fundo de um CNPJ ou de um nome que só ele tenha.

    Se o nome servir a vários, o ValueError lista cada um com CNPJ e patrimônio.
    """
    achado = _localiza(_cvm.cadastro(), identificador)
    return {campo: achado[campo] for campo in _CADASTRO}


def _nomes_subclasses(cadastro: dict[str, pl.DataFrame], achado: dict) -> dict[str, str]:
    linhas = cadastro['subclasse'].filter(pl.col('ID_Registro_Classe') == achado['id_classe'])
    return dict(zip(linhas['ID_Subclasse'], linhas['Denominacao_Social']))


def _ultimas(diario: pl.DataFrame) -> pl.DataFrame:
    """Última linha de cada série ainda viva: subclasses, ou a classe se ela não tiver nenhuma."""
    if diario.is_empty():
        return diario
    ultimas = diario.group_by('subclasse', maintain_order=True).last()
    ultimas = ultimas.filter(
        pl.col('data') >= pl.col('data').max() - datetime.timedelta(days=_EMENDA_DIAS)
    )
    subclasses = ultimas.filter(pl.col('subclasse').is_not_null())
    return ultimas if subclasses.is_empty() else subclasses


def _escolhe_subclasse(
    vivas: list[str | None], nomes: dict[str, str], pedida: str | None
) -> str | None:
    """ID da subclasse pedida (pelo ID ou parte do nome), ou da única; várias sem escolha é erro."""
    lista = '\n'.join(f'{s}  {nomes.get(s, "")}'.rstrip() for s in vivas if s)
    if pedida is None:
        if len(vivas) == 1:
            return vivas[0]
        raise ValueError(
            f'o fundo tem {len(vivas)} subclasses, cada uma com a sua cota; '
            f'escolha com --subclasse:\n{lista}'
        )
    if not lista:
        raise ValueError('o fundo não tem subclasses')
    alvo = pedida.strip().upper()
    if alvo in vivas:
        return alvo
    palavras = _normaliza(pedida).split()
    achadas = [s for s in vivas if s and all(p in _normaliza(nomes.get(s) or '') for p in palavras)]
    if len(achadas) != 1 or not palavras:
        raise ValueError(f'{len(achadas)} subclasses para {pedida!r}; as do fundo são:\n{lista}')
    return achadas[0]


def _serie(diario: pl.DataFrame, subclasse: str | None) -> pl.DataFrame:
    """Dias de uma série, com cota positiva.

    Quando a classe passou a ter subclasses e a cota seguiu sem salto, junta o histórico da classe.
    """
    diario = diario.filter(pl.col('cota') > 0)
    if subclasse is None:
        return diario.filter(pl.col('subclasse').is_null())
    atual = diario.filter(pl.col('subclasse') == subclasse)
    if atual.is_empty():
        return atual
    comeco = atual['data'][0]
    antes = diario.filter(pl.col('subclasse').is_null() & (pl.col('data') < comeco))
    if antes.is_empty():
        return atual
    dias = (comeco - antes['data'][-1]).days
    salto = abs(atual['cota'][0] / antes['cota'][-1] - 1)
    if dias > _EMENDA_DIAS or salto > _EMENDA_SALTO:
        logger.warning(
            'a subclasse %s aparece em %s sem continuar a cota da classe; histórico só a partir daí',
            subclasse,
            comeco,
        )
        return atual
    logger.log(
        logging.WARNING if salto > _EMENDA_NOTAVEL else logging.INFO,
        'a cota junta a da classe até %s com a da subclasse %s desde %s (variação de %.2f%%)',
        antes['data'][-1],
        subclasse,
        comeco,
        100 * (atual['cota'][0] / antes['cota'][-1] - 1),
    )
    return pl.concat([antes, atual])


def _avisa_repeticao(serie: pl.DataFrame) -> None:
    """Avisa quando o administrador reenvia o mesmo informe: a cota para e o retorno sai menor."""
    campos = ['cota', 'patrimonio', 'captacao', 'resgate']
    if serie['cota'].n_unique() < 2:
        return
    ultima = serie.select(campos).row(-1)
    diferentes = [linha != ultima for linha in serie.select(campos).iter_rows()]
    dias = diferentes[::-1].index(True) if True in diferentes else 0
    if dias >= _REPETICAO_DIAS:
        logger.warning(
            'o informe repete os mesmos números há %d dias úteis, desde %s; a cota pode estar parada',
            dias,
            serie['data'][-dias],
        )


def _cdi(datas: list[datetime.date]) -> list[float | None]:
    """CDI acumulado entre cada par de datas seguidas; None se o Banco Central não responder."""
    if len(datas) < 2:
        return []
    try:
        taxas = correcao.taxas('cdi', datas[0], datas[-1])
    except (requests.RequestException, ValueError) as e:
        logger.warning('sem CDI do Banco Central para comparar: %s', e)
        return [None] * (len(datas) - 1)
    dias = taxas.index.date
    return [
        float((1 + taxas[(dias >= de) & (dias < ate)]).prod() - 1)
        for de, ate in zip(datas, datas[1:])
    ]


def _cota_em(serie: pl.DataFrame, data: datetime.date) -> dict | None:
    """Última cota até `data`, se não estiver mais de dez dias atrás."""
    antes = serie.filter(
        (pl.col('data') <= data) & (pl.col('data') >= data - datetime.timedelta(days=10))
    )
    return None if antes.is_empty() else antes.row(-1, named=True)


def _recente(cnpj: str) -> pl.DataFrame:
    atual = _cvm.mes_de(_cvm.hoje())
    return _cvm.diario(cnpj, [_cvm.soma_meses(atual, -1), atual])


def _retornos(
    cnpj: str, recente: pl.DataFrame, subclasse: str | None, data: datetime.date
) -> dict[str, float | None]:
    bases = {
        'mes': data.replace(day=1) - datetime.timedelta(days=1),
        'ano': datetime.date(data.year - 1, 12, 31),
        '12m': correcao._um_ano_antes(data),
    }
    faltam = {_cvm.mes_de(b) for b in bases.values()}
    if bases['12m'].day <= 10:
        faltam.add(_cvm.soma_meses(_cvm.mes_de(bases['12m']), -1))
    hoje = _cvm.mes_de(_cvm.hoje())
    faltam -= {hoje, _cvm.soma_meses(hoje, -1)}
    diario = pl.concat([_cvm.diario(cnpj, sorted(faltam)), recente]).sort(
        'data', maintain_order=True
    )
    serie = _serie(diario, subclasse).filter(pl.col('data') <= data)
    _avisa_repeticao(serie)
    ultima = serie.row(-1, named=True)
    saida: dict[str, float | None] = {}
    for periodo, limite in bases.items():
        base = _cota_em(serie, limite)
        if base is None:
            logger.info('fundo: sem cota em %s para o retorno %s', limite, periodo)
            saida[f'retorno_{periodo}'] = saida[f'cdi_{periodo}'] = None
            continue
        saida[f'retorno_{periodo}'] = round(ultima['cota'] / base['cota'] - 1, 6)
        cdi = _cdi([base['data'], ultima['data']])[0]
        saida[f'cdi_{periodo}'] = None if cdi is None else round(cdi, 6)
    return saida


def info(identificador: str, subclasse: str | None = None) -> dict:
    """Cadastro, patrimônio, cota, cotistas e retornos no mês, no ano e em 12 meses, ao lado do CDI.

    Com várias subclasses e sem `subclasse`, soma patrimônio e cotistas e deixa cota e retornos vazios.
    """
    cadastro = _cvm.cadastro()
    achado = _localiza(cadastro, identificador)
    nomes = _nomes_subclasses(cadastro, achado)
    recente = _recente(achado['cnpj'])
    ultimas = _ultimas(recente)
    saida = {campo: achado[campo] for campo in _CADASTRO}
    periodos = ('mes', 'ano', '12m')
    vazios = {f'{c}_{p}': None for p in periodos for c in ('retorno', 'cdi')}
    if ultimas.is_empty():
        logger.warning('sem informe diário recente na CVM para %s', achado['nome'])
        saida.update(
            data=achado['data_patrimonio'],
            patrimonio=achado['patrimonio'],
            cota=None,
            cotistas=None,
            **vazios,
        )
        return saida

    vivas = ultimas['subclasse'].to_list()
    if subclasse is None and len(vivas) > 1:
        logger.warning(
            'o fundo tem %d subclasses, cada uma com a sua cota; '
            'para cota e retornos, escolha com --subclasse:\n%s',
            len(vivas),
            '\n'.join(f'{s}  {nomes.get(s, "")}'.rstrip() for s in vivas),
        )
        retornos = vazios
        cota = None
    else:
        escolhida = _escolhe_subclasse(vivas, nomes, subclasse)
        ultimas = ultimas.filter(pl.col('subclasse').eq_missing(pl.lit(escolhida, pl.String)))
        if escolhida is not None:
            saida['subclasse'] = f'{escolhida} {nomes.get(escolhida, "")}'.rstrip()
        cota = ultimas['cota'][0]
        retornos = vazios
        if cota is not None and cota > 0:
            retornos = _retornos(achado['cnpj'], recente, escolhida, ultimas['data'][0])
    saida.update(
        data=ultimas['data'].max().isoformat(),
        patrimonio=round(ultimas['patrimonio'].sum(), 2),
        cota=cota,
        cotistas=ultimas['cotistas'].sum(),
        **retornos,
    )
    return saida


def _periodo(
    inicio: datetime.date | str | None, fim: datetime.date | str | None, padrao: int
) -> tuple[datetime.date, datetime.date]:
    hoje = _cvm.hoje()
    fim = min(_data(fim) or hoje, hoje)
    inicio = _data(inicio) or fim - datetime.timedelta(days=padrao)
    if inicio > fim:
        raise ValueError(f'início ({inicio}) depois do fim ({fim})')
    return inicio, fim


def cotas(
    identificador: str,
    inicio: datetime.date | str | None = None,
    fim: datetime.date | str | None = None,
    subclasse: str | None = None,
) -> pd.DataFrame:
    """Cota, patrimônio, captação, resgate e cotistas por dia. Default: últimos 30 dias.

    Com subclasses, há uma linha por subclasse e dia. A CVM publica um arquivo de ~10 MB por mês
    com todos os fundos, então períodos longos demoram na primeira vez.
    """
    inicio, fim = _periodo(inicio, fim, 30)
    cadastro = _cvm.cadastro()
    achado = _localiza(cadastro, identificador)
    meses = _cvm.meses_entre(_cvm.mes_de(inicio), _cvm.mes_de(fim))
    df = _cvm.diario(achado['cnpj'], meses).filter(pl.col('data').is_between(inicio, fim))
    if subclasse is not None:
        existentes = df['subclasse'].unique(maintain_order=True).to_list()
        nomes = _nomes_subclasses(cadastro, achado)
        df = df.filter(pl.col('subclasse') == _escolhe_subclasse(existentes, nomes, subclasse))
    logger.debug('fundo: %d dias de %s entre %s e %s', df.height, achado['cnpj'], inicio, fim)
    return df.with_columns(pl.col('data').dt.to_string('%Y-%m-%d')).to_pandas()[COLUNAS_COTAS]


def _avisa_saltos(serie: pl.DataFrame) -> None:
    saltos = serie.with_columns(razao=pl.col('cota') / pl.col('cota').shift(1)).filter(
        (pl.col('razao') > 2) | (pl.col('razao') < 0.5)
    )
    for dia in saltos.iter_rows(named=True):
        logger.warning(
            'a cota foi multiplicada por %.4g em %s; pode ser desdobramento, amortização ou erro '
            'do informe, e distorce o retorno',
            dia['razao'],
            dia['data'],
        )


def rentabilidade(
    identificador: str,
    inicio: datetime.date | str | None = None,
    fim: datetime.date | str | None = None,
    subclasse: str | None = None,
) -> pd.DataFrame:
    """Retorno mês a mês e acumulado, ao lado do CDI. Default: 12 meses.

    `data` é o dia da última cota do mês. O primeiro mês conta da última cota do mês anterior, ou da
    primeira cota do fundo se ele começou no período.
    """
    hoje = _cvm.hoje()
    fim = min(_data(fim) or hoje, hoje)
    ultimo = _cvm.mes_de(fim)
    primeiro = _cvm.mes_de(_data(inicio)) if inicio else _cvm.soma_meses(ultimo, -11)
    if primeiro > ultimo:
        raise ValueError(f'início ({inicio}) depois do fim ({fim})')

    cadastro = _cvm.cadastro()
    achado = _localiza(cadastro, identificador)
    meses = _cvm.meses_entre(_cvm.soma_meses(primeiro, -1), ultimo)
    diario = _cvm.diario(achado['cnpj'], meses).filter(pl.col('data') <= fim)
    vazio = pd.DataFrame(columns=COLUNAS_RENTABILIDADE)
    ultimas = _ultimas(diario)
    if ultimas.is_empty():
        return vazio
    escolhida = _escolhe_subclasse(
        ultimas['subclasse'].to_list(), _nomes_subclasses(cadastro, achado), subclasse
    )
    serie = _serie(diario, escolhida)
    if serie.is_empty():
        return vazio
    _avisa_saltos(serie)
    _avisa_repeticao(serie)

    fechamentos = serie.group_by(
        pl.col('data').dt.strftime('%Y-%m').alias('mes'), maintain_order=True
    ).last()
    if fechamentos['mes'][0] == meses[0]:
        base = fechamentos.row(0, named=True)
        fechamentos = fechamentos.slice(1)
    else:
        base = serie.row(0, named=True)
        logger.info('fundo: primeira cota em %s; retorno contado daí', base['data'])
    if fechamentos.is_empty():
        return vazio

    datas = [base['data'], *fechamentos['data'].to_list()]
    cota = fechamentos['cota'].to_pandas()
    cdi = pd.Series(_cdi(datas), dtype=float)
    return pd.DataFrame(
        {
            'data': [d.isoformat() for d in datas[1:]],
            'cota': cota,
            'retorno': (cota / cota.shift(1, fill_value=base['cota']) - 1).round(6),
            'cdi': cdi.round(6),
            'acumulado': (cota / base['cota'] - 1).round(6),
            'cdi_acumulado': ((1 + cdi).cumprod() - 1).round(6),
        }
    )


def _abre(
    carteiras: _cvm.Carteiras, posicoes: pl.DataFrame, caminho: tuple[str, ...]
) -> pl.DataFrame:
    """Troca as cotas de fundos do mesmo arquivo pelas posições deles, na proporção investida."""
    if len(caminho) > _MAX_NIVEIS:
        return posicoes
    partes = []
    mantidas = []
    for linha in posicoes.iter_rows(named=True):
        cnpj = linha['codigo'] or ''
        total = carteiras.patrimonio(cnpj) if '/' in cnpj else None
        dentro = pl.DataFrame()
        if linha['valor'] and total and total > 0 and cnpj not in caminho:
            dentro = carteiras.posicoes(cnpj)
        if dentro.is_empty():
            mantidas.append(True)
            continue
        mantidas.append(False)
        parte = linha['valor'] / total
        logger.info('fundo: abrindo %s (%.2f%% dele)', linha['descricao'], 100 * parte)
        dentro = dentro.with_columns(pl.col('quantidade', 'valor') * parte)
        partes.append(_abre(carteiras, dentro, (*caminho, cnpj)))
    if not partes:
        return posicoes
    chave = [c for c in posicoes.columns if c not in ('quantidade', 'valor')]
    return (
        pl.concat([posicoes.filter(mantidas), *partes])
        .group_by(chave, maintain_order=True)
        .agg(
            pl.when(pl.col(c).count() > 0).then(pl.col(c).sum()).alias(c)
            for c in ('quantidade', 'valor')
        )
        .select(posicoes.columns)
    )


def _oculto(posicoes: pl.DataFrame, patrimonio: float) -> tuple[float, datetime.date | None]:
    """Parte do patrimônio em posições ocultas e a data em que a última delas abre."""
    ocultas = posicoes.filter(pl.col('oculto_ate').is_not_null())
    if ocultas.is_empty():
        return 0.0, None
    parte = ocultas['valor'].abs().sum() / abs(patrimonio) if patrimonio else 1.0
    return parte, datetime.date.fromisoformat(ocultas['oculto_ate'].max())


def _fim_do_mes(mes: str) -> datetime.date:
    proximo = datetime.date.fromisoformat(f'{_cvm.soma_meses(mes, 1)}-01')
    return proximo - datetime.timedelta(days=1)


def _mes_aberto(mes: str, abre_em: datetime.date) -> str:
    """Mês mais recente já aberto se todos seguirem o prazo de `mes`, que abre em `abre_em`."""
    prazo = abre_em - _fim_do_mes(mes)
    candidato = _cvm.soma_meses(mes, -1)
    while _fim_do_mes(candidato) + prazo > _cvm.hoje():
        candidato = _cvm.soma_meses(candidato, -1)
    return candidato


def carteira(identificador: str, mes: str | None = None, abrir: bool = False) -> pd.DataFrame:
    """Posições no fim de `mes` ('AAAA-MM'), da maior para a menor. Default: a mais recente aberta.

    O gestor pode ocultar posições por até 180 dias; enquanto isso a CVM só publica a soma por tipo,
    que aparece com a data de abertura em `descricao`. Com `abrir`, as cotas de outros fundos dão
    lugar às posições deles, na proporção investida. Passivos são negativos; `percentual` é a parte
    do patrimônio.

    Colunas: data, tipo, ativo, codigo, descricao, emissor, vencimento, quantidade, valor, percentual.
    """
    if mes is not None and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', mes):
        raise ValueError(f'mês inválido: {mes!r} (use AAAA-MM)')
    achado = _localiza(_cvm.cadastro(), identificador)
    cnpj = achado['cnpj']
    procurado = mes or _cvm.soma_meses(_cvm.mes_de(_cvm.hoje()), -1)
    oculto_recente: tuple[str, datetime.date] | None = None
    for _ in range(1 if mes else _MAX_ARQUIVOS_CARTEIRA):
        carteiras = _cvm.carteiras(procurado)
        patrimonio = carteiras.patrimonio(cnpj) if carteiras else None
        if patrimonio is None:
            if mes:
                raise ValueError(f'sem carteira de {mes} na CVM para {achado["nome"]}')
            logger.info('fundo: sem carteira de %s em %s', cnpj, procurado)
            procurado = _cvm.soma_meses(procurado, -1)
            continue
        posicoes = carteiras.posicoes(cnpj)
        if abrir:
            posicoes = _abre(carteiras, posicoes, (cnpj,))
        parte, abre_em = _oculto(posicoes, patrimonio)
        logger.info('fundo: carteira de %s com %.1f%% oculto', procurado, 100 * parte)
        if mes or parte <= _OCULTO_ACEITO:
            break
        oculto_recente = oculto_recente or (procurado, abre_em)
        procurado = _mes_aberto(procurado, abre_em)
    else:
        if oculto_recente:
            raise ValueError(
                f'nenhuma carteira aberta de {achado["nome"]}: a de {oculto_recente[0]} abre em '
                f'{oculto_recente[1]}; `--mes {oculto_recente[0]}` mostra as somas por tipo'
            )
        raise ValueError(f'nenhuma carteira recente na CVM para {achado["nome"]}')

    if oculto_recente:
        logger.warning(
            'a carteira de %s fica oculta até %s; esta é a de %s, a mais recente já aberta',
            oculto_recente[0],
            oculto_recente[1],
            procurado,
        )
    elif abre_em:
        logger.warning('posições ocultas até %s aparecem só somadas por tipo', abre_em)
    return _tabela_carteira(posicoes, patrimonio, _fim_do_mes(procurado))


def _tabela_carteira(
    posicoes: pl.DataFrame, patrimonio: float, data: datetime.date
) -> pd.DataFrame:
    soma = posicoes['valor'].sum()
    if patrimonio and abs(soma / patrimonio - 1) > 0.05:
        logger.warning(
            'as posições somam %.1f%% do patrimônio de R$ %.2f; o informe do fundo não fecha',
            100 * soma / patrimonio,
            patrimonio,
        )
    df = posicoes.sort(pl.col('valor').abs(), descending=True, nulls_last=True).with_columns(
        data=pl.lit(data.isoformat()),
        descricao=pl.coalesce(
            pl.format('oculto até {}', pl.col('oculto_ate')), pl.col('descricao')
        ),
        quantidade=pl.col('quantidade').round(6),
        valor=pl.col('valor').round(2),
        percentual=(pl.col('valor') / patrimonio).round(6) if patrimonio else pl.lit(None),
    )
    return df.select(COLUNAS_CARTEIRA).to_pandas()
