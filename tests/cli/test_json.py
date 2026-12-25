import json
import unittest
from unittest import mock

import typer
from typer.testing import CliRunner

from finbr.cli import app
from finbr.cli._json import expande_json


def _folhas(comando, caminho=()):
    if not hasattr(comando, 'commands'):
        yield caminho, comando
        return
    for nome, filho in comando.commands.items():
        yield from _folhas(filho, (*caminho, nome))


class TestJson(unittest.TestCase):
    def test_todo_comando_tem_f(self):
        folhas = list(_folhas(typer.main.get_command(app)))
        assert len(folhas) > 30
        for caminho, comando in folhas:
            opcoes = {o for p in comando.params for o in p.opts}
            assert '-f' in opcoes, caminho

    def test_qualquer_posicao(self):
        for args in (
            ['fundo', '1', '--json'],
            ['fundo', '--json', '1'],
            ['--json', 'fundo', '1'],
            ['fundo', '1', 'info', '--json'],
            ['fundo', '1', '--json', 'info'],
        ):
            with mock.patch('finbr.fundo.info', return_value={'nome': 'ALFA'}):
                r = CliRunner().invoke(app, args)
            assert r.exit_code == 0, (args, r.output)
            assert json.loads(r.stdout) == {'nome': 'ALFA'}

    def test_so_mexe_no_que_e_opcao(self):
        assert expande_json(['a', '-f', 'csv']) == ['a', '-f', 'csv']
        assert expande_json(['a', '--', '--json']) == ['a', '--', '--json']
        assert expande_json(['a', '--json', '--', 'b']) == ['a', '-f', 'json', '--', 'b']
        assert expande_json(['--json']) == ['--json']


if __name__ == '__main__':
    unittest.main()
