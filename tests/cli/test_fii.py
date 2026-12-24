import json
import unittest
from unittest import mock

import requests
from typer.testing import CliRunner

from finbr.cli import app


class TestFii(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()

    def _run(self, *args):
        return self.runner.invoke(app, ['fii', *args])

    def test_info_com_e_sem_verbo(self):
        for args in (['hglg11', '-f', 'json'], ['hglg11', 'info', '-f', 'json']):
            with mock.patch('finbr.fii.info', return_value={'ticker': 'HGLG11'}) as m:
                r = self._run(*args)
            assert r.exit_code == 0, r.output
            m.assert_called_once_with('HGLG11')
            assert json.loads(r.output) == {'ticker': 'HGLG11'}

    def test_ticker_desconhecido_e_varios(self):
        with mock.patch('finbr.fii.info', side_effect=ValueError('PETR4 não encontrado')):
            r = self._run('PETR4')
        assert r.exit_code == 2
        assert 'PETR4 não encontrado' in r.output
        assert self._run('HGLG11,KNCR11').exit_code == 2

    def test_erro_de_rede_nao_vira_erro_de_uso(self):
        erro = requests.exceptions.JSONDecodeError('x', '', 0)
        with mock.patch('finbr.fii.info', side_effect=erro):
            r = self._run('HGLG11')
        assert r.exception is erro
