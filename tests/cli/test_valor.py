import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import typer
from typer.testing import CliRunner

from finbr.cli import app

CASOS = [
    (['macro', 'cdi'], '0.1365', {'cdi': 0.1365}),
    (['macro', 'selic'], '0.1375', {'selic': 0.1375}),
    (['dus', 'proximo', '2024-12-24'], '2024-12-26', {'data': '2024-12-26'}),
    (['dus', 'ultimo', '2024-12-26'], '2024-12-24', {'data': '2024-12-24'}),
    (['dus', 'delta', '2024-12-26', '-n', '-1'], '2024-12-24', {'data': '2024-12-24'}),
    (['dus', 'dif', '2024-12-23', '2024-12-26'], '2', {'dias': 2}),
    (['dus', 'eh-util', '2024-12-25'], 'não', {'dia_util': False}),
    (['di1', 'DI1F27'], '2027-01-04', {'vencimento': '2027-01-04'}),
    (['di1', 'DI1F27', 'vencimento'], '2027-01-04', {'vencimento': '2027-01-04'}),
]


def _folhas(comando, caminho=()):
    if not hasattr(comando, 'commands'):
        yield ' '.join(caminho), comando
        return
    for nome, sub in comando.commands.items():
        yield from _folhas(sub, (*caminho, nome))


class TestValor(unittest.TestCase):
    def setUp(self):
        for nome, valor in (('_cdi', 0.1365), ('_selic', 0.1375)):
            p = mock.patch(f'finbr.cli._macro.{nome}', return_value=valor)
            p.start()
            self.addCleanup(p.stop)

    def _run(self, *args):
        r = CliRunner().invoke(app, list(args))
        assert r.exit_code == 0, r.output
        return r.output

    def test_sem_formato_sai_o_valor_puro(self):
        for args, texto, _ in CASOS:
            with self.subTest(args):
                assert self._run(*args) == f'{texto}\n'

    def test_json(self):
        for args, _, esperado in CASOS:
            with self.subTest(args):
                assert json.loads(self._run(*args, '-f', 'json')) == esperado

    def test_csv(self):
        assert self._run('macro', 'cdi', '-f', 'csv') == 'cdi\n0.1365\n'

    def test_arquivo(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / 'cdi.json'
            assert self._run('macro', 'cdi', '-o', str(arquivo)) == ''
            assert json.loads(arquivo.read_text(encoding='utf-8')) == {'cdi': 0.1365}

    def test_di1_calculos(self):
        data = ('--data', '2026-01-05')
        for verbo, valor in (('dias', None), ('pu', '0.12'), ('taxa', '95000'), ('dv01', '0.12')):
            args = ['di1', 'DI1F27', verbo, *([valor] if valor else []), *data]
            with self.subTest(verbo):
                puro = self._run(*args)
                assert json.loads(self._run(*args, '-f', 'json')) == {verbo: json.loads(puro)}

    def test_di1_formato_antes_do_verbo(self):
        antes = self._run('di1', '-f', 'json', 'DI1F27', 'vencimento')
        assert json.loads(antes) == {'vencimento': '2027-01-04'}

    def test_cache_limpar(self):
        with mock.patch('finbr.cli._cache._cache.limpar', return_value=3):
            assert json.loads(self._run('cache', 'limpar', '-f', 'json')) == {'removidos': 3}
            assert self._run('cache', 'limpar').startswith('3 arquivo(s) removido(s)')

    def test_todo_subcomando_aceita_formato_e_arquivo(self):
        for nome, comando in _folhas(typer.main.get_command(app)):
            opcoes = {o for p in comando.params for o in p.opts}
            with self.subTest(nome):
                assert {'-f', '-o'} <= opcoes


if __name__ == '__main__':
    unittest.main()
