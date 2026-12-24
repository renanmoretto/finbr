import json
import unittest
from unittest import mock

import pandas as pd
from typer.testing import CliRunner

from finbr.cli import app


class TestIndiceCli(unittest.TestCase):
    def test_flags_depois_do_nome_sem_verbo(self):
        df = pd.DataFrame({'codigo': ['PETR4']})
        with mock.patch('finbr.b3.indices.composicao', return_value=df) as m:
            r = CliRunner().invoke(app, ['indice', 'ibov', '-f', 'json'])
        assert r.exit_code == 0, r.output
        assert json.loads(r.output) == [{'codigo': 'PETR4'}]
        m.assert_called_once_with('IBOV')
