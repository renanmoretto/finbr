import json
import re
import unittest
from unittest import mock

import pandas as pd
import requests
from typer.testing import CliRunner

from finbr.cli import app


class TestBdr(unittest.TestCase):
    def _run(self, *args):
        return CliRunner().invoke(app, ['bdr', *args])

    def test_info_com_e_sem_verbo(self):
        for args in (['aapl34', '-f', 'json'], ['aapl34', 'info', '-f', 'json']):
            with mock.patch('finbr.bdr.info', return_value={'ticker': 'AAPL34'}) as m:
                r = self._run(*args)
            assert r.exit_code == 0, r.output
            m.assert_called_once_with('AAPL34')
            assert json.loads(r.output) == {'ticker': 'AAPL34'}

    def test_ticker_desconhecido_e_varios(self):
        with mock.patch('finbr.bdr.info', side_effect=ValueError('PETR34 não encontrado')):
            r = self._run('PETR34')
        assert r.exit_code == 2
        assert 'PETR34 não encontrado' in re.sub(r'\x1b\[[\d;]*m', '', r.output)
        assert self._run('AAPL34,MSFT34').exit_code == 2

    def test_erro_de_rede_nao_vira_erro_de_uso(self):
        erro = requests.ConnectionError('x')
        with mock.patch('finbr.bdr.info', side_effect=erro):
            assert self._run('AAPL34').exception is erro

    def test_precos(self):
        colunas = pd.MultiIndex.from_product([['Close'], ['AAPL34', 'MSFT34']])
        cotacoes = pd.DataFrame([[1.0, 2.0]], columns=colunas)
        with mock.patch('finbr._yf.precos', return_value=cotacoes) as m:
            r = self._run('AAPL34,MSFT34', 'precos', '-f', 'csv')
        assert r.exit_code == 0, r.output
        assert m.call_args.args[0] == ['AAPL34', 'MSFT34']
