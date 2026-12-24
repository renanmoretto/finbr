import datetime
import unittest
from unittest import mock

import requests

from finbr.b3 import cotahist


def _linha(**campos: str) -> str:
    valores = {
        'TIPO_DE_REGISTRO': '01',
        'DATA_DO_PREGAO': '20261022',
        'CODIGO_BDI': '02',
        'CODIGO_DE_NEGOCIACAO': 'PETR4',
        'TIPO_DE_MERCADO': '010',
        'DATA_DE_VENCIMENTO': '99991231',
        'CODIGO_ISIN': 'BRPETRACNPR6',
        **campos,
    }
    textos = {
        'CODIGO_DE_NEGOCIACAO',
        'NOME_DA_EMPRESA',
        'ESPECIFICACAO_DO_PAPEL',
        'MOEDA_DE_REFERENCIA',
    }
    return ''.join(
        valores.get(campo, '').ljust(tamanho)
        if campo in textos
        else valores.get(campo, '').rjust(tamanho, '0')
        for campo, tamanho in cotahist.FIELD_SIZES.items()
    )


def _arquivo(*linhas: bytes | str) -> bytes:
    corpo = [linha.encode('latin1') if isinstance(linha, str) else linha for linha in linhas]
    return b'\r\n'.join([b'00COTAHIST.2026'.ljust(245), *corpo, b'99COTAHIST.2026'.ljust(245), b''])


class TestCotahist(unittest.TestCase):
    def test_linha_com_acento_em_utf8_nao_desloca_colunas(self):
        campos = {
            'CODIGO_DE_NEGOCIACAO': 'FR0T5L',
            'NOME_DA_EMPRESA': 'FROTA OCEÂNI',
            'ESPECIFICACAO_DO_PAPEL': 'PNA*',
            'QUANTIDADE_NEGOCIADA': '693031',
        }
        ruim = _linha(**campos).encode('utf-8')
        assert len(ruim) == 246
        with self.assertLogs('finbr.b3.cotahist', 'WARNING'):
            df = cotahist.read_bytes(_arquivo(_linha(), ruim))
        assert df['NOME_DA_EMPRESA'][1] == 'FROTA OCEÂNI'
        assert df['QUANTIDADE_NEGOCIADA'][1] == 693031
        assert df['DATA_DE_VENCIMENTO'][1].year == 9999

    def test_acento_em_latin1_continua_igual(self):
        with self.assertNoLogs('finbr.b3.cotahist', 'WARNING'):
            df = cotahist.read_bytes(_arquivo(_linha(NOME_DA_EMPRESA='OCEÂNIA')))
        assert df['NOME_DA_EMPRESA'].tolist() == ['OCEÂNIA']

    def test_volume_em_reais(self):
        df = cotahist.read_bytes(_arquivo(_linha(VOLUME_TOTAL_NEGOCIADO='4469156032')))
        assert df['VOLUME_TOTAL_NEGOCIADO'][0] == 44691560.32

    def test_exercicio_em_pontos_tem_seis_decimais(self):
        linha = _linha(
            CODIGO_DE_NEGOCIACAO='IBOVX191',
            PRECO_DE_EXERCICIO='19100000',
            PRECO_DE_EXERCICIO_EM_PONTOS='191000000000',
        )
        df = cotahist.read_bytes(_arquivo(linha))
        assert df['PRECO_DE_EXERCICIO'][0] == 191000
        assert df['PRECO_DE_EXERCICIO_EM_PONTOS'][0] == 191000

    def test_filtra_por_codigo_exato(self):
        arquivo = _arquivo(
            *(_linha(CODIGO_DE_NEGOCIACAO=c) for c in ('PETR4', 'PETR4F', 'AAPL34', 'VALE3'))
        )
        df = cotahist._read_bytes(arquivo, ['petr4', 'AAPL34'])
        assert df['CODIGO_DE_NEGOCIACAO'].to_list() == ['PETR4', 'AAPL34']
        with self.assertLogs('finbr.b3.cotahist', 'WARNING') as logs:
            assert cotahist._read_bytes(arquivo, ['XXXX3']).is_empty()
        assert 'XXXX3' in logs.output[0]


class TestUltimos(unittest.TestCase):
    def _get(self, publicados, pregoes, status=404):
        def baixar(data):
            if data not in publicados:
                resposta = requests.Response()
                resposta.status_code = status
                raise requests.HTTPError(response=resposta)
            linhas = [
                _linha(CODIGO_DE_NEGOCIACAO=c, DATA_DO_PREGAO=data.strftime('%Y%m%d'))
                for c in publicados[data]
            ]
            return _arquivo(*linhas)

        class Hoje(datetime.date):
            @classmethod
            def today(cls):
                return cls(2027, 1, 5)

        with (
            mock.patch('finbr.b3.cotahist._requests_get_txt', side_effect=baixar),
            mock.patch('finbr.b3.cotahist.datetime.date', Hoje),
        ):
            return cotahist.get_ultimos(['AAPL34'], pregoes)

    def test_pula_dias_sem_arquivo_e_atravessa_o_ano(self):
        d = datetime.date
        publicados = {
            d(2027, 1, 4): ['AAPL34', 'PETR4'],
            d(2026, 12, 30): ['PETR4'],
            d(2026, 12, 29): ['AAPL34'],
            d(2026, 12, 28): ['AAPL34'],
        }
        with self.assertNoLogs('finbr.b3.cotahist', 'WARNING'):
            df, datas = self._get(publicados, 3)
        assert datas == [d(2026, 12, 29), d(2026, 12, 30), d(2027, 1, 4)]
        assert [x.date() for x in df['DATA_DO_PREGAO']] == [d(2026, 12, 29), d(2027, 1, 4)]

    def test_falhas(self):
        with self.assertRaisesRegex(requests.RequestException, 'nenhum arquivo'):
            self._get({}, 2)
        with self.assertRaises(requests.HTTPError):
            self._get({}, 2, status=500)
        with self.assertRaisesRegex(ValueError, 'inválido'):
            self._get({}, 0)
