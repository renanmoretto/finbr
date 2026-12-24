import json
import unittest
from unittest import mock

import pandas as pd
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

    def test_informes_repassam_opcoes(self):
        df = pd.DataFrame({'ticker': ['HGLG11'], 'valor': [1.0]})
        for verbo in ('balanco', 'resultados'):
            with mock.patch(f'finbr.fii.{verbo}', return_value=df) as m:
                r = self._run(
                    'HGLG11', verbo, '--ano-inicio', '2024', '--ano-fim', '2025', '--completo'
                )
            assert r.exit_code == 0, r.output
            m.assert_called_once_with('HGLG11', 2024, 2025, completo=True)
        for verbo in ('indicadores', 'ativos', 'imoveis', 'inquilinos'):
            with mock.patch(f'finbr.fii.{verbo}', return_value=df) as m:
                assert self._run('HGLG11', verbo).exit_code == 0
            m.assert_called_once_with('HGLG11', None, None)

    def test_informe_vazio_avisa(self):
        with mock.patch('finbr.fii.resultados', return_value=pd.DataFrame({'ticker': []})):
            with self.assertLogs('finbr.cli._fii', 'WARNING') as logs:
                r = self._run('HGLG11', 'resultados', '-f', 'json')
        assert r.exit_code == 0
        assert 'sem resultados na CVM para HGLG11' in logs.output[0]

    def test_proventos_e_precos(self):
        df = pd.DataFrame({'ticker': ['HGLG11'], 'valor': [1.17]})
        with mock.patch('finbr.fii.proventos', return_value=df) as m:
            r = self._run('HGLG11', 'proventos', '-f', 'csv')
        assert r.exit_code == 0 and '1.17' in r.output
        m.assert_called_once_with('HGLG11')

        colunas = pd.MultiIndex.from_product([['Close'], ['HGLG11', 'KNCR11']])
        cotacoes = pd.DataFrame([[1.0, 2.0]], columns=colunas)
        with mock.patch('finbr._yf.precos', return_value=cotacoes) as m:
            r = self._run('HGLG11,KNCR11', 'precos', '-f', 'csv')
        assert r.exit_code == 0, r.output
        assert m.call_args.args[0] == ['HGLG11', 'KNCR11']

    def test_verbo_sem_ticker_cita_o_grupo_certo(self):
        assert 'finbr fii <TICKER>' in self._run('', 'proventos').output
