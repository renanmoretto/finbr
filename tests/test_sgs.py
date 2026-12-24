import unittest
from unittest import mock

import requests

from finbr import sgs

_SOAP = b"""<?xml version="1.0" encoding="utf-8"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body><ns1:getUltimoValorXMLResponse xmlns:ns1="http://publico.ws.casosdeuso.sgs.pec.bcb.gov.br"><getUltimoValorXMLReturn>&lt;?xml version='1.0' encoding='ISO-8859-1'?&gt;
&lt;resposta status='2' descricao='Processado com sucesso'&gt;&lt;SERIE&gt;&lt;NOME&gt;Produto interno bruto em R$ correntes&lt;/NOME&gt;&lt;CODIGO&gt;1207&lt;/CODIGO&gt;&lt;PERIODICIDADE&gt;A&lt;/PERIODICIDADE&gt;&lt;UNIDADE&gt;R$&lt;/UNIDADE&gt;&lt;DATA&gt;&lt;DIA&gt;1&lt;/DIA&gt;&lt;MES&gt;1&lt;/MES&gt;&lt;ANO&gt;2025&lt;/ANO&gt;&lt;/DATA&gt;&lt;VALOR&gt;12.738.565,10&lt;/VALOR&gt;&lt;/SERIE&gt;&lt;/resposta&gt;</getUltimoValorXMLReturn></ns1:getUltimoValorXMLResponse></soapenv:Body></soapenv:Envelope>"""


class TestMetadata(unittest.TestCase):
    def test_parse_soap(self):
        resposta = mock.Mock(status_code=200, content=_SOAP)
        with mock.patch('finbr.sgs.requests.post', return_value=resposta):
            meta = sgs.metadata(1207)
        assert meta == {
            'codigo': 1207,
            'nome': 'Produto interno bruto em R$ correntes',
            'periodicidade': 'anual',
            'unidade': 'R$',
            'ultima_data': '2025-01-01',
            'ultimo_valor': 12738565.10,
        }

    def test_codigo_inexistente(self):
        with mock.patch('finbr.sgs.requests.post', return_value=mock.Mock(status_code=500)):
            with self.assertRaises(ValueError):
                sgs.metadata(99999999)


class TestPesquisar(unittest.TestCase):
    def test_populares_primeiro_sem_duplicar_catalogo(self):
        catalogo = [
            {
                'codigo': 11,
                'nome': 'Taxa de juros - Selic',
                'periodicidade': 'diária',
                'unidade': '',
                'inicio': '',
            },
            {
                'codigo': 4390,
                'nome': 'Selic acumulada no mês',
                'periodicidade': 'mensal',
                'unidade': '',
                'inicio': '',
            },
        ]
        with mock.patch('finbr.sgs._catalogo', return_value=catalogo):
            codigos = [s['codigo'] for s in sgs.pesquisar('SELIC')]
        assert codigos == [11, 432, 1178, 4390]

    def test_acentos_e_varios_termos(self):
        with mock.patch('finbr.sgs._catalogo', return_value=[]):
            assert [s['codigo'] for s in sgs.pesquisar('inflação 12 meses')] == [13522]
            assert [s['codigo'] for s in sgs.pesquisar('Dólar')] == [1, 10813]

    def test_codigo_vai_para_metadata(self):
        with mock.patch('finbr.sgs.metadata', return_value={'codigo': 433}) as m:
            assert sgs.pesquisar('433') == [{'codigo': 433}]
        m.assert_called_once()


class TestCatalogo(unittest.TestCase):
    def setUp(self):
        self.ruim = mock.Mock(status_code=200, content=b'<html>')
        self.ruim.json.side_effect = requests.exceptions.JSONDecodeError('erro', '<html>', 0)
        self.boa = mock.Mock(status_code=200, content=b'{}')
        self.boa.json.return_value = {
            'result': {'count': 1, 'results': [{'codigo_sgs': '1', 'title': 'Dólar'}]}
        }

    def _busca(self, *respostas):
        with (
            mock.patch('finbr.sgs.requests.get', side_effect=respostas) as get,
            mock.patch('finbr.sgs.time.sleep') as sleep,
            self.assertLogs('finbr.sgs', 'WARNING'),
        ):
            try:
                return sgs._catalogo('dolar', 50, 20), get.call_count, sleep.call_count
            except requests.RequestException as e:
                return e, get.call_count, sleep.call_count

    def test_resposta_que_nao_e_json_tenta_de_novo(self):
        series, chamadas, esperas = self._busca(self.ruim, self.boa)
        assert [s['codigo'] for s in series] == [1]
        assert (chamadas, esperas) == (2, 1)

    def test_desiste_com_erro_claro(self):
        erro, chamadas, esperas = self._busca(self.ruim, self.ruim, self.ruim)
        assert 'tente de novo' in str(erro)
        assert (chamadas, esperas) == (3, 2)
