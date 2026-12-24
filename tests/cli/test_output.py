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


class TestJson(unittest.TestCase):
    def test_nan_vira_null(self):
        saida = io.StringIO()
        df = pd.DataFrame({'a': [1.5, float('nan')], 'b': [1, 2]})
        with contextlib.redirect_stdout(saida):
            _output.emit(df, fmt=_output.Format.json)
        assert 'NaN' not in saida.getvalue()
        assert json.loads(saida.getvalue()) == [{'a': 1.5, 'b': 1}, {'a': None, 'b': 2}]
