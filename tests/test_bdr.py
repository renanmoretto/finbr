import unittest
from unittest import mock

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
