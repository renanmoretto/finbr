import unittest
from unittest import mock

import requests

from finbr import fundamentus
from finbr._http import LimiteDeRequisicoes


def _pagina(html: str):
    return mock.patch('finbr.fundamentus._request', return_value=mock.Mock(text=html))


class TestRequest(unittest.TestCase):
    def test_repete_pagina_vazia(self):
        vazia = mock.Mock(content=b'', status_code=200)
        cheia = mock.Mock(content=b'ok', status_code=200)
        with (
            mock.patch('finbr.fundamentus.time.sleep') as sleep,
            self.assertLogs('finbr.fundamentus', 'WARNING'),
        ):
            with mock.patch('finbr.fundamentus.requests.get', side_effect=[vazia, cheia]):
                assert fundamentus._request('http://x') is cheia
            sleep.assert_called_once_with(6)
            with mock.patch('finbr.fundamentus.requests.get', return_value=vazia) as m:
                with self.assertRaisesRegex(LimiteDeRequisicoes, '3 tentativas em 18s'):
                    fundamentus._request('http://x')
        assert m.call_count == 3

    def test_429_conta_como_limite(self):
        recusada = mock.Mock(content=b'Too Many Requests', status_code=429)
        with (
            mock.patch('finbr.fundamentus.time.sleep'),
            mock.patch('finbr.fundamentus.requests.get', return_value=recusada),
            self.assertLogs('finbr.fundamentus', 'WARNING'),
            self.assertRaises(LimiteDeRequisicoes),
        ):
            fundamentus._request('http://x')

    def test_outro_erro_http_nao_e_limite(self):
        falha = mock.Mock(status_code=500, content=b'')
        falha.raise_for_status.side_effect = requests.HTTPError('500')
        with mock.patch('finbr.fundamentus.requests.get', return_value=falha) as m:
            with self.assertRaises(requests.HTTPError):
                fundamentus._request('http://x')
        assert m.call_count == 1


class TestTickerDesconhecido(unittest.TestCase):
    def test_links_sem_tabela(self):
        for funcao in (fundamentus.resultados_trimestrais, fundamentus.apresentacoes):
            with _pagina('<p>nada</p>'), self.assertRaisesRegex(ValueError, 'ZZZZ3 sem'):
                funcao('ZZZZ3')


class TestDetalhes(unittest.TestCase):
    def _linha(self, label, valor):
        return (
            f'<td class="label"><span class="help">?</span><span class="txt">{label}</span></td>'
            f'<td class="data"><span class="txt">{valor}</span></td>'
        )

    def test_acao(self):
        with _pagina(self._linha('Papel', 'PETR4') + self._linha('Div. Yield', '7,5%')):
            assert fundamentus.detalhes('PETR4') == {'papel': 'PETR4', 'div_yield': 0.075}

    def test_fii_e_desconhecido(self):
        html = self._linha('FII', 'HGLG11') + '<td class="label"></td>'
        with _pagina(html), self.assertRaisesRegex(ValueError, 'use `finbr fii HGLG11`'):
            fundamentus.detalhes('HGLG11')
        with _pagina('Nenhum papel encontrado'):
            with self.assertRaisesRegex(ValueError, 'ZZZZ3 não encontrado'):
                fundamentus.detalhes('ZZZZ3')


class TestProventosFii(unittest.TestCase):
    def test_proventos(self):
        def linha(*celulas):
            return '<tr>' + ''.join(f'<td>{c}</td>' for c in celulas) + '</tr>'

        html = (
            '<table><thead><tr><th>Última Data Com</th><th>Tipo</th></tr></thead>'
            + linha('30/11/2026', 'Rendimento', '14/12/2026', '1.001,17')
            + linha('30/10/2026', 'Amortização', '-', '0,5')
            + linha('x', 'Rendimento', '14/12/2026', '1')
            + '</table>'
        )
        with _pagina(html), self.assertLogs('finbr.fundamentus', 'WARNING') as logs:
            out = fundamentus.proventos_fii('HGLG11')
        assert len(logs.output) == 1
        assert out == [
            {
                'data_com': '2026-11-30',
                'data_pagamento': '2026-12-14',
                'tipo': 'Rendimento',
                'valor': 1001.17,
            },
            {
                'data_com': '2026-10-30',
                'data_pagamento': None,
                'tipo': 'Amortização',
                'valor': 0.5,
            },
        ]

    def test_sem_tabela(self):
        with _pagina('Nenhum provento encontrado'):
            assert fundamentus.proventos_fii('ZZZZ11') == []
