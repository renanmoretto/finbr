import datetime
import json
import re
import unittest
from unittest import mock

import pandas as pd
import requests
from typer.testing import CliRunner

from finbr.cli import app

CNPJ = '73232530000139'


class TestFundoCli(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()

    def _run(self, *args):
        return self.runner.invoke(app, ['fundo', *args])

    def _texto(self, r):
        limpo = re.sub(r'\x1b\[[\d;]*m', '', r.output)
        return ' '.join(limpo.replace('│', ' ').split())

    def test_info_com_e_sem_verbo(self):
        for args in (
            [CNPJ, '-f', 'json', '--subclasse', 'A'],
            [CNPJ, 'info', '-f', 'json', '--subclasse', 'A'],
            ['--subclasse', 'A', CNPJ, 'info', '-f', 'json'],
        ):
            with mock.patch('finbr.fundo.info', return_value={'nome': 'ALFA'}) as m:
                r = self._run(*args)
            assert r.exit_code == 0, r.output
            m.assert_called_once_with(CNPJ, 'A')
            assert json.loads(r.output) == {'nome': 'ALFA'}

    def test_buscar_com_e_sem_aspas(self):
        df = pd.DataFrame({'cnpj': ['1'], 'nome': ['DYNAMO COUGAR']})
        for nome in (['dynamo cougar'], ['dynamo', 'cougar']):
            with mock.patch('finbr.fundo.buscar', return_value=df) as m:
                r = self._run('buscar', *nome, '-f', 'csv')
            assert r.exit_code == 0, r.output
            assert 'DYNAMO COUGAR' in r.output
            m.assert_called_once_with('dynamo cougar')

    def test_buscar_vazio_avisa(self):
        with mock.patch('finbr.fundo.buscar', return_value=pd.DataFrame({'cnpj': []})):
            with self.assertLogs('finbr.cli._fundo', 'WARNING') as logs:
                assert self._run('buscar', 'nada').exit_code == 0
        assert "'nada'" in logs.output[0]

    def test_buscar_limita_e_avisa(self):
        df = pd.DataFrame({'cnpj': [str(n) for n in range(30)]})
        with mock.patch('finbr.fundo.buscar', return_value=df):
            with self.assertLogs('finbr.cli._fundo', 'WARNING') as logs:
                r = self._run('buscar', 'itau', '-f', 'csv')
            assert len(r.stdout.splitlines()) == 21
            assert '30 fundos' in logs.output[0] and '--limite 0' in logs.output[0]
            for limite in ('0', '30'):
                r = self._run('buscar', 'itau', '--limite', limite, '-f', 'csv')
                assert len(r.stdout.splitlines()) == 31

    def test_nome_sem_aspas_sugere_aspas(self):
        r = self._run('dynamo', 'cougar')
        assert r.exit_code == 2
        assert 'entre aspas' in self._texto(r)

    def test_verbo_sem_fundo(self):
        r = self._run('', 'cotas')
        assert r.exit_code == 2
        assert 'informe o fundo' in self._texto(r)

    def test_erros_da_biblioteca(self):
        with mock.patch('finbr.fundo.info', side_effect=ValueError('2 fundos para')):
            r = self._run('alfa')
        assert r.exit_code == 2 and '2 fundos para' in r.output
        erro = requests.ConnectionError('fora do ar')
        with mock.patch('finbr.fundo.info', side_effect=erro):
            assert self._run('alfa').exception is erro

    def test_datas_e_mes_inteiro_no_until(self):
        df = pd.DataFrame({'data': ['2026-06-30'], 'cota': [1.0]})
        for verbo in ('rentabilidade', 'cotas'):
            with mock.patch(f'finbr.fundo.{verbo}', return_value=df) as m:
                r = self._run(CNPJ, verbo, '--since', '2026-02', '--until', '2026-06')
            assert r.exit_code == 0, r.output
            m.assert_called_once_with(
                CNPJ, datetime.date(2026, 2, 1), datetime.date(2026, 6, 30), None
            )

    def test_carteira_repassa_opcoes(self):
        df = pd.DataFrame({'data': ['2026-05-31'], 'codigo': ['ENEV3'], 'valor': [1.0]})
        with mock.patch('finbr.fundo.carteira', return_value=df) as m:
            r = self._run(CNPJ, 'carteira', '--mes', '2026-05', '--abrir', '-f', 'csv')
        assert r.exit_code == 0 and 'ENEV3' in r.output
        m.assert_called_once_with(CNPJ, '2026-05', abrir=True)

    def test_vazio_avisa(self):
        for verbo in ('rentabilidade', 'cotas', 'carteira'):
            with mock.patch(f'finbr.fundo.{verbo}', return_value=pd.DataFrame({'data': []})):
                with self.assertLogs('finbr.cli._fundo', 'WARNING'):
                    assert self._run(CNPJ, verbo, '-f', 'json').exit_code == 0


if __name__ == '__main__':
    unittest.main()
