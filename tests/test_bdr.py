import datetime
import unittest
from unittest import mock

import pandas as pd

from finbr import bdr
from finbr.bdr import _b3

APPLE = {
    'issuingCompany': 'AAPL',
    'companyName': 'APPLE INC. ',
    'codeCVM': '50024',
    'typeBDR': 'DRN',
}
DETALHE = {
    'code': 'AAPL34',
    'otherCodes': [{'code': 'AAPL34', 'isin': 'BRAAPLBDR004'}],
    'institutionPreferred': 'BANCO B3 S.A.',
    'website': '',
}


def _com_b3(detalhe):
    def get(metodo, parametros):
        if metodo == 'GetDetail':
            assert parametros['codeCVM'] == '50024'
            return detalhe
        outra = {**APPLE, 'issuingCompany': 'MSFT', 'codeCVM': '1'}
        pagina = [outra, APPLE][parametros['pageNumber'] - 1]
        return {'page': {'totalPages': 2}, 'results': [pagina]}

    return mock.patch('finbr.bdr._b3._get', side_effect=get)


class TestCadastro(unittest.TestCase):
    def setUp(self):
        cache = mock.patch('finbr._cache.obter', side_effect=lambda chave, ttl, buscar: buscar())
        cache.start()
        self.addCleanup(cache.stop)

    def test_cadastro(self):
        with _com_b3(DETALHE):
            assert [e['issuingCompany'] for e in _b3.lista()] == ['MSFT', 'AAPL']
            assert bdr.cadastro(' aapl34 ') == {
                'ticker': 'AAPL34',
                'nome': 'APPLE INC.',
                'tipo': 'DRN',
                'descricao': 'BDR não patrocinado',
                'isin': 'BRAAPLBDR004',
                'banco_depositario': 'BANCO B3 S.A.',
                'site': None,
            }

    def test_sem_cadastro_detalhado_mantem_o_nome(self):
        with _com_b3(None), self.assertLogs('finbr.bdr._b3', 'WARNING'):
            out = bdr.cadastro('AAPL34')
        assert out['nome'] == 'APPLE INC.'
        assert out['isin'] is None and out['banco_depositario'] is None

    def test_nao_encontrado_e_invalido(self):
        with _com_b3(DETALHE):
            with self.assertRaisesRegex(ValueError, 'PETR34 não encontrado'):
                bdr.cadastro('PETR34')
            with self.assertRaisesRegex(ValueError, 'esse BDR é AAPL34'):
                bdr.cadastro('AAPL39')
            for ruim in ('AAPL', 'AAPL34F', '../x', ''):
                with self.assertRaisesRegex(ValueError, 'inválido'):
                    bdr.cadastro(ruim)


def _pregao(dia, volume=0.0, negocios=0, compra=0.0, venda=0.0, fechamento=1.0):
    return {
        'DATA_DO_PREGAO': pd.Timestamp(2026, 12, dia),
        'VOLUME_TOTAL_NEGOCIADO': volume,
        'NUMERO_DE_NEGOCIOS': negocios,
        'PRECO_MELHOR_OFERTA_DE_COMPRA': compra,
        'PRECO_MELHOR_OFERTA_DE_VENDAS': venda,
        'PRECO_ULTIMO_NEGOCIO': fechamento,
    }


class TestLiquidez(unittest.TestCase):
    datas = [datetime.date(2026, 12, d) for d in (17, 18, 21, 22)]

    def _liquidez(self, linhas):
        df = pd.DataFrame(linhas, columns=list(_pregao(1)))
        with mock.patch('finbr.b3.cotahist.get_ultimos', return_value=(df, self.datas)):
            return bdr.liquidez('aapl34')

    def test_medias_contam_pregoes_sem_negocio(self):
        out = self._liquidez(
            [
                _pregao(17, volume=300.0, negocios=3, compra=99.0, venda=101.0),
                _pregao(21, volume=100.0, negocios=1, compra=98.0, venda=102.0, fechamento=99.5),
            ]
        )
        assert out == {
            'data': '2026-12-21',
            'fechamento': 99.5,
            'pregoes': 4,
            'pregoes_com_negocio': 2,
            'volume_medio': 100.0,
            'negocios_medio': 1.0,
            'spread_fechamento_mediano': 0.03,
            'spread_fechamento_maximo': 0.04,
        }

    def test_spread_ignora_pregao_sem_as_duas_ofertas(self):
        out = self._liquidez(
            [
                _pregao(17, compra=99.0, venda=101.0),
                _pregao(18, compra=99.0),
                _pregao(21, venda=5.0),
            ]
        )
        assert out['spread_fechamento_mediano'] == out['spread_fechamento_maximo'] == 0.02
        assert self._liquidez([_pregao(18, compra=99.0)])['spread_fechamento_mediano'] is None

    def test_sem_negocios_avisa(self):
        with self.assertLogs('finbr.bdr', 'WARNING'):
            out = self._liquidez([])
        assert out['pregoes_com_negocio'] == 0 and out['volume_medio'] == 0
        assert out['data'] is None and out['fechamento'] is None

    def test_info_junta_cadastro_e_liquidez(self):
        with (
            mock.patch('finbr.bdr.cadastro', return_value={'ticker': 'AAPL34'}),
            mock.patch('finbr.bdr.liquidez', return_value={'pregoes': 21}) as m,
        ):
            assert bdr.info('aapl34') == {'ticker': 'AAPL34', 'pregoes': 21}
        m.assert_called_once_with('AAPL34')
