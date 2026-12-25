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


def _pontua(cnpj: str) -> str:
    return f'{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}'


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
