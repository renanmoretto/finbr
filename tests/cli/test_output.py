import contextlib
import io
import json
import unittest
from unittest import mock

import pandas as pd
from rich.console import Console

from finbr.cli import _output


class TestTabela(unittest.TestCase):
    def test_link_cortado_continua_clicavel(self):
        url = 'https://a.b/' + 'c' * 50
        saida = io.StringIO()
        console = Console(file=saida, force_terminal=True, width=40)
        with mock.patch.object(_output, 'console', console):
            _output.emit(pd.DataFrame({'x': ['y' * 30], 'link': [url]}), fmt=_output.Format.table)
        assert f';{url}\x1b' in saida.getvalue()

    def test_coluna_vazia_nao_ocupa_espaco(self):
        saida = io.StringIO()
        df = pd.DataFrame({'cheia': [1, 0], 'nula': [None, float('nan')], 'branca': ['', '']})
        with mock.patch.object(_output, 'console', Console(file=saida, width=80)):
            _output.emit(df, fmt=_output.Format.table)
        assert 'cheia' in saida.getvalue()
        assert 'nula' not in saida.getvalue() and 'branca' not in saida.getvalue()

    def _ajustada(self, largura):
        saida = io.StringIO()
        df = pd.DataFrame(
            {'data': ['2026-12-23'], 'nome': ['Tesouro IPCA+ 2035'], 'pu_compra': [2658.6]}
        )
        with mock.patch.object(_output, 'console', Console(file=saida, width=largura)):
            _output.emit(df, fmt=_output.Format.table, opcionais=['data', 'inexistente'])
        return saida.getvalue()

    def test_terminal_largo_mostra_todas_as_colunas(self):
        saida = self._ajustada(80)
        assert '2026-12-23' in saida and 'pu_compra' in saida
        assert 'ocultas' not in saida

    def test_terminal_estreito_esconde_opcionais_e_avisa(self):
        saida = self._ajustada(34)
        assert '2026-12-23' not in saida
        assert 'Tesouro IPCA+ 2035' in saida and '2,658.6' in saida
        assert 'Colunas ocultas: data' in saida and 'inexistente' not in saida

    def test_nome_quebra_mas_numero_nao(self):
        saida = self._ajustada(28)
        assert '2,658.6' in saida and 'Tesouro IPCA+ 2035' not in saida
        assert '…' not in saida


class TestJson(unittest.TestCase):
    def test_nan_vira_null(self):
        saida = io.StringIO()
        df = pd.DataFrame({'a': [1.5, float('nan')], 'b': [1, 2]})
        with contextlib.redirect_stdout(saida):
            _output.emit(df, fmt=_output.Format.json)
        assert 'NaN' not in saida.getvalue()
        assert json.loads(saida.getvalue()) == [{'a': 1.5, 'b': 1}, {'a': None, 'b': 2}]
