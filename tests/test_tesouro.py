import datetime
import unittest
from unittest import mock

import requests

from finbr import tesouro
from finbr.tesouro import _comum, _direto

CABECALHO = (
    'Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;'
    'PU Compra Manha;PU Venda Manha;PU Base Manha'
)
PRECOS = '\n'.join(
    [
        CABECALHO,
        'Tesouro Selic;01/03/2029;23/12/2026;0,00;0,07;20569,72;20544,17;20544,17',
        'Tesouro IPCA+;15/05/2035;23/12/2026;7,37;7,49;2658,60;2629,19;2629,19',
        'Tesouro IPCA+;15/05/2035;22/12/2026;7,35;7,47;2660,10;2630,20;2630,20',
        'Tesouro IPCA+ com Juros Semestrais;15/05/2035;23/12/2026;7,33;7,45;4468,24;4427,57;4427,57',
        'Tesouro Educa+;15/12/2030;23/12/2026;6,79;6,91;3382,35;3369,10;3369,10',
        'Tesouro Renda+ Aposentadoria Extra;15/12/2049;23/12/2026;7,24;7,36;2107,00;2078,20;2078,20',
        'Tesouro Prefixado;01/01/2008;27/12/2007;11,00;11,06;0,00;0,00;999,10',
        'Tesouro Prefixado;01/01/2008;26/12/2007;0,00;0,06;0,00;0,00;0,00',
        'Tesouro Prefixado;01/07/2008;27/12/2007;11,50;11,56;950,00;949,50;949,00',
    ]
).encode()


class SemCache(unittest.TestCase):
    def setUp(self):
        cache = mock.patch('finbr._cache.obter', side_effect=lambda chave, ttl, buscar: buscar())
        cache.start()
        self.addCleanup(cache.stop)


class TestDownload(unittest.TestCase):
    def setUp(self):
        dormir = mock.patch('finbr.tesouro._comum.time.sleep')
        self.dormir = dormir.start()
        self.addCleanup(dormir.stop)

    def test_conexao_derrubada_tenta_de_novo(self):
        ok = mock.Mock(content=b'dados')
        respostas = [requests.ConnectionError('reset'), ok]
        with mock.patch('requests.get', side_effect=respostas), self.assertLogs(level='WARNING'):
            assert _comum.baixar('https://exemplo') == b'dados'
        assert self.dormir.call_count == 1

    def test_desiste_depois_das_tentativas(self):
        erro = requests.ConnectionError('reset')
        with mock.patch('requests.get', side_effect=erro) as get, self.assertLogs(level='WARNING'):
            with self.assertRaises(requests.ConnectionError):
                _comum.baixar('https://exemplo')
        assert get.call_count == 3


class TestTesouroDireto(SemCache):
    def setUp(self):
        super().setUp()
        baixar = mock.patch('finbr.tesouro._direto.baixar', return_value=PRECOS)
        self.baixar = baixar.start()
        self.addCleanup(baixar.stop)

    def test_titulos_traz_so_o_ultimo_dia(self):
        df = tesouro.titulos()
        assert set(df['data']) == {'2026-12-23'}
        assert len(df) == 5
        ipca = df[df['titulo'] == 'Tesouro IPCA+'].iloc[0]
        assert ipca['nome'] == 'Tesouro IPCA+ 2035'
        assert ipca['vencimento'] == '2035-05-15'
        assert ipca['taxa_compra'] == 0.0737 and ipca['taxa_venda'] == 0.0749
        assert ipca['pu_compra'] == 2658.60

    def test_taxa_zero_com_preco_e_mantida(self):
        assert tesouro.titulos('selic')['taxa_compra'].tolist() == [0.0]

    def test_nome_de_renda_e_educa_usa_o_inicio_dos_pagamentos(self):
        assert tesouro.titulos('renda+')['nome'].tolist() == [
            'Tesouro Renda+ Aposentadoria Extra 2030'
        ]
        assert tesouro.titulos('educa')['nome'].tolist() == ['Tesouro Educa+ 2026']

    def test_filtros(self):
        assert len(tesouro.titulos('ipca')) == 2
        assert tesouro.titulos('NTN-B')['titulo'].tolist() == ['Tesouro IPCA+ com Juros Semestrais']
        assert tesouro.titulos('ntn-b principal')['titulo'].tolist() == ['Tesouro IPCA+']
        assert len(tesouro.titulos(vencimento=2035)) == 2
        assert len(tesouro.titulos(vencimento='2035-05')) == 2
        assert len(tesouro.titulos(vencimento=datetime.date(2030, 12, 15))) == 1

    def test_filtro_sem_resultado_lista_as_opcoes(self):
        with self.assertRaisesRegex(ValueError, 'Disponíveis: .*Tesouro Selic'):
            tesouro.titulos('debenture')
        with self.assertRaisesRegex(ValueError, 'não encontrado'):
            tesouro.titulos('+')
        with self.assertRaisesRegex(ValueError, '2035-05-15'):
            tesouro.titulos('ipca', 2040)
        with self.assertRaisesRegex(ValueError, 'vencimento inválido'):
            tesouro.titulos(vencimento='15/05/2035')

    def test_historico_prefere_o_nome_exato_e_ordena_por_data(self):
        for nome in ('Tesouro IPCA+', 'ipca+', 'NTN-B Principal'):
            df = tesouro.historico(nome, 2035)
            assert set(df['titulo']) == {'Tesouro IPCA+'}
            assert df['data'].tolist() == ['2026-12-22', '2026-12-23']

    def test_historico_filtra_o_periodo(self):
        dia = datetime.date(2026, 12, 22)
        assert tesouro.historico('ipca+', 2035, data_fim=dia)['taxa_compra'].tolist() == [0.0735]
        assert tesouro.historico('ipca+', 2035, dia, dia)['data'].tolist() == ['2026-12-22']
        with self.assertRaisesRegex(ValueError, 'depois da final'):
            tesouro.historico('ipca+', 2035, dia, datetime.date(2026, 1, 1))
        with self.assertLogs('finbr.tesouro._direto', 'WARNING'):
            assert tesouro.historico('ipca+', 2035, datetime.date(2027, 1, 1)).empty

    def test_historico_ambiguo(self):
        with self.assertRaisesRegex(ValueError, 'ambíguo: .*2008-01-01.*2008-07-01'):
            tesouro.historico('prefixado', 2008)
        with self.assertRaisesRegex(ValueError, 'ambíguo'):
            tesouro.historico('tesouro', 2035)

    def test_preco_zero_vira_vazio(self):
        df = tesouro.historico('LTN', '2008-01')
        sem_nada, so_base = df.iloc[0], df.iloc[1]
        assert sem_nada[['taxa_compra', 'taxa_venda', 'pu_compra', 'pu_base']].isna().all()
        assert so_base['taxa_compra'] == 0.11 and so_base['pu_base'] == 999.10
        assert so_base[['pu_compra', 'pu_venda']].isna().all()

    def test_resposta_inesperada_nao_e_guardada(self):
        self.baixar.return_value = b'<html>manutencao</html>'
        with self.assertRaises(requests.RequestException):
            _direto._baixar_precos()


if __name__ == '__main__':
    unittest.main()
