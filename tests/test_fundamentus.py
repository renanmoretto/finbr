import unittest
from unittest import mock

from finbr import fundamentus


def _pagina(html: str):
    return mock.patch('finbr.fundamentus._request', return_value=mock.Mock(text=html))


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
