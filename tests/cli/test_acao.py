import datetime
import json
import unittest
from unittest import mock

import pandas as pd
import typer
from typer.testing import CliRunner

from finbr import cvm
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
        frame[('Close', 'VALE3')] = float('nan')
        with self.assertRaises(typer.BadParameter) as ctx:
            tabela_precos(frame, ['PETR4', 'VALE3'])
        assert 'VALE3' in str(ctx.exception)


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

    def test_varios_sem_verbo_rejeita(self):
        r = self.runner.invoke(app, ['acao', 'AAAA3,CCCC3'])
        assert r.exit_code == 2
        assert 'um ticker' in r.output

    def test_verbo_de_um_ticker_rejeita_varios(self):
        r = self.runner.invoke(app, ['acao', 'AAAA3,CCCC3', 'dividendos'])
        assert r.exit_code == 2
        assert 'um ticker' in r.output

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
