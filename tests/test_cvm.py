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
        with mock.patch('finbr.cvm._zip', side_effect=_fake({})):
            assert cvm.empresa('petr4')['cnpj'] == CNPJ
            assert cvm.empresa('PETR11')['cnpj'] == CNPJ
            with self.assertRaises(ValueError):
                cvm.empresa('XPTO3')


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
