import datetime
import json
import unittest
from unittest import mock

import pandas as pd
import requests

from finbr import fii
from finbr.fii import _b3, _contas, _cvm

CNPJ = '11.728.688/0001-47'
OUTRO = '00.000.000/0001-00'
B3 = {'cnpj': '11728688000147', 'fundName': 'PÁTRIA LOG ', 'classification': 'FII / Logística'}
ANO = datetime.date.today().year


def _com_tabelas(tabelas: dict):
    """Simula `_cvm.tabela` com {(informe, nome, ano): [linhas]}."""

    def tabela(informe, nome, ano):
        return pd.DataFrame(tabelas.get((informe, nome, ano), []), dtype=object)

    return mock.patch('finbr.fii._cvm.tabela', side_effect=tabela)


def _com_b3(detalhe=B3):
    return mock.patch('finbr.fii._b3.detalhe', return_value=detalhe)


def _linha(data, cnpj=CNPJ, versao='1', **campos):
    return {'CNPJ': cnpj, 'Data_Referencia': data, 'Versao': versao, **campos}


def _complemento(data, pl, **kw):
    return _linha(data, **{c: '1' for c in fii._INDICADORES}, **kw) | {'Patrimonio_Liquido': pl}


class TestFundo(unittest.TestCase):
    def test_b3(self):
        with _com_b3() as m:
            out = fii.fundo(' hglg11 ')
        m.assert_called_once_with('HGLG')
        assert out == {'cnpj': CNPJ, 'nome': 'PÁTRIA LOG', 'classificacao': 'FII / Logística'}

    def test_isin_prefere_negociado_em_bolsa(self):
        def geral(cnpj, isin, bolsa, nome):
            return _linha(
                f'{ANO}-01-01', cnpj, Codigo_ISIN=isin, Mercado_Negociacao_Bolsa=bolsa, Nome=nome
            )

        linhas = [
            geral(CNPJ, 'BRHGLGCTF004', 'S', 'CERTO'),
            geral(OUTRO, 'BRHGLGCTF004', 'N', 'ERRADO'),
            geral(OUTRO, None, 'S', 'SEM ISIN'),
        ]
        tabelas = {('mensal', 'geral', ANO): linhas}
        with _com_tabelas(tabelas), _com_b3(None), self.assertLogs('finbr.fii', 'WARNING'):
            assert fii.fundo('HGLG11')['nome'] == 'CERTO'
        falha = mock.patch(
            'finbr.fii._b3.detalhe', side_effect=requests.ConnectionError('fora do ar')
        )
        with _com_tabelas(tabelas), falha, self.assertLogs('finbr.fii', 'WARNING') as logs:
            assert fii.fundo('HGLG11')['cnpj'] == CNPJ
        assert 'fora do ar' in logs.output[0]

    def test_nao_encontrado_e_invalido(self):
        with _com_tabelas({}), _com_b3(None):
            with self.assertRaisesRegex(ValueError, 'PETR4 não encontrado'):
                fii.fundo('PETR4')
            with self.assertRaisesRegex(ValueError, 'inválido'):
                fii.fundo('../x')


class TestB3(unittest.TestCase):
    def test_lista_paginada_e_detalhe(self):
        def get(metodo, parametros):
            if metodo == 'GetDetailFund':
                return {'cnpj': '1', 'pedido': parametros['idFNET']}
            pagina = parametros['pageNumber']
            fundo = {'id': pagina, 'acronym': f'AAA{pagina}'}
            return {'page': {'totalPages': 2}, 'results': [fundo]}

        cache = mock.patch('finbr._cache.obter', side_effect=lambda chave, ttl, buscar: buscar())
        with cache, mock.patch('finbr.fii._b3._get', side_effect=get):
            assert [f['id'] for f in _b3.lista()] == [1, 2]
            assert _b3.detalhe('AAA2')['pedido'] == 2
            assert _b3.detalhe('ZZZZ') is None


class TestCvm(unittest.TestCase):
    def test_nome_da_coluna_de_cnpj_mudou(self):
        for coluna in ('CNPJ_Fundo', 'CNPJ_Fundo_Classe'):
            z = mock.Mock(namelist=lambda: [f'inf_mensal_fii_geral_{ANO}.csv'])
            with (
                mock.patch('finbr.fii._cvm._zip', return_value=z),
                mock.patch('finbr.fii._cvm._ler_csv', return_value=pd.DataFrame({coluna: ['1']})),
            ):
                assert _cvm.tabela('mensal', 'geral', ANO).columns.tolist() == ['CNPJ']

    def test_ultima_versao_de_cada_data(self):
        linhas = [
            _linha('2026-02-01', x='c'),
            _linha('2026-01-01', x='velha'),
            _linha('2026-01-01', versao='2', x='nova'),
            _linha('2026-01-01', cnpj=OUTRO, versao='9', x='outro'),
        ]
        with _com_tabelas({('mensal', 'geral', 2026): linhas}):
            df = _cvm.do_fundo('mensal', 'geral', range(2025, 2027), CNPJ)
        assert df['x'].tolist() == ['nova', 'c']


class TestInfoEIndicadores(unittest.TestCase):
    def test_indicadores(self):
        linhas = [_complemento('2026-02-01', '10.5'), _complemento('2026-11-01', '')]
        with _com_b3(), _com_tabelas({('mensal', 'complemento', 2026): linhas}):
            df = fii.indicadores('hglg11', 2026, 2026)
            vazio = fii.indicadores('hglg11', 2020, 2020)
            with self.assertRaisesRegex(ValueError, 'depois do final'):
                fii.indicadores('hglg11', 2026, 2020)
        assert df.columns.tolist() == fii.COLUNAS_INDICADORES
        assert df['data'].tolist() == ['2026-02-28', '2026-11-30']
        assert df['patrimonio_liquido'].iloc[0] == 10.5
        assert pd.isna(df['patrimonio_liquido'].iloc[1])
        assert vazio.empty and vazio.columns.tolist() == fii.COLUNAS_INDICADORES

    def test_info(self):
        cadastro = {c: 'x' for c in fii._CADASTRO} | {
            'Mandato': None,
            'CNPJ_Administrador': '27652684000162',
        }
        tabelas = {
            ('mensal', 'geral', ANO): [_linha(f'{ANO}-01-01', **cadastro)],
            ('mensal', 'complemento', ANO): [_complemento(f'{ANO}-01-01', '10.5')],
        }
        with _com_b3(), _com_tabelas(tabelas):
            out = fii.info('hglg11')
        assert out['ticker'] == 'HGLG11'
        assert out['mandato'] == ''
        assert out['cnpj_administrador'] == '27.652.684/0001-62'
        assert (out['data'], out['patrimonio_liquido']) == (f'{ANO}-01-31', 10.5)
        assert out['cotistas'] == 1 and isinstance(out['cotistas'], int)
        json.dumps(out)

    def test_info_sem_informe(self):
        with _com_b3(), _com_tabelas({}), self.assertLogs('finbr.fii', 'WARNING'):
            assert fii.info('HGLG11')['cnpj'] == CNPJ


class TestBalanco(unittest.TestCase):
    def _tabelas(self):
        def mes(data, **contas):
            return _linha(data, **{'CRI': '', 'CRI_CRA': '', 'FII': '0', **contas})

        datas = ('2026-01-01', '2026-02-01')
        return {
            ('mensal', 'geral', 2026): [_linha(d) for d in datas],
            ('mensal', 'complemento', 2026): [
                _linha(d, Valor_Ativo='100', Patrimonio_Liquido='90') for d in datas
            ],
            ('mensal', 'ativo_passivo', 2026): [
                mes('2026-01-01', CRI='7'),
                mes('2026-02-01', CRI='0', CRI_CRA='8', Outras_Cotas_FI='3', FDIC='2'),
            ],
        }

    def _balanco(self, *args, **kw):
        ano = mock.patch('finbr.fii._anos', return_value=range(2026, 2027))
        with _com_b3(), _com_tabelas(self._tabelas()), ano:
            return fii.balanco('hglg11', *args, **kw)

    def test_so_a_ultima_data_na_ordem_do_formulario(self):
        df = self._balanco()
        assert df.columns.tolist() == fii.COLUNAS_BALANCO
        assert df['data'].unique().tolist() == ['2026-02-28']
        assert df['conta'].tolist() == ['1', '2', '10.9', '10.10', '10.16']
        assert df['valor'].tolist() == [100, 90, 2, 3, 8]

    def test_historico_le_cri_na_coluna_antiga(self):
        df = self._balanco(2026, 2026)
        cri = df[df['conta'] == '10.16']
        assert cri[['data', 'valor']].values.tolist() == [['2026-01-31', 7], ['2026-02-28', 8]]

    def test_completo_inclui_zeradas(self):
        df = self._balanco(completo=True)
        assert len(df) == len(_contas.BALANCO)
        assert df.loc[df['conta'] == '10.8', 'valor'].tolist() == [0]

    def test_sem_informe(self):
        with _com_b3(), _com_tabelas({}), self.assertRaisesRegex(ValueError, 'sem informe mensal'):
            fii.balanco('HGLG11', 2020, 2020)


class TestResultados(unittest.TestCase):
    def test_contabil_e_financeiro(self):
        linha = _linha(
            '2026-09-30',
            Receita_Aluguel_Investimento_Contabil='158.5',
            Receita_Aluguel_Investimento_Financeiro='161.9',
            Resultado_Liquido_Renda_Contabil='1',
            Resultado_Liquido_Renda_Investimento_Financeiro='2',
            Taxa_Administracao_Contabil='0',
            Taxa_Administracao_Financeiro='',
            Rendimentos_Declarados='160',
        )
        tabelas = {('trimestral', 'resultado_contabil_financeiro', 2026): [linha]}
        with _com_b3(), _com_tabelas(tabelas):
            df = fii.resultados('hglg11', 2026, 2026)
            completo = fii.resultados('hglg11', 2026, 2026, completo=True)
            vazio = fii.resultados('hglg11', 2020, 2020)
        assert df.columns.tolist() == fii.COLUNAS_RESULTADOS
        assert df['data'].unique().tolist() == ['2026-09-30']
        assert df['descricao'].tolist() == [
            'Receitas de aluguéis',
            'Resultado líquido de imóveis para renda',
            'Rendimentos declarados',
        ]
        assert df['contabil'].tolist()[:2] == [158.5, 1] and pd.isna(df['contabil'].iloc[2])
        assert df['financeiro'].tolist() == [161.9, 2, 160]
        assert len(completo) == len(_contas.RESULTADOS)
        assert vazio.empty and vazio.columns.tolist() == fii.COLUNAS_RESULTADOS
