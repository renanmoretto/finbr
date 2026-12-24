import datetime
import io
import os
import tempfile
import time
import unittest
import zipfile
from unittest import mock

import requests

from finbr import tesouro
from finbr.tesouro import _comum, _direto, _negociacoes

CABECALHO = (
    'Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;'
    'PU Compra Manha;PU Venda Manha;PU Base Manha'
)
PRECOS = '\n'.join(
    [
        CABECALHO,
        'Tesouro Selic;01/03/2029;23/12/2026;0,00;0,07;20569,72;20544,17;20544,17',
        'Tesouro IPCA+;15/05/2035;23/12/2026;7,37;7,49;2658,60;2629,19;2629,19',
        'Tesouro IPCA+;15/05/2035;22/12/2026;7,35;7,47;2660,10;2630,20;2630,20',
        'Tesouro IPCA+ com Juros Semestrais;15/05/2035;23/12/2026;7,33;7,45;4468,24;4427,57;4427,57',
        'Tesouro Educa+;15/12/2030;23/12/2026;6,79;6,91;3382,35;3369,10;3369,10',
        'Tesouro Renda+ Aposentadoria Extra;15/12/2049;23/12/2026;7,24;7,36;2107,00;2078,20;2078,20',
        'Tesouro Prefixado;01/01/2008;27/12/2007;11,00;11,06;0,00;0,00;999,10',
        'Tesouro Prefixado;01/01/2008;26/12/2007;0,00;0,06;0,00;0,00;0,00',
        'Tesouro Prefixado;01/07/2008;27/12/2007;11,50;11,56;950,00;949,50;949,00',
    ]
).encode()


class SemCache(unittest.TestCase):
    def setUp(self):
        cache = mock.patch('finbr._cache.obter', side_effect=lambda chave, ttl, buscar: buscar())
        cache.start()
        self.addCleanup(cache.stop)


class TestDownload(unittest.TestCase):
    def setUp(self):
        dormir = mock.patch('finbr.tesouro._comum.time.sleep')
        self.dormir = dormir.start()
        self.addCleanup(dormir.stop)

    def test_conexao_derrubada_tenta_de_novo(self):
        ok = mock.Mock(content=b'dados')
        respostas = [requests.ConnectionError('reset'), ok]
        with mock.patch('requests.get', side_effect=respostas), self.assertLogs(level='WARNING'):
            assert _comum.baixar('https://exemplo') == b'dados'
        assert self.dormir.call_count == 1

    def test_desiste_depois_das_tentativas(self):
        erro = requests.ConnectionError('reset')
        with mock.patch('requests.get', side_effect=erro) as get, self.assertLogs(level='WARNING'):
            with self.assertRaises(requests.ConnectionError):
                _comum.baixar('https://exemplo')
        assert get.call_count == 3


class TestTesouroDireto(SemCache):
    def setUp(self):
        super().setUp()
        baixar = mock.patch('finbr.tesouro._direto.baixar', return_value=PRECOS)
        self.baixar = baixar.start()
        self.addCleanup(baixar.stop)

    def test_titulos_traz_so_o_ultimo_dia(self):
        df = tesouro.titulos()
        assert set(df['data']) == {'2026-12-23'}
        assert len(df) == 5
        ipca = df[df['titulo'] == 'Tesouro IPCA+'].iloc[0]
        assert ipca['nome'] == 'Tesouro IPCA+ 2035'
        assert ipca['vencimento'] == '2035-05-15'
        assert ipca['taxa_compra'] == 0.0737 and ipca['taxa_venda'] == 0.0749
        assert ipca['pu_compra'] == 2658.60

    def test_taxa_zero_com_preco_e_mantida(self):
        assert tesouro.titulos('selic')['taxa_compra'].tolist() == [0.0]

    def test_nome_de_renda_e_educa_usa_o_inicio_dos_pagamentos(self):
        assert tesouro.titulos('renda+')['nome'].tolist() == [
            'Tesouro Renda+ Aposentadoria Extra 2030'
        ]
        assert tesouro.titulos('educa')['nome'].tolist() == ['Tesouro Educa+ 2026']

    def test_filtros(self):
        assert len(tesouro.titulos('ipca')) == 2
        assert tesouro.titulos('NTN-B')['titulo'].tolist() == ['Tesouro IPCA+ com Juros Semestrais']
        assert tesouro.titulos('ntn-b principal')['titulo'].tolist() == ['Tesouro IPCA+']
        assert len(tesouro.titulos(vencimento=2035)) == 2
        assert len(tesouro.titulos(vencimento='2035-05')) == 2
        assert len(tesouro.titulos(vencimento=datetime.date(2030, 12, 15))) == 1

    def test_filtro_sem_resultado_lista_as_opcoes(self):
        with self.assertRaisesRegex(ValueError, 'Disponíveis: .*Tesouro Selic'):
            tesouro.titulos('debenture')
        with self.assertRaisesRegex(ValueError, 'não encontrado'):
            tesouro.titulos('+')
        with self.assertRaisesRegex(ValueError, '2035-05-15'):
            tesouro.titulos('ipca', 2040)
        with self.assertRaisesRegex(ValueError, 'vencimento inválido'):
            tesouro.titulos(vencimento='15/05/2035')

    def test_historico_prefere_o_nome_exato_e_ordena_por_data(self):
        for nome in ('Tesouro IPCA+', 'ipca+', 'NTN-B Principal'):
            df = tesouro.historico(nome, 2035)
            assert set(df['titulo']) == {'Tesouro IPCA+'}
            assert df['data'].tolist() == ['2026-12-22', '2026-12-23']

    def test_historico_filtra_o_periodo(self):
        dia = datetime.date(2026, 12, 22)
        assert tesouro.historico('ipca+', 2035, data_fim=dia)['taxa_compra'].tolist() == [0.0735]
        assert tesouro.historico('ipca+', 2035, dia, dia)['data'].tolist() == ['2026-12-22']
        with self.assertRaisesRegex(ValueError, 'depois da final'):
            tesouro.historico('ipca+', 2035, dia, datetime.date(2026, 1, 1))
        with self.assertLogs('finbr.tesouro._direto', 'WARNING'):
            assert tesouro.historico('ipca+', 2035, datetime.date(2027, 1, 1)).empty

    def test_historico_ambiguo(self):
        with self.assertRaisesRegex(ValueError, 'ambíguo: .*2008-01-01.*2008-07-01'):
            tesouro.historico('prefixado', 2008)
        with self.assertRaisesRegex(ValueError, 'ambíguo'):
            tesouro.historico('tesouro', 2035)

    def test_preco_zero_vira_vazio(self):
        df = tesouro.historico('LTN', '2008-01')
        sem_nada, so_base = df.iloc[0], df.iloc[1]
        assert sem_nada[['taxa_compra', 'taxa_venda', 'pu_compra', 'pu_base']].isna().all()
        assert so_base['taxa_compra'] == 0.11 and so_base['pu_base'] == 999.10
        assert so_base[['pu_compra', 'pu_venda']].isna().all()

    def test_resposta_inesperada_nao_e_guardada(self):
        self.baixar.return_value = b'<html>manutencao</html>'
        with self.assertRaises(requests.RequestException):
            _direto._baixar_precos()


COLUNAS_BCB = (
    'DATA MOV;SIGLA;CODIGO;CODIGO ISIN;EMISSAO;VENCIMENTO;NUM DE OPER;QUANT NEGOCIADA;'
    'VALOR NEGOCIADO;PU MIN;PU MED;PU MAX;PU LASTRO;VALOR PAR;TAXA MIN;TAXA MED;TAXA MAX'
)
NOVO = f'{COLUNAS_BCB};NUM OPER COM CORRETAGEM;QUANT NEG COM CORRETAGEM'
PU = '990,000000;1000,500000;1010,000000;1000,000000'
DEZEMBRO = [
    NOVO,
    f'22/12/2026;LTN;100000;BRLTN;07/07/2023;01/07/2027;9;100;;{PU};1000,00;12,9;13,5;13,9;1;50',
    f'23/12/2026;LTN;100000;BRLTN;07/07/2023;01/07/2027;44;200;;{PU};1000,00;12,9;13,5708;13,9;0;0',
    f'23/12/2026;NTN-B;760199;BRB1;07/07/2020;15/05/2035;8;10;;{PU};4700,00;;;;0;0',
    f'23/12/2026;NTN-B;760198;BRB2;07/07/2020;15/05/2035;3;10;;{PU};4700,00;;;;0;0',
    f'23/12/2026;NTN-B;760197;BRB3;07/07/2020;15/05/2035;1;10;;{PU};;;;;0;0',
]
JANEIRO_2005 = [
    COLUNAS_BCB,
    f'03/01/2005;NTNB;760199;BRB0;15/07/2000;15/08/2006;2;28;60558,46;{PU};1600,00;;;',
]


def _zip(linhas):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr('NegT.CSV', '\n'.join(linhas).encode('latin1'))
    return buffer.getvalue()


class TestNegociacoes(SemCache):
    def setUp(self):
        super().setUp()
        self.arquivos = {'202612': _zip(DEZEMBRO), '200501': _zip(JANEIRO_2005)}
        baixar = mock.patch('finbr.tesouro._negociacoes.baixar', side_effect=self._baixar)
        self.baixar = baixar.start()
        self.addCleanup(baixar.stop)

    def _baixar(self, url):
        mes = url[-10:-4]
        if mes not in self.arquivos:
            raise requests.HTTPError(response=mock.Mock(status_code=404))
        return self.arquivos[mes]

    def test_ultimo_dia_publicado(self):
        df = tesouro.negociacoes(data_fim=datetime.date(2026, 12, 27))
        assert set(df['data']) == {'2026-12-23'} and len(df) == 4
        ltn = df.iloc[0]
        assert ltn['titulo'] == 'LTN' and ltn['codigo'] == '100000'
        assert ltn['volume'] == 200100.0
        assert ltn['taxa_med'] == 0.135708
        assert df['parte'].tolist() == ['inteiro', 'cupom', 'principal', 'inteiro']

    def test_ultimo_dia_no_arquivo_do_mes_anterior(self):
        df = tesouro.negociacoes('LTN', data_fim=datetime.date(2027, 1, 2))
        assert df['data'].tolist() == ['2026-12-23']

    def test_periodo_e_filtros(self):
        inicio, fim = datetime.date(2026, 12, 1), datetime.date(2026, 12, 31)
        assert tesouro.negociacoes('ltn', None, inicio, fim)['data'].nunique() == 2
        assert len(tesouro.negociacoes('NTN-B', 2035, inicio, fim)) == 3
        principal = tesouro.negociacoes('NTN-B Principal', None, inicio, fim)
        assert principal['isin'].tolist() == ['BRB2']
        with self.assertLogs('finbr.tesouro._negociacoes', 'WARNING'):
            assert tesouro.negociacoes('NTN-C', 2031, inicio, fim).empty
        with self.assertRaisesRegex(ValueError, 'Siglas: .*NTN-B'):
            tesouro.negociacoes('ipca', None, inicio, fim)
        with self.assertRaisesRegex(ValueError, 'depois da final'):
            tesouro.negociacoes(data_inicio=fim, data_fim=inicio)

    def test_formato_antigo(self):
        dia = datetime.date(2005, 1, 3)
        df = tesouro.negociacoes('NTN-B', data_inicio=dia, data_fim=dia)
        assert df['titulo'].tolist() == ['NTN-B']
        assert df['volume'].tolist() == [60558.46]
        assert df['operacoes_corretagem'].isna().all()

    def test_periodo_sem_arquivo(self):
        with self.assertRaisesRegex(ValueError, 'sem negociações'):
            tesouro.negociacoes(
                data_inicio=datetime.date(1999, 1, 1), data_fim=datetime.date(1999, 2, 1)
            )
        with self.assertRaisesRegex(ValueError, 'sem negociações'):
            tesouro.negociacoes(data_fim=datetime.date(2010, 1, 1))

    def test_erro_do_servidor_nao_vira_mes_vazio(self):
        erro = requests.HTTPError(response=mock.Mock(status_code=503))
        self.baixar.side_effect = erro
        with self.assertRaises(requests.HTTPError):
            tesouro.negociacoes()

    def test_meses_atravessam_o_ano(self):
        meses = _negociacoes._meses(datetime.date(2025, 11, 30), datetime.date(2026, 2, 1))
        assert meses == [(2025, 11), (2025, 12), (2026, 1), (2026, 2)]


class TestCacheDeNegociacoes(unittest.TestCase):
    def test_mes_baixado_antes_de_fechar_e_baixado_de_novo(self):
        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.dict(os.environ, {'FINBR_CACHE_DIR': pasta, 'FINBR_NO_CACHE': ''}),
            mock.patch(
                'finbr.tesouro._negociacoes.baixar', return_value=_zip(JANEIRO_2005)
            ) as baixar,
        ):
            _negociacoes._mes(2005, 1)
            _negociacoes._mes(2005, 1)
            assert baixar.call_count == 1

            aberto = datetime.datetime(2005, 1, 20).timestamp()
            os.utime(os.path.join(pasta, 'tesouro', 'NegT200501.ZIP'), (aberto, aberto))
            _negociacoes._mes(2005, 1)
            assert baixar.call_count == 2

    def test_mes_corrente_expira_em_horas(self):
        hoje = datetime.date.today()
        assert _negociacoes._ttl(hoje.year, hoje.month) == 3 * 3600
        assert _negociacoes._ttl(2005, 12) > time.time() - datetime.datetime(2006, 2, 1).timestamp()


if __name__ == '__main__':
    unittest.main()
