import json
import unittest
from unittest import mock

import pandas as pd
from typer.testing import CliRunner

from finbr.b3.plantao_noticias import NoticiaB3
from finbr.cli import app


def _noticia(headline: str) -> NoticiaB3:
    return NoticiaB3(
        {
            'IdAgencia': 18,
            'content': '',
            'dateTime': '2026-12-22 18:29:39',
            'headline': headline,
            'id': 1,
        }
    )


class TestNoticias(unittest.TestCase):
    def _tickers(self, ticker: str) -> list[str]:
        noticias = [
            _noticia('PETROBRAS (PETR-N2) - Fato Relevante - 22/12/26'),
            _noticia('FII HGLG PAX (HGLG) - Fato Relevante - 22/12/26'),
        ]
        with mock.patch('finbr.cli._b3.plantao_noticias.get', return_value=noticias):
            r = CliRunner().invoke(app, ['b3', 'noticias', '--ticker', ticker, '-f', 'json'])
        assert r.exit_code == 0, r.output
        return [linha['ticker'] for linha in json.loads(r.stdout)]

    def test_ticker_completo_ou_codigo(self):
        assert self._tickers('PETR4') == ['PETR']
        assert self._tickers('petr') == ['PETR']
        assert self._tickers('HGLG11') == ['HGLG']

    def test_sem_noticias_avisa(self):
        with self.assertLogs('finbr.cli._b3', 'WARNING'):
            assert self._tickers('ZZZZ3') == []


class TestTitulo(unittest.TestCase):
    def test_formatos_da_b3(self):
        casos = {
            'PETROBRAS (PETR-N2) - Fato Relevante - 22/12/26': 'Fato Relevante - 22/12/26',
            'ISEC (IMWL) CRI E:301 S:1(s) ATA AGE - 23/12/2026 15:00': (
                'CRI E:301 S:1(s) ATA AGE - 23/12/2026 15:00'
            ),
            'IT NOW DIVD (DIVD) 54.314.981/0001-70 - Dados diarios  - 21/12/2026': (
                'Dados diarios - 21/12/2026'
            ),
            'EMISSORES EM SITUACAO ESPECIAL': 'EMISSORES EM SITUACAO ESPECIAL',
        }
        for headline, titulo in casos.items():
            assert _noticia(headline).titulo == titulo


class TestCotahist(unittest.TestCase):
    def test_ticker_chega_na_biblioteca(self):
        for verbo, valor, funcao in (('ano', '2026', 'get_ano'), ('dia', '2026-12-22', 'get')):
            df = pd.DataFrame({'CODIGO_DE_NEGOCIACAO': ['PETR4']})
            with mock.patch(f'finbr.cli._b3._cotahist.{funcao}', return_value=df) as m:
                r = CliRunner().invoke(
                    app, ['b3', 'cotahist', verbo, valor, '--ticker', 'petr4,AAPL34', '-f', 'json']
                )
            assert r.exit_code == 0, r.output
            assert m.call_args.kwargs['tickers'] == ['PETR4', 'AAPL34']
