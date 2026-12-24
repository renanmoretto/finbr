import datetime
import json
import re
import tempfile
import unittest
from pathlib import Path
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
        saida = re.sub(r'\x1b\[[\d;]*m', '', self._run('', 'proventos').output)
        assert 'finbr fii <TICKER>' in saida

    def test_documentos(self):
        df = pd.DataFrame({'id': [1]})
        with mock.patch('finbr.fii.documentos', return_value=df) as m:
            r = self._run(
                'HGLG11', 'documentos', '--tipo', 'ata', '--since', '2026-01-02', '-f', 'json'
            )
        assert r.exit_code == 0, r.output
        m.assert_called_once_with('HGLG11', datetime.date(2026, 1, 2), None, 'ata')
        assert json.loads(r.output) == [{'id': 1}]

    def test_relatorio(self):
        campos = ('ticker', 'categoria', 'especie', 'data_referencia', 'data', 'link')
        documento = {c: c for c in campos} | {
            'tipo': '',
            'id': 7,
            'paginas': ['um', 'dois'],
        }
        with mock.patch('finbr.fii.relatorio', return_value=documento) as m:
            r = self._run('HGLG11', 'relatorio', '--id', '7')
            assert r.exit_code == 0, r.output
            m.assert_called_once_with('HGLG11', None, 7)
            assert 'id: 7' in r.output and 'tipo:' not in r.output
            assert '--- página 2 de 2 ---\ndois' in r.output

            r = self._run('HGLG11', 'relatorio', '-f', 'json')
            assert json.loads(r.output) == documento

            with tempfile.TemporaryDirectory() as pasta:
                md, js = Path(pasta) / 'a.md', Path(pasta) / 'a.json'
                assert self._run('HGLG11', 'relatorio', '-o', str(md)).exit_code == 0
                assert 'dois' in md.read_text(encoding='utf-8')
                assert self._run('HGLG11', 'relatorio', '-o', str(js)).exit_code == 0
                assert json.loads(js.read_text(encoding='utf-8')) == documento

    def test_relatorio_recusa_tabela_antes_de_baixar(self):
        with mock.patch('finbr.fii.relatorio') as m:
            assert self._run('HGLG11', 'relatorio', '-f', 'csv').exit_code == 2
            assert self._run('HGLG11', 'relatorio', '-o', 'a.pdf').exit_code == 2
        m.assert_not_called()
