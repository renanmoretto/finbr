import datetime
import io
import unittest
import zipfile
from unittest import mock

from finbr import cvm

CNPJ = '33.000.167/0001-01'
CAB = 'CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA'


def _linha(
    ref, ini, fim, conta, valor, versao=1, ordem='ÚLTIMO', fixa='S', cnpj=CNPJ, escala='MIL'
):
    return f'{cnpj};{ref};{versao};PETROBRAS;9512;g;REAL;{escala};{ordem};{ini};{fim};{conta};Conta {conta};{valor};{fixa}'


def _zip(arquivos: dict[str, list[str]]) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for nome, linhas in arquivos.items():
            z.writestr(nome, '\n'.join([CAB, *linhas]).encode('latin-1'))
    return zipfile.ZipFile(io.BytesIO(buf.getvalue()))


def _fca(ano):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        csv = 'CNPJ_Companhia;Nome_Empresarial;Codigo_Negociacao\n'
        csv += f'{CNPJ};PETROLEO BRASILEIRO S.A. PETROBRAS;PETR3\n'
        csv += f'{CNPJ};PETROLEO BRASILEIRO S.A. PETROBRAS;PETR4\n'
        z.writestr(f'fca_cia_aberta_valor_mobiliario_{ano}.csv', csv.encode('latin-1'))
    return zipfile.ZipFile(io.BytesIO(buf.getvalue()))


def _fake(zips):
    def zip_(doc, ano):
        if doc == 'FCA':
            return _fca(ano)
        arquivos = zips.get((doc, ano))
        return _zip(arquivos) if arquivos is not None else None

    return zip_


class TestEmpresa(unittest.TestCase):
    def test_exato_e_prefixo(self):
        with (
            mock.patch('finbr.cvm._zip', side_effect=_fake({})),
            mock.patch('finbr.cvm._b3._get') as get,
        ):
            assert cvm.empresa('petr4')['cnpj'] == CNPJ
            assert cvm.empresa('PETR11')['cnpj'] == CNPJ
            get.assert_not_called()

    def _pela_b3(self, ticker, *resultados):
        resposta = {'page': {'totalPages': 1}, 'results': list(resultados)}
        with (
            mock.patch.dict('os.environ', {'FINBR_NO_CACHE': '1'}),
            mock.patch('finbr.cvm._zip', side_effect=_fake({})),
            mock.patch('finbr.cvm._b3._get', return_value=resposta) as get,
        ):
            return cvm.empresa(ticker), get

    def test_sem_ticker_no_fca_usa_a_b3(self):
        outra = {'issuingCompany': 'CCMS', 'companyName': 'CCM', 'cnpj': '12288046000137'}
        certa = {'issuingCompany': 'CMIN', 'companyName': 'CSN MINERAÇÃO', 'cnpj': '8902291000115'}
        empresa, get = self._pela_b3('CMIN3', outra, certa)
        assert empresa == {'cnpj': '08.902.291/0001-15', 'nome': 'CSN MINERAÇÃO'}
        assert get.call_args.args[1]['company'] == 'CMIN'

    def test_cnpj_de_filial_na_b3_vira_o_da_cvm(self):
        filial = {'issuingCompany': 'XPTO', 'companyName': 'PETRO', 'cnpj': '33000167000363'}
        empresa, _ = self._pela_b3('XPTO3', filial)
        assert empresa['cnpj'] == CNPJ

    def test_ticker_que_nao_existe(self):
        outra = {'issuingCompany': 'CCMS', 'companyName': 'CCM', 'cnpj': '12288046000137'}
        for resultados in ([], [outra]):
            with self.assertRaisesRegex(ValueError, 'nem na B3'):
                self._pela_b3('XPTO3', *resultados)
        with mock.patch('finbr.cvm._b3._get') as get:
            assert cvm._b3.emissor('../X') is None
            get.assert_not_called()


class TestDemonstracao(unittest.TestCase):
    def test_anual_versao_escala_lpa_e_contas_fixas(self):
        dre = [
            _linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01', '100', versao=1),
            _linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01', '150', versao=2),
            _linha(
                '2024-12-31', '2023-01-01', '2023-12-31', '3.01', '90', versao=2, ordem='PENÚLTIMO'
            ),
            _linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01.99', '5', versao=2, fixa='N'),
            _linha(
                '2024-12-31', '2024-01-01', '2024-12-31', '3.99.01.01', '1.5', versao=2, fixa='N'
            ),
            _linha(
                '2024-12-31', '2024-01-01', '2024-12-31', '3.01', '7', cnpj='00.000.000/0001-00'
            ),
        ]
        zips = {('DFP', 2024): {'dfp_cia_aberta_DRE_con_2024.csv': dre}}
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao('PETR4', 'resultados', ano_inicio=2024, ano_fim=2024)
            completo = cvm.demonstracao(
                'PETR4', 'resultados', ano_inicio=2024, ano_fim=2024, completo=True
            )
        assert df.columns.tolist() == cvm.COLUNAS
        assert df[['data', 'conta', 'valor']].values.tolist() == [['2024-12-31', '3.01', 150000.0]]
        valores = dict(zip(completo['conta'], completo['valor']))
        assert valores == {'3.01': 150000.0, '3.01.99': 5000.0, '3.99.01.01': 1.5}

    def test_fallback_individual(self):
        dre = [_linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01', '10')]
        zips = {('DFP', 2024): {'dfp_cia_aberta_DRE_ind_2024.csv': dre}}
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao('PETR4', 'resultados', ano_inicio=2024, ano_fim=2024)
        assert df['valor'].tolist() == [10000.0]

    def test_trimestral_desacumula(self):
        itr = [
            _linha('2024-03-31', '2024-01-01', '2024-03-31', '3.01', '10'),
            _linha('2024-06-30', '2024-04-01', '2024-06-30', '3.01', '20'),
            _linha('2024-06-30', '2024-01-01', '2024-06-30', '3.01', '30'),
            _linha('2024-09-30', '2024-07-01', '2024-09-30', '3.01', '30'),
            _linha('2024-09-30', '2024-01-01', '2024-09-30', '3.01', '60'),
        ]
        dfp = [_linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01', '100')]
        zips = {
            ('ITR', 2024): {'itr_cia_aberta_DRE_con_2024.csv': itr},
            ('DFP', 2024): {'dfp_cia_aberta_DRE_con_2024.csv': dfp},
        }
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao(
                'PETR4', 'resultados', 'trimestral', ano_inicio=2024, ano_fim=2024
            )
        assert df['data'].tolist() == ['2024-03-31', '2024-06-30', '2024-09-30', '2024-12-31']
        assert df['valor'].tolist() == [10000.0, 20000.0, 30000.0, 40000.0]

    def test_trimestral_sem_trimestre_anterior_descarta(self):
        dfp = [_linha('2024-12-31', '2024-01-01', '2024-12-31', '3.01', '100')]
        zips = {('DFP', 2024): {'dfp_cia_aberta_DRE_con_2024.csv': dfp}}
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao(
                'PETR4', 'resultados', 'trimestral', ano_inicio=2024, ano_fim=2024
            )
        assert df.empty

    def test_balanco_junta_ativo_e_passivo(self):
        bpa = [_linha('2024-12-31', '', '2024-12-31', '1', '500')]
        bpp = [_linha('2024-12-31', '', '2024-12-31', '2', '500')]
        zips = {
            ('DFP', 2024): {
                'dfp_cia_aberta_BPA_con_2024.csv': bpa,
                'dfp_cia_aberta_BPP_con_2024.csv': bpp,
            }
        }
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao('PETR4', 'balanco', ano_inicio=2024, ano_fim=2024)
        assert df['conta'].tolist() == ['1', '2']

    def test_fluxo_prefere_metodo_indireto(self):
        mi = [_linha('2024-12-31', '2024-01-01', '2024-12-31', '6.01', '8')]
        md = [_linha('2024-12-31', '2024-01-01', '2024-12-31', '6.01', '9')]
        zips = {
            ('DFP', 2024): {
                'dfp_cia_aberta_DFC_MD_con_2024.csv': md,
                'dfp_cia_aberta_DFC_MI_con_2024.csv': mi,
            }
        }
        with mock.patch('finbr.cvm._zip', side_effect=_fake(zips)):
            df = cvm.demonstracao('PETR4', 'fluxo', ano_inicio=2024, ano_fim=2024)
        assert df['valor'].tolist() == [8000.0]

    def test_tipo_invalido(self):
        with self.assertRaises(ValueError):
            cvm.demonstracao('PETR4', 'dre')  # type: ignore[arg-type]


CAB_CAPITAL = 'CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;QT_ACAO_ORDIN_CAP_INTEGR;QT_ACAO_PREF_CAP_INTEGR;QT_ACAO_TOTAL_CAP_INTEGR;QT_ACAO_ORDIN_TESOURO;QT_ACAO_PREF_TESOURO;QT_ACAO_TOTAL_TESOURO'
CAB_FRE = 'CNPJ_Companhia;Tipo_Capital;Quantidade_Total_Acoes'


def _zip_csv(nome: str, linhas: list[str]) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr(nome, '\n'.join(linhas).encode('latin-1'))
    return zipfile.ZipFile(io.BytesIO(buf.getvalue()))


def _capital(ref, on, pn, tesouro, versao=1, cnpj=CNPJ):
    return f'{cnpj};{ref};{versao};PETROBRAS;{on};{pn};{on + pn};{tesouro};0;{tesouro}'


def _fake_capital(docs, fre=None):
    def zip_(doc, ano):
        if doc == 'FCA':
            return _fca(ano)
        if doc == 'FRE':
            linhas = (fre or {}).get(ano)
            nome = f'fre_cia_aberta_capital_social_{ano}.csv'
            return _zip_csv(nome, [CAB_FRE, *linhas]) if linhas else None
        linhas = docs.get((doc, ano))
        nome = f'{doc.lower()}_cia_aberta_composicao_capital_{ano}.csv'
        return _zip_csv(nome, [CAB_CAPITAL, *linhas]) if linhas else None

    return zip_


class TestCapital(unittest.TestCase):
    def test_versao_ordem_e_filtro_de_empresa(self):
        docs = {
            ('DFP', 2024): [_capital('2024-12-31', 700, 300, 20)],
            ('ITR', 2024): [
                _capital('2024-09-30', 700, 300, 10, versao=2),
                _capital('2024-09-30', 1, 1, 1, versao=1),
                _capital('2024-09-30', 5, 5, 5, versao=9, cnpj='00.000.000/0001-00'),
            ],
        }
        fre = {2024: [f'{CNPJ};Capital Integralizado;1000']}
        with mock.patch('finbr.cvm._zip', side_effect=_fake_capital(docs, fre)):
            df = cvm.capital('petr4', 2024, 2024)
        assert df.columns.tolist() == cvm.COLUNAS_CAPITAL
        assert df.values.tolist() == [
            ['PETR4', '2024-09-30', 700, 300, 1000, 10, 0, 10],
            ['PETR4', '2024-12-31', 700, 300, 1000, 20, 0, 20],
        ]

    def test_escala_inferida_por_linha_com_desdobramento(self):
        docs = {
            ('ITR', 2024): [
                _capital('2024-03-31', 200_000, 0, 5_000),
                _capital('2024-06-30', 200_000_000, 0, 5_000_000),
                _capital('2024-09-30', 2_000, 0, 50),
            ]
        }
        fre = {
            2024: [
                f'{CNPJ};Capital Integralizado;200000123',
                f'{CNPJ};Capital Integralizado;2000001',
                f'{CNPJ};Capital Autorizado;200000',
            ]
        }
        with mock.patch('finbr.cvm._zip', side_effect=_fake_capital(docs, fre)):
            df = cvm.capital('PETR4', 2024, 2024)
        assert df['total'].tolist() == [200_000_000, 200_000_000, 2_000_000]
        assert df['tesouro_total'].tolist() == [5_000_000, 5_000_000, 50_000]

    def test_sem_fre_mantem_informado_e_avisa(self):
        docs = {('ITR', 2024): [_capital('2024-03-31', 200, 0, 5)]}
        with mock.patch('finbr.cvm._zip', side_effect=_fake_capital(docs)):
            with self.assertLogs('finbr.cvm', 'WARNING') as logs:
                df = cvm.capital('PETR4', 2024, 2024)
        assert df['total'].tolist() == [200]
        assert 'sem FRE' in logs.output[0]

    def test_sem_dados(self):
        with mock.patch('finbr.cvm._zip', side_effect=_fake_capital({})):
            df = cvm.capital('PETR4', 2024, 2024)
        assert df.empty
        assert df.columns.tolist() == cvm.COLUNAS_CAPITAL


CAB_IPE = 'CNPJ_Companhia;Data_Referencia;Categoria;Tipo;Especie;Assunto;Data_Entrega;Versao;Link_Download'


def _doc(entrega, categoria, tipo='', especie='', assunto='', versao='1', cnpj=CNPJ):
    link = f'https://cvm/{entrega}/{versao}'
    return f'{cnpj};{entrega};{categoria};{tipo};{especie};{assunto};{entrega};{versao};{link}'


class TestDocumentos(unittest.TestCase):
    ARQUIVOS = {
        2023: [_doc('2023-12-20', 'Fato Relevante', assunto='Antigo')],
        2024: [
            _doc('2024-02-01', 'Dados Econômico-Financeiros', 'Press-release', assunto='4T23'),
            _doc('2024-03-01', 'Assembleia', 'AGO', 'Ata', 'Contas||Dividendos'),
            _doc('2024-03-05', 'Assembleia', 'AGO', 'Ata', 'Contas', versao='2'),
            _doc('2024-03-05', 'Assembleia', 'AGO', 'Ata', 'Contas', versao='2'),
            _doc('2024-04-01', 'Política de Divulgação de Ato ou Fato Relevante'),
            _doc('2024-05-01', 'Fato Relevante', assunto='Novo'),
            _doc('2024-05-02', 'Fato Relevante', cnpj='00.000.000/0001-00'),
        ],
    }

    def _documentos(self, *args, **kwargs):
        def zip_(doc, ano):
            if doc == 'FCA':
                return _fca(ano)
            linhas = self.ARQUIVOS.get(ano)
            return _zip_csv(f'ipe_cia_aberta_{ano}.csv', [CAB_IPE, *linhas]) if linhas else None

        with mock.patch('finbr.cvm._zip', side_effect=zip_):
            return cvm.documentos('petr4', *args, **kwargs)

    def test_periodo_ordem_duplicados_e_campos(self):
        df = self._documentos(datetime.date(2023, 12, 1), datetime.date(2024, 3, 31))
        assert df.columns.tolist() == cvm.COLUNAS_DOCUMENTOS
        assert df['data'].tolist() == ['2024-03-05', '2024-03-01', '2024-02-01', '2023-12-20']
        assert df['versao'].tolist() == ['2', '1', '1', '1']
        assert df['assunto'].tolist()[1] == 'Contas; Dividendos'
        assert df['especie'].tolist()[-1] == ''
        assert set(df['ticker']) == {'PETR4'}

    def test_tipo_exato_antes_de_trecho(self):
        periodo = (datetime.date(2023, 1, 1), datetime.date(2024, 12, 31))
        df = self._documentos(*periodo, tipo='fato-relevante')
        assert df['assunto'].tolist() == ['Novo', 'Antigo']
        assert self._documentos(*periodo, tipo='RELEASE')['assunto'].tolist() == ['4T23']
        assert len(self._documentos(*periodo, tipo='ata')) == 2
        assert len(self._documentos(*periodo, tipo='politica de divulgacao')) == 1

    def test_tipo_desconhecido_lista_categorias(self):
        for tipo in ('xyz', ''):
            with self.assertRaisesRegex(ValueError, 'Categorias: .*Fato Relevante'):
                self._documentos(datetime.date(2024, 1, 1), datetime.date(2024, 12, 31), tipo=tipo)

    def test_vazio_avisa_ate_onde_vai_o_arquivo(self):
        with self.assertLogs('finbr.cvm', 'WARNING') as logs:
            df = self._documentos(datetime.date(2024, 6, 1), datetime.date(2024, 6, 30))
        assert df.empty
        assert df.columns.tolist() == cvm.COLUNAS_DOCUMENTOS
        assert '2024-05-02' in logs.output[0]

    def test_periodo_invertido(self):
        with self.assertRaises(ValueError):
            self._documentos(datetime.date(2024, 6, 1), datetime.date(2024, 1, 1))
