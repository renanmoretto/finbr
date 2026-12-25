import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
import polars as pl
import requests
import typer
from typer.testing import CliRunner

from finbr import cvm
from finbr._http import LimiteDeRequisicoes
from finbr.cli import app
from finbr.cli._acao import _parse_tickers, tabela_precos

DATAS = pd.to_datetime(['2024-01-02', '2024-01-03'])
DATAS.name = 'Date'


def _yf_frame(tickers: list[str]) -> pd.DataFrame:
    campos = ['Close', 'High', 'Low', 'Open', 'Volume']
    colunas = pd.MultiIndex.from_product([campos, tickers], names=['Price', 'Ticker'])
    valores = [
        [float(i * 10 + j + linha) for i in range(len(campos)) for j in range(len(tickers))]
        for linha in range(len(DATAS))
    ]
    return pd.DataFrame(valores, index=DATAS, columns=colunas)


class TestParseTickers(unittest.TestCase):
    def test_virgula_espaco_caixa_e_duplicados(self):
        assert _parse_tickers(['petr4, vale3', 'ITUB4', 'PETR4']) == ['PETR4', 'VALE3', 'ITUB4']


class TestTabelaPrecos(unittest.TestCase):
    def test_um_ticker_vira_ohlcv_plano(self):
        df = tabela_precos(_yf_frame(['PETR4']), ['PETR4'])
        assert df.columns.tolist() == ['Open', 'High', 'Low', 'Close', 'Volume']
        assert df.columns.name is None
        assert df['Close'].tolist() == [0.0, 1.0]

    def test_varios_tickers_um_campo_na_ordem_pedida(self):
        df = tabela_precos(_yf_frame(['PETR4', 'VALE3']), ['VALE3', 'PETR4'])
        assert df.columns.tolist() == ['VALE3', 'PETR4']
        assert df['VALE3'].tolist() == [1.0, 2.0]

    def test_campo_case_insensitive(self):
        df = tabela_precos(_yf_frame(['PETR4', 'VALE3']), ['PETR4', 'VALE3'], campo='volume')
        assert df['PETR4'].tolist() == [40.0, 41.0]

    def test_erros(self):
        frame = _yf_frame(['PETR4', 'VALE3'])
        with self.assertRaises(typer.BadParameter):
            tabela_precos(frame, ['PETR4', 'VALE3'], campo='xyz')
        with self.assertRaises(typer.BadParameter):
            tabela_precos(frame.iloc[0:0], ['PETR4', 'VALE3'])
        frame['Close'] = float('nan')
        with self.assertRaises(typer.BadParameter) as ctx:
            tabela_precos(frame, ['PETR4', 'VALE3'])
        assert 'VALE3' in str(ctx.exception)

    def test_ticker_sem_precos_fica_de_fora(self):
        frame = _yf_frame(['PETR4', 'VALE3'])
        frame[('Close', 'VALE3')] = float('nan')
        assert tabela_precos(frame, ['PETR4', 'VALE3']).columns.tolist() == ['PETR4']


class TestAcaoCli(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()

    def test_precos_varios(self):
        with mock.patch('finbr._yf.precos', return_value=_yf_frame(['PETR4', 'VALE3'])) as m:
            r = self.runner.invoke(app, ['acao', 'petr4,vale3', 'precos', '-f', 'csv'])
        assert r.exit_code == 0, r.output
        assert m.call_args.args[0] == ['PETR4', 'VALE3']
        assert r.output.splitlines() == [
            'Date,PETR4,VALE3',
            '2024-01-02,0.0,1.0',
            '2024-01-03,1.0,2.0',
        ]

    def test_precos_um(self):
        with mock.patch('finbr._yf.precos', return_value=_yf_frame(['PETR4'])):
            r = self.runner.invoke(app, ['acao', 'PETR4', 'precos', '-f', 'csv'])
        assert r.exit_code == 0, r.output
        assert r.output.splitlines()[0] == 'Date,Open,High,Low,Close,Volume'

    def test_precos_json(self):
        with mock.patch('finbr._yf.precos', return_value=_yf_frame(['PETR4', 'VALE3'])):
            r = self.runner.invoke(app, ['acao', 'PETR4,VALE3', 'precos', '-f', 'json'])
        assert r.exit_code == 0, r.output
        primeiro = json.loads(r.output)[0]
        assert primeiro == {'Date': '2024-01-02T00:00:00', 'PETR4': 0.0, 'VALE3': 1.0}

    def test_precos_parcial_avisa_e_sai_com_erro(self):
        frame = _yf_frame(['PETR4', 'ZZZZ3'])
        frame[('Close', 'ZZZZ3')] = float('nan')
        with mock.patch('finbr._yf.precos', return_value=frame):
            r = self.runner.invoke(app, ['acao', 'PETR4,ZZZZ3', 'precos', '-f', 'csv'])
        assert r.exit_code == 1
        assert r.stdout.splitlines()[0] == 'Date,PETR4'
        assert '1 de 2 tickers obtidos' in r.stderr
        assert 'sem preços no Yahoo para ZZZZ3' in r.stderr

    def test_um_ticker_sem_verbo_continua_resumo(self):
        with mock.patch('finbr.fundamentus.detalhes', return_value={'nome': 'X'}) as m:
            r = self.runner.invoke(app, ['acao', '-f', 'csv', 'aaaa3'])
        assert r.exit_code == 0, r.output
        m.assert_called_once_with('AAAA3')

    def test_flags_depois_do_ticker_sem_verbo(self):
        for args in (
            ['aaaa3', '-f', 'json'],
            ['aaaa3', '--format', 'json'],
            ['aaaa3', '--format=json'],
        ):
            with self.subTest(args=args):
                with mock.patch('finbr.fundamentus.detalhes', return_value={'nome': 'X'}) as m:
                    r = self.runner.invoke(app, ['acao', *args])
                assert r.exit_code == 0, r.output
                assert json.loads(r.output) == {'nome': 'X'}
                m.assert_called_once_with('AAAA3')

    def test_verbo_desconhecido_continua_erro(self):
        r = self.runner.invoke(app, ['acao', 'AAAA3', 'xyz', '-f', 'json'])
        assert r.exit_code == 2
        assert 'xyz' in r.output

    def test_resultados_cvm(self):
        df = pd.DataFrame([['PETR4', '2024-12-31', '3.01', 'Receita', 1.0]], columns=cvm.COLUNAS)
        with mock.patch('finbr.cvm.demonstracao', return_value=df) as m:
            r = self.runner.invoke(
                app,
                [
                    'acao',
                    'petr4',
                    'resultados',
                    '--periodo',
                    'trimestral',
                    '--individual',
                    '-f',
                    'csv',
                ],
            )
        assert r.exit_code == 0, r.output
        assert m.call_args.args == ('PETR4', 'resultados', 'trimestral', None, None)
        assert m.call_args.kwargs == {'consolidado': False, 'completo': False}
        assert r.output.splitlines()[0] == 'ticker,data,conta,descricao,valor'

    def test_balanco_vazio_rejeita(self):
        with mock.patch('finbr.cvm.demonstracao', return_value=pd.DataFrame(columns=cvm.COLUNAS)):
            r = self.runner.invoke(app, ['acao', 'PETR4', 'balanco', '--ano-inicio', '2005'])
        assert r.exit_code == 2
        assert 'sem balanço' in r.output

    def test_capital_cvm(self):
        df = pd.DataFrame(
            [['VALE3', '2026-09-30', 10, 0, 10, 1, 0, 1]], columns=cvm.COLUNAS_CAPITAL
        )
        with mock.patch('finbr.cvm.capital', return_value=df) as m:
            r = self.runner.invoke(
                app, ['acao', 'vale3', 'capital', '--ano-inicio', '2026', '-f', 'json']
            )
        assert r.exit_code == 0, r.output
        m.assert_called_once_with('VALE3', 2026, None)
        assert json.loads(r.output)[0]['total'] == 10

    def test_capital_vazio_rejeita(self):
        with mock.patch(
            'finbr.cvm.capital', return_value=pd.DataFrame(columns=cvm.COLUNAS_CAPITAL)
        ):
            r = self.runner.invoke(app, ['acao', 'VALE3', 'capital', '--ano-fim', '2005'])
        assert r.exit_code == 2
        assert 'sem número de ações' in r.output

    def test_documentos_cvm(self):
        linha = [
            'VALE3',
            '2026-12-01',
            '2026-12-01',
            'Fato Relevante',
            '',
            '',
            'X',
            '1',
            'http://x',
        ]
        df = pd.DataFrame([linha], columns=cvm.COLUNAS_DOCUMENTOS)
        args = ['--tipo', 'fato relevante', '--since', '2026-11-01', '--until', '2026-12-15']
        with mock.patch('finbr.cvm.documentos', return_value=df) as m:
            r = self.runner.invoke(app, ['acao', 'vale3', 'documentos', *args, '-f', 'json'])
        assert r.exit_code == 0, r.output
        m.assert_called_once_with(
            'VALE3', datetime.date(2026, 11, 1), datetime.date(2026, 12, 15), 'fato relevante'
        )
        assert json.loads(r.output)[0]['link'] == 'http://x'

    def test_documentos_vazio_e_erro(self):
        vazio = pd.DataFrame(columns=cvm.COLUNAS_DOCUMENTOS)
        with mock.patch('finbr.cvm.documentos', return_value=vazio):
            r = self.runner.invoke(app, ['acao', 'VALE3', 'documentos', '-f', 'json'])
        assert r.exit_code == 0
        assert json.loads(r.output) == []
        with mock.patch('finbr.cvm.documentos', side_effect=ValueError('tipo de documento')):
            r = self.runner.invoke(app, ['acao', 'VALE3', 'documentos', '--tipo', 'xyz'])
        assert r.exit_code == 2
        assert 'tipo de documento' in r.output

    def test_ticker_invalido_vira_erro_de_uso(self):
        erro = ValueError('ticker ZZZZ3 desconhecido')
        casos = {
            'finbr.fundamentus.detalhes': [[], ['info']],
            'finbr.cvm.demonstracao': [['resultados'], ['balanco'], ['fluxo']],
            'finbr.cvm.capital': [['capital']],
        }
        for alvo, comandos in casos.items():
            for comando in comandos:
                with mock.patch(alvo, side_effect=erro):
                    r = self.runner.invoke(app, ['acao', 'ZZZZ3', *comando])
                assert r.exit_code == 2, comando
                assert 'ZZZZ3 desconhecido' in r.output

    def test_sem_dividendos_avisa(self):
        for ticker, dica in (('HGLG11', True), ('ZZZZ3', False)):
            with mock.patch('finbr.fundamentus.proventos', return_value=[]):
                with self.assertLogs('finbr.cli._acao', 'WARNING') as logs:
                    r = self.runner.invoke(app, ['acao', ticker, 'dividendos', '-f', 'json'])
            assert r.exit_code == 0
            assert ('finbr fii HGLG11 proventos' in logs.output[0]) == dica


class TestVariosTickers(unittest.TestCase):
    def _run(self, *args):
        return CliRunner().invoke(app, ['acao', *args])

    def _detalhes(self, falhas: dict | None = None):
        def busca(ticker):
            if falhas and ticker in falhas:
                raise falhas[ticker]
            return {'papel': ticker, 'p_l': 5.0, f'so_{ticker.lower()}': 'x'}

        return mock.patch('finbr.fundamentus.detalhes', side_effect=busca)

    def test_info_e_atalho_devolvem_lista(self):
        for args in (['-f', 'json'], ['info', '-f', 'json']):
            with self._detalhes():
                r = self._run('aaaa3,cccc3', *args)
            assert r.exit_code == 0, r.output
            assert [d['papel'] for d in json.loads(r.stdout)] == ['AAAA3', 'CCCC3']

    def test_info_csv_uma_linha_por_ticker(self):
        with self._detalhes():
            r = self._run('AAAA3,CCCC3', 'info', '-f', 'csv')
        assert r.stdout.splitlines() == [
            'papel,p_l,so_aaaa3,so_cccc3',
            'AAAA3,5.0,x,',
            'CCCC3,5.0,,x',
        ]

    def test_info_parquet_com_campo_ausente(self):
        respostas = {
            'AAAA3': {'papel': 'AAAA3', 'p_ebit': 4.0},
            'BBBB3': {'papel': 'BBBB3', 'p_ebit': '-'},
        }
        for tickers, esperado in (('AAAA3', [4.0]), ('BBBB3,AAAA3', [None, 4.0])):
            with (
                tempfile.TemporaryDirectory() as pasta,
                mock.patch('finbr.fundamentus.detalhes', side_effect=respostas.get),
            ):
                arquivo = Path(pasta) / 'x.parquet'
                r = self._run(tickers, 'info', '-o', str(arquivo))
                assert r.exit_code == 0, r.output
                assert pl.read_parquet(arquivo)['p_ebit'].to_list() == esperado

    def test_info_tabela_em_blocos(self):
        with self._detalhes(), mock.patch('finbr.cli._acao.console', mock.Mock(width=62)):
            r = self._run('AAAA3,CCCC3,DDDD3', '-f', 'table')
        assert r.exit_code == 0, r.output
        assert r.stdout.count('campo') == 2
        assert 'AAAA3 ┃ CCCC3' in r.stdout

    def test_ticker_invalido_nao_derruba_os_demais(self):
        with self._detalhes({'ZZZZ3': ValueError('ZZZZ3 não encontrado')}):
            r = self._run('AAAA3,ZZZZ3,CCCC3', '-f', 'json')
        assert r.exit_code == 1
        assert [d['papel'] for d in json.loads(r.stdout)] == ['AAAA3', 'CCCC3']
        assert '2 de 3 tickers obtidos; a saída está incompleta' in r.stderr
        assert 'falharam (1): ZZZZ3' in r.stderr
        assert 'ZZZZ3 não encontrado' in r.stderr

    def test_erro_inesperado_em_um_ticker_e_relatado(self):
        with self._detalhes({'CCCC3': AttributeError('layout')}):
            r = self._run('AAAA3,CCCC3', '-f', 'json')
        assert r.exit_code == 1
        assert len(json.loads(r.stdout)) == 1
        assert 'CCCC3: AttributeError: layout' in r.stderr

    def test_limite_para_e_lista_os_que_faltam(self):
        with self._detalhes({'CCCC3': LimiteDeRequisicoes('limite de requisições')}) as m:
            r = self._run('AAAA3,CCCC3,DDDD3', '-f', 'json')
        assert r.exit_code == 1
        assert m.call_count == 2
        assert [d['papel'] for d in json.loads(r.stdout)] == ['AAAA3']
        assert 'busca interrompida em CCCC3: limite de requisições' in r.stderr
        assert 'faltam (2): CCCC3,DDDD3' in r.stderr
        assert 'lotes menores' in r.stderr

    def test_limite_sem_nada_obtido(self):
        erro = LimiteDeRequisicoes('limite de requisições')
        for tickers, lotes in (('AAAA3', False), ('AAAA3,CCCC3', True)):
            with self._detalhes({'AAAA3': erro}):
                r = self._run(tickers, '-f', 'json')
            assert r.exit_code == 1
            assert r.stdout == ''
            assert 'espere cerca de 1 minuto' in r.stderr
            assert ('lotes menores' in r.stderr) == lotes

    def test_falha_de_rede_nao_vira_limite(self):
        with self._detalhes({'CCCC3': requests.ConnectionError('sem rede')}):
            r = self._run('AAAA3,CCCC3', '-f', 'json')
        assert r.exit_code == 1
        assert 'sem rede' in r.stderr and 'faltam (1): CCCC3' in r.stderr
        assert 'lotes menores' not in r.stderr

    def test_todos_invalidos(self):
        with self._detalhes({t: ValueError(f'{t} ruim') for t in ('AAAA3', 'CCCC3')}):
            r = self._run('AAAA3,CCCC3', '-f', 'json')
        assert r.exit_code == 2
        assert r.stdout == ''
        assert 'AAAA3 ruim' in r.stderr and 'CCCC3 ruim' in r.stderr

    def test_mesmo_motivo_aparece_uma_vez(self):
        erro = ValueError('tipo de documento inválido')
        with mock.patch('finbr.cvm.documentos', side_effect=erro):
            r = self._run('AAAA3,CCCC3', 'documentos', '--tipo', 'xyz')
        assert r.exit_code == 2
        assert r.stderr.count('tipo de documento inválido') == 1

    def test_listas_ganham_coluna_ticker(self):
        alvos = {
            'dividendos': 'proventos',
            'trimestrais': 'resultados_trimestrais',
            'apresentacoes': 'apresentacoes',
        }
        for verbo, funcao in alvos.items():
            with mock.patch(f'finbr.fundamentus.{funcao}', return_value=[{'data': '2026-01-02'}]):
                varios = self._run('AAAA3,CCCC3', verbo, '-f', 'json')
                um = self._run('AAAA3', verbo, '-f', 'json')
            assert json.loads(varios.stdout) == [
                {'ticker': 'AAAA3', 'data': '2026-01-02'},
                {'ticker': 'CCCC3', 'data': '2026-01-02'},
            ]
            assert json.loads(um.stdout) == [{'data': '2026-01-02'}]

    def test_cvm_empilha(self):
        alvos = {
            'resultados': ('demonstracao', cvm.COLUNAS),
            'balanco': ('demonstracao', cvm.COLUNAS),
            'fluxo': ('demonstracao', cvm.COLUNAS),
            'capital': ('capital', cvm.COLUNAS_CAPITAL),
            'documentos': ('documentos', cvm.COLUNAS_DOCUMENTOS),
        }
        for verbo, (funcao, colunas) in alvos.items():

            def busca(ticker, *args, **kwargs):
                return pd.DataFrame([[ticker] + ['1'] * (len(colunas) - 1)], columns=colunas)

            with mock.patch(f'finbr.cvm.{funcao}', side_effect=busca):
                r = self._run('AAAA3,CCCC3', verbo, '-f', 'json')
            assert r.exit_code == 0, r.output
            assert [d['ticker'] for d in json.loads(r.stdout)] == ['AAAA3', 'CCCC3'], verbo
