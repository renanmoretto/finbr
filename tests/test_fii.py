import datetime
import io
import json
import unittest
from unittest import mock

import pandas as pd
import requests
from pypdf import PdfWriter

from finbr import fii
from finbr.fii import _b3, _contas, _cvm, _texto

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


class TestTrimestral(unittest.TestCase):
    def _tabelas(self, **tabelas):
        datas = ('2026-06-30', '2026-09-30')
        geral = {('trimestral', 'geral', 2026): [_linha(d) for d in datas]}
        return geral | {('trimestral', nome, 2026): linhas for nome, linhas in tabelas.items()}

    def _chama(self, funcao, *args, **tabelas):
        ano = mock.patch('finbr.fii._anos', return_value=range(2026, 2027))
        with _com_b3(), _com_tabelas(self._tabelas(**tabelas)), ano:
            return getattr(fii, funcao)('hglg11', *args)

    def _ativo(self, data, valor, **campos):
        colunas = {c: None for c in fii._ATIVOS} | {'Quantidade': '1', 'Valor': valor}
        return _linha(data, **colunas | campos)

    def _imovel(self, **campos):
        vazio = {c: None for c in [*fii._IMOVEIS, *fii._IMOVEIS_NUMEROS]}
        return _linha('2026-09-30', **vazio | campos)

    def test_ativos(self):
        linhas = [
            self._ativo('2026-06-30', '9', Emissor='velho'),
            self._ativo('2026-09-30', '1', Emissor='menor', CNPJ_Emissor='na'),
            self._ativo(
                '2026-09-30',
                '2.5',
                Emissor=' maior ',
                CNPJ_Emissor='2773542000122',
                Data_Vencimento='1899-12-31',
            ),
        ]
        df = self._chama('ativos', ativo=linhas)
        assert df.columns.tolist() == fii.COLUNAS_ATIVOS
        assert df['emissor'].tolist() == ['maior', 'menor']
        assert df['cnpj_emissor'].tolist() == ['02.773.542/0001-22', '']
        assert df['vencimento'].tolist() == ['', '']
        assert len(self._chama('ativos', 2026, 2026, ativo=linhas)) == 3

    def test_carteira_antiga_nao_passa_por_atual(self):
        df = self._chama('ativos', ativo=[self._ativo('2026-06-30', '9')])
        assert df.empty and df.columns.tolist() == fii.COLUNAS_ATIVOS

    def test_imoveis_e_terrenos(self):
        terreno = _linha(
            '2026-09-30',
            Endereco='Rua B',
            Outras_Caracteristicas_Relevantes='-',
            Area='50',
            Percentual_Terreno_Total_Investido='0.1',
        )
        renda = 'Imóveis para renda acabados'
        df = self._chama(
            'imoveis',
            imovel=[
                self._imovel(Classe=renda, Nome_Imovel='A', Percentual_Receitas_FII='0.1'),
                self._imovel(Classe=renda, Nome_Imovel='B', Percentual_Receitas_FII='0.6'),
            ],
            terreno=[terreno],
        )
        assert df.columns.tolist() == fii.COLUNAS_IMOVEIS
        assert df['imovel'].tolist() == ['B', 'A', '']
        assert df['classe'].iloc[2] == 'Terrenos'
        assert df['total_investido'].iloc[2] == 0.1
        assert df['caracteristicas'].iloc[2] == ''
        assert self._chama('imoveis').columns.tolist() == fii.COLUNAS_IMOVEIS

    def test_inquilinos_sem_linhas_do_modelo(self):
        def setor(nome, receita):
            return _linha(
                '2026-09-30',
                Nome_Imovel='A',
                Setor_Atuacao=nome,
                Percentual_Receita_Imovel=receita,
                Percentual_Receitas_FII=receita,
            )

        linhas = [setor('Setor1', '0'), setor('SetorN', ''), setor('Setor2', '0.2')]
        df = self._chama(
            'inquilinos', imovel_renda_acabado_inquilino=[*linhas, setor('Varejo', '0.8')]
        )
        assert df['setor'].tolist() == ['Varejo', 'Setor2']
        assert self._chama('inquilinos').columns.tolist() == fii.COLUNAS_INQUILINOS


class TestProventos(unittest.TestCase):
    def test_proventos(self):
        linha = {'data_com': '2026-11-30', 'data_pagamento': None, 'tipo': 'R', 'valor': 1.17}
        for linhas in ([linha], []):
            with _com_b3(), mock.patch('finbr.fundamentus.proventos_fii', return_value=linhas):
                df = fii.proventos('hglg11')
            assert df.columns.tolist() == fii.COLUNAS_PROVENTOS
            assert df['ticker'].tolist() == ['HGLG11'] * len(linhas)


class TestTexto(unittest.TestCase):
    def _pdf(self, senha=None):
        escritor = PdfWriter()
        escritor.add_blank_page(100, 100)
        escritor.add_blank_page(100, 100)
        if senha is not None:
            escritor.encrypt(senha, 'dono', algorithm='AES-256')
        saida = io.BytesIO()
        escritor.write(saida)
        return saida.getvalue()

    def test_html(self):
        html = """<html><head><title>x</title><style>y</style></head><body><h2>Informe</h2>
            <table><tr><td>1</td><td>Ativo
              total</td><td>10,00</td></tr>
            <tr><td>Galpão<br>Rua A</td><td><table><tr><td>Logística</td></tr>
            <tr><td>Varejo</td></tr></table></td><td> </td></tr></table>
            <script>z</script></body></html>"""
        assert _texto.paginas(html.encode()) == [
            'Informe\n1 | Ativo total | 10,00\nGalpão; Rua A | Logística; Varejo'
        ]

    def test_pdf(self):
        assert _texto.paginas(self._pdf()) == ['', '']
        assert _texto.paginas(self._pdf(senha='')) == ['', '']
        for conteudo in (self._pdf(senha='abc'), b'%PDF-1.7 quebrado'):
            with self.assertRaisesRegex(ValueError, 'não foi possível ler o PDF'):
                _texto.paginas(conteudo)

    def test_formato_desconhecido(self):
        with self.assertRaisesRegex(ValueError, 'não suportado'):
            _texto.paginas(b'PK\x03\x04')
