import datetime
import io
import json
import re
import unittest
from unittest import mock

import pandas as pd
import requests
from rich.console import Console
from typer.testing import CliRunner

from finbr.cli import _output, app
from finbr.cli._tesouro import _RESUMO

PRECOS = pd.DataFrame([{'data': '2026-12-23', 'nome': 'Tesouro IPCA+ 2035', 'taxa_compra': 0.0737}])


class TestTesouro(unittest.TestCase):
    def _run(self, *args):
        return CliRunner().invoke(app, ['tesouro', *args])

    def test_titulos(self):
        with mock.patch('finbr.tesouro.titulos', return_value=PRECOS) as m:
            r = self._run('titulos', '--titulo', 'ipca', '--vencimento', '2035', '-f', 'json')
        assert r.exit_code == 0, r.output
        m.assert_called_once_with('ipca', '2035')
        assert json.loads(r.output)[0]['taxa_compra'] == 0.0737

    def test_historico(self):
        with mock.patch('finbr.tesouro.historico', return_value=PRECOS) as m:
            r = self._run('historico', 'ipca+', '2035', '--since', '2026-01', '-f', 'csv')
        assert r.exit_code == 0, r.output
        m.assert_called_once_with('ipca+', '2035', datetime.date(2026, 1, 1), None)
        assert r.output.splitlines()[0] == 'data,nome,taxa_compra'

    def test_historico_vazio(self):
        with mock.patch('finbr.tesouro.historico', return_value=PRECOS.iloc[:0]):
            r = self._run('historico', 'ipca+', '2035', '-f', 'table')
        assert r.exit_code == 0, r.output

    def test_negociacoes(self):
        negocios = pd.DataFrame([{**dict.fromkeys(_RESUMO, 1), 'isin': 'BRLTN'}])
        args = ('negociacoes', '--titulo', 'LTN', '--until', '2026-12-01', '-f', 'json')
        with mock.patch('finbr.tesouro.negociacoes', return_value=negocios) as m:
            resumo, completo = self._run(*args), self._run(*args, '--completo')
        assert resumo.exit_code == 0, resumo.output
        m.assert_called_with('LTN', None, None, datetime.date(2026, 12, 1))
        assert list(json.loads(resumo.output)[0]) == _RESUMO
        assert json.loads(completo.output)[0]['isin'] == 'BRLTN'

    def test_negociacoes_cabem_em_80_colunas(self):
        linha = {
            'titulo': 'NTN-B',
            'parte': 'principal',
            'vencimento': '2028-08-15',
            'operacoes': 1000,
            'quantidade': 12190159,
            'volume': 974313847.78,
            'pu_med': 20571.1944,
            'taxa_med': 0.135164,
            'isin': 'BRSTNCNTB0A6',
        }
        negocios = pd.DataFrame([{'data': d, **linha} for d in ('2026-12-22', '2026-12-23')])
        for dias in (1, 2):
            saida = io.StringIO()
            with (
                mock.patch('finbr.tesouro.negociacoes', return_value=negocios.iloc[:dias]),
                mock.patch.object(_output, 'console', Console(file=saida, width=80)),
            ):
                r = self._run('negociacoes', '--completo', '-f', 'table')
            assert r.exit_code == 0, r.output
            assert '974,313,847.78' in saida.getvalue() and '2028-08-15' in saida.getvalue()
            assert '2026-12-22' in saida.getvalue()
            assert '…' not in saida.getvalue()

    def test_filtro_errado_e_erro_de_uso(self):
        with mock.patch('finbr.tesouro.titulos', side_effect=ValueError('título não encontrado')):
            r = self._run('titulos', '--titulo', 'xyz')
        assert r.exit_code == 2
        assert 'título não encontrado' in re.sub(r'\x1b\[[\d;]*m', '', r.output)

    def test_erro_de_rede_nao_vira_erro_de_uso(self):
        erro = requests.ConnectionError('x')
        with mock.patch('finbr.tesouro.titulos', side_effect=erro):
            assert self._run('titulos').exception is erro


if __name__ == '__main__':
    unittest.main()
