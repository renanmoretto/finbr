import datetime
import io
import os
import re
import unittest
import zipfile
from unittest import mock

import pandas as pd
import requests

from finbr import fundo

FEEDER = '11.111.111/0001-11'
MASTER = '22.222.222/0001-22'
COM_SUBCLASSES = '33.333.333/0001-33'
FII = '44.444.444/0001-44'
CAIXA = '55.555.555/0001-55'

_FUNDOS = """ID_Registro_Fundo;CNPJ_Fundo;Tipo_Fundo;Denominacao_Social;Situacao;Data_Constituicao;Data_Registro;Administrador;Gestor
1;11111111000111;FIF;ALFA AÇÕES FIC;Em Funcionamento Normal;1993-08-03;1993-08-03;ADM SA;GESTORA LTDA
2;22222222000122;FIF;ALFA AÇÕES MASTER;Em Funcionamento Normal;2020-01-02;2020-01-02;ADM SA;GESTORA LTDA
3;99999999000199;FIF;BETA GUARDA-CHUVA;Em Funcionamento Normal;2015-01-02;2015-01-02;ADM SA;OUTRA LTDA
4;44444444000144;FII;GAMA LOGÍSTICA;Em Funcionamento Normal;2015-01-02;2015-01-02;ADM SA;OUTRA LTDA
5;55555555000155;FIF;CAIXA SIMPLES;Em Funcionamento Normal;2015-01-02;2015-01-02;ADM SA;OUTRA LTDA
6;66666666000166;FI;FUNDO ENCERRADO;Cancelado;2001-01-02;2001-01-02;ADM SA;OUTRA LTDA
"""
_CLASSES = """ID_Registro_Fundo;ID_Registro_Classe;CNPJ_Classe;Data_Registro;Tipo_Classe;Denominacao_Social;Situacao;Classificacao;Classificacao_Anbima;Publico_Alvo;Forma_Condominio;Exclusivo;Patrimonio_Liquido;Data_Patrimonio_Liquido
1;10;11111111000111;2024-01-01;Classes de Cotas de Fundos FIF;NOME ANTIGO;Em Funcionamento Normal;Ações;Ações Livre;Qualificado;Aberto;N;1;2024-01-01
1;11;11111111000111;2025-05-02;Classes de Cotas de Fundos FIF;ALFA AÇÕES FIC;Em Funcionamento Normal;Ações;Ações Livre;Qualificado;Aberto;N;1000.5;2026-12-22
2;12;22222222000122;2025-05-02;Classes de Cotas de Fundos FIF;ALFA  AÇÕES MASTER ;Em Funcionamento Normal;Ações;Ações Livre;Profissional;Aberto;N;5000;2026-12-22
3;13;33333333000133;2025-05-02;Classes de Cotas de Fundos FIF;BETA RENDA FIXA;Em Funcionamento Normal;Renda Fixa;;;;;3000;2026-12-22
4;14;44444444000144;2025-05-02;Classes de Cotas de Fundos FII;GAMA LOGÍSTICA;Em Funcionamento Normal;;;;;;9000;2026-12-22
5;15;55555555000155;2025-05-02;Classes de Cotas de Fundos FIF;CAIXA SIMPLES;Em Funcionamento Normal;Renda Fixa;;;;;;
"""
_SUBCLASSES = """ID_Registro_Classe;ID_Subclasse;Denominacao_Social
13;SUBA1;BETA SUBCLASSE VAREJO
13;SUBB2;BETA SUBCLASSE INSTITUCIONAL
"""
_CAB_DIARIO = 'TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;ID_SUBCLASSE;DT_COMPTC;VL_TOTAL;VL_QUOTA;VL_PATRIM_LIQ;CAPTC_DIA;RESG_DIA;NR_COTST'


def _zip(**arquivos):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for nome, texto in arquivos.items():
            z.writestr(f'{nome}.csv', texto.encode('latin-1'))
    return buffer.getvalue()


def _dia(cnpj, data, cota, patrimonio=100, subclasse='', captacao=0, cotistas=5):
    return f'CLASSES - FIF;{cnpj};{subclasse};{data};0;{cota};{patrimonio};{captacao};0;{cotistas}'


def _diario(mes, *linhas):
    anomes = mes.replace('-', '')
    nome = f'inf_diario_fi_{anomes}'
    return {f'{nome}.zip': _zip(**{nome: '\n'.join([_CAB_DIARIO, *linhas]) + '\n'})}


def _cda(mes, patrimonios, fundos=(), acoes=(), outros=(), ocultos=()):
    anomes = mes.replace('-', '')
    fim = f'{mes}-28'
    cab = 'TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;DENOM_SOCIAL;DT_COMPTC;TP_APLIC'
    comum = f'{cab};TP_ATIVO;QT_POS_FINAL;VL_MERC_POS_FINAL'
    blocos = {
        f'cda_fi_PL_{anomes}': 'TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;DENOM_SOCIAL;DT_COMPTC;VL_PATRIM_LIQ\n'
        + ''.join(f'F;{c};X;{fim};{v}\n' for c, v in patrimonios.items()),
        f'cda_fi_BLC_2_{anomes}': f'{comum};CNPJ_FUNDO_CLASSE_COTA;ID_SUBCLASSE;NM_FUNDO_CLASSE_SUBCLASSE_COTA\n'
        + ''.join(
            f'F;{c};X;{fim};Cotas de Fundos;Fundo de Investimento;{q};{v};{alvo};;FUNDO {alvo}\n'
            for c, alvo, q, v in fundos
        ),
        f'cda_fi_BLC_4_{anomes}': f'{comum};CD_ATIVO;DS_ATIVO;CD_ISIN;DT_FIM_VIGENCIA\n'
        + ''.join(
            f'F;{c};X;{fim};{tipo};Ação ordinária;{q};{v};{papel};{papel}        ON      NM;BR;2026-12-18\n'
            for c, tipo, papel, q, v in acoes
        ),
        f'cda_fi_BLC_8_{anomes}': f'{comum};DS_ATIVO;EMISSOR\n'
        + ''.join(f'F;{c};X;{fim};{tipo};Outros;;{v};{tipo};\n' for c, tipo, v in outros),
        f'cda_fie_{anomes}': 'lixo\n',
    }
    if ocultos:
        blocos[f'cda_fi_CONFID_{anomes}'] = f'{cab};VL_MERC_POS_FINAL;DT_CONFID_APLIC\n' + ''.join(
            f'F;{c};X;{fim};{tipo};{v};{ate}\n' for c, tipo, v, ate in ocultos
        )
    return {f'cda_fi_{anomes}.zip': _zip(**blocos)}


_CDI = pd.Series(0.001, index=pd.bdate_range('2025-01-01', '2026-12-31'), name=12)


class TestFundo(unittest.TestCase):
    def setUp(self):
        self.arquivos = {
            'registro_fundo_classe.zip': _zip(
                registro_fundo=_FUNDOS, registro_classe=_CLASSES, registro_subclasse=_SUBCLASSES
            )
        }
        self.baixados = []
        self.cdi = mock.Mock(
            side_effect=lambda _, de, ate: _CDI[(_CDI.index.date >= de) & (_CDI.index.date < ate)]
        )
        for alvo, novo in {
            'finbr.fundo._cvm._download': self._download,
            'finbr.fundo._cvm.hoje': lambda: datetime.date(2026, 12, 25),
            'finbr.correcao.taxas': self.cdi,
        }.items():
            patch = mock.patch(alvo, novo)
            patch.start()
            self.addCleanup(patch.stop)
        ambiente = mock.patch.dict(os.environ, {'FINBR_NO_CACHE': '1'})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def _download(self, url):
        nome = url.rsplit('/', 1)[1]
        self.baixados.append(nome)
        if nome not in self.arquivos:
            raise FileNotFoundError(url)
        return self.arquivos[nome]


class TestBusca(TestFundo):
    def test_busca_sem_acento_ordena_por_patrimonio(self):
        df = fundo.buscar('acoes alfa')
        assert list(df.columns) == fundo.COLUNAS_BUSCA
        assert df['cnpj'].tolist() == [MASTER, FEEDER]
        assert df['patrimonio'].tolist() == [5000.0, 1000.5]
        assert df['nome'][0] == 'ALFA AÇÕES MASTER'
        assert fundo.buscar('gama').empty

    def test_cnpj_com_e_sem_pontuacao_usa_o_registro_mais_novo(self):
        for texto in (FEEDER, '11111111000111', ' 11111111000111 '):
            dados = fundo.fundo(texto)
            assert dados['nome'] == 'ALFA AÇÕES FIC'
            assert dados['inicio'] == '1993-08-03'
            assert dados['gestor'] == 'GESTORA LTDA'

    def test_cnpj_do_fundo_leva_a_classe(self):
        assert fundo.fundo('99.999.999/0001-99')['cnpj'] == COM_SUBCLASSES

    def test_nome_unico_e_nome_exato(self):
        assert fundo.fundo('alfa master')['cnpj'] == MASTER
        assert fundo.fundo('alfa acoes fic')['cnpj'] == FEEDER

    def test_nome_ambiguo_lista_os_fundos(self):
        with self.assertRaises(ValueError) as erro:
            fundo.fundo('alfa')
        texto = str(erro.exception)
        assert texto.startswith("2 fundos para 'alfa'")
        assert MASTER in texto and FEEDER in texto

    def test_lista_de_ambiguos_tem_limite(self):
        with mock.patch('finbr.fundo._MAX_OPCOES', 1):
            with self.assertRaisesRegex(ValueError, 'e mais 1: veja `finbr fundo buscar`'):
                fundo.fundo('alfa')

    def test_erros(self):
        for texto, mensagem in {
            FII: 'finbr fii',
            'gama': 'finbr fii',
            'HGLG11': 'use `finbr fii HGLG11`',
            '1234': 'CNPJ inválido',
            '77.777.777/0001-77': 'não encontrado',
            'nao existe': 'nenhum fundo ativo',
            '--': 'CNPJ inválido',
            '': 'informe o CNPJ',
        }.items():
            with self.subTest(texto), self.assertRaisesRegex(ValueError, re.escape(mensagem)):
                fundo.fundo(texto)

    def test_fundo_cancelado_avisa(self):
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            dados = fundo.fundo('66666666000166')
        assert dados['situacao'] == 'Cancelado'
        assert dados['classificacao'] is None
        assert 'Cancelado' in logs.output[0]


class TestCotas(TestFundo):
    def _historico(self):
        for mes, linhas in {
            '2025-12': [_dia(FEEDER, '2025-12-23', 80), _dia(FEEDER, '2025-12-31', 100)],
            '2026-11': [_dia(FEEDER, '2026-11-27', 109), _dia(FEEDER, '2026-11-30', 110)],
            '2026-12': [
                _dia(FEEDER, '2026-12-01', 0),
                _dia(MASTER, '2026-12-22', 7),
                _dia(FEEDER, '2026-12-22', 119, captacao=10),
                _dia(FEEDER, '2026-12-23', 121, patrimonio=1200.5, cotistas=9),
            ],
        }.items():
            self.arquivos.update(_diario(mes, *linhas))

    def test_info_calcula_retornos(self):
        self._historico()
        dados = fundo.info(FEEDER)
        assert dados['data'] == '2026-12-23'
        assert dados['cota'] == 121 and dados['cotistas'] == 9 and dados['patrimonio'] == 1200.5
        assert dados['retorno_mes'] == 0.1
        assert dados['retorno_ano'] == 0.21
        assert dados['retorno_12m'] == round(121 / 80 - 1, 6)
        dias = len(pd.bdate_range('2026-11-30', '2026-12-22'))
        assert dados['cdi_mes'] == round(1.001**dias - 1, 6)

    def test_info_sem_cdi_nao_quebra(self):
        self._historico()
        self.cdi.side_effect = requests.ConnectionError('fora do ar')
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            dados = fundo.info(FEEDER)
        assert dados['retorno_mes'] == 0.1 and dados['cdi_mes'] is None
        assert 'sem CDI' in logs.output[0]

    def test_info_sem_informe_usa_o_cadastro(self):
        with self.assertLogs('finbr.fundo', 'WARNING'):
            dados = fundo.info(FEEDER)
        assert dados['patrimonio'] == 1000.5
        assert dados['data'] == '2026-12-22'
        assert dados['cota'] is None

    def test_fundo_novo_fica_sem_retorno_anterior(self):
        self.arquivos.update(
            _diario('2026-12', _dia(FEEDER, '2026-12-22', 1), _dia(FEEDER, '2026-12-23', 1.1))
        )
        dados = fundo.info(FEEDER)
        assert dados['cota'] == 1.1
        assert dados['retorno_mes'] is None and dados['retorno_12m'] is None

    def test_cotas_filtra_periodo(self):
        self._historico()
        df = fundo.cotas(FEEDER, '2026-11-30', '2026-12-22')
        assert list(df.columns) == fundo.COLUNAS_COTAS
        assert df['data'].tolist() == ['2026-11-30', '2026-12-01', '2026-12-22']
        assert df['captacao'].tolist() == [0, 0, 10]
        with self.assertRaisesRegex(ValueError, 'depois do fim'):
            fundo.cotas(FEEDER, '2026-12-22', '2026-12-01')

    def test_arquivo_anual_e_colunas_antigas(self):
        antigo = (
            'CNPJ_FUNDO;DT_COMPTC;VL_TOTAL;VL_QUOTA;VL_PATRIM_LIQ;CAPTC_DIA;RESG_DIA;NR_COTST\n'
            f'{FEEDER};2005-03-01;0;2.5;50;0;0;3\n'
        )
        self.arquivos['inf_diario_fi_2005.zip'] = _zip(
            inf_diario_fi_200503=antigo, inf_diario_fi_200504=antigo.replace('-03-', '-04-')
        )
        df = fundo.cotas(FEEDER, '2005-03-01', '2005-04-30')
        assert df['cota'].tolist() == [2.5, 2.5]
        assert self.baixados.count('inf_diario_fi_2005.zip') == 1

    def test_muitos_arquivos_avisa_o_tamanho(self):
        with self.assertLogs('finbr.fundo._cvm', 'WARNING') as logs:
            fundo.cotas(FEEDER, '2026-01-01', '2026-12-25')
        assert '12 arquivos da CVM (~120 MB)' in logs.output[0]

    def test_rentabilidade_mensal(self):
        self._historico()
        df = fundo.rentabilidade(FEEDER, '2026-12-10')
        assert list(df.columns) == fundo.COLUNAS_RENTABILIDADE
        assert df['data'].tolist() == ['2026-12-23']
        assert df['retorno'].tolist() == [0.1]
        self.arquivos.update(
            _diario('2026-10', _dia(FEEDER, '2026-10-05', 88), _dia(FEEDER, '2026-10-30', 100))
        )
        df = fundo.rentabilidade(FEEDER, '2026-10-01')
        assert df['retorno'].tolist() == [round(100 / 88 - 1, 6), 0.1, 0.1]
        assert df['acumulado'].iloc[-1] == round(121 / 88 - 1, 6)
        dias = len(pd.bdate_range('2026-10-05', '2026-12-22'))
        self.assertAlmostEqual(df['cdi_acumulado'].iloc[-1], 1.001**dias - 1, places=6)

    def test_rentabilidade_sem_dados(self):
        df = fundo.rentabilidade(FEEDER, '2026-12-01')
        assert df.empty and list(df.columns) == fundo.COLUNAS_RENTABILIDADE

    def test_avisa_salto_e_informe_repetido(self):
        dias = [f'2026-12-{d}' for d in (17, 18, 21, 22, 23)]
        self.arquivos.update(
            _diario(
                '2026-12',
                _dia(FEEDER, '2026-12-16', 100),
                *(_dia(FEEDER, d, 10, captacao=3) for d in dias),
            )
        )
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            fundo.rentabilidade(FEEDER, '2026-12-01')
        texto = '\n'.join(logs.output)
        assert 'multiplicada por 0.1 em 2026-12-17' in texto
        assert 'há 5 dias úteis, desde 2026-12-17' in texto


class TestSubclasses(TestFundo):
    def _dois_meses(self, primeira=10.01):
        self.arquivos.update(
            _diario('2026-11', _dia(COM_SUBCLASSES, '2026-11-30', 10, patrimonio=300))
        )
        self.arquivos.update(
            _diario(
                '2026-12',
                _dia(COM_SUBCLASSES, '2026-12-01', primeira, 100, 'SUBA1'),
                _dia(COM_SUBCLASSES, '2026-12-01', 20, 200, 'SUBB2'),
                _dia(COM_SUBCLASSES, '2026-12-23', 11, 110, 'SUBA1', cotistas=1),
                _dia(COM_SUBCLASSES, '2026-12-23', 21, 210, 'SUBB2', cotistas=2),
            )
        )

    def test_info_soma_e_lista_as_subclasses(self):
        self._dois_meses()
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            dados = fundo.info(COM_SUBCLASSES)
        assert dados['patrimonio'] == 320 and dados['cotistas'] == 3
        assert dados['cota'] is None and dados['retorno_mes'] is None
        assert 'SUBA1  BETA SUBCLASSE VAREJO' in logs.output[0]

    def test_subclasse_por_id_e_nome_emenda_a_classe(self):
        self._dois_meses()
        for pedida in ('SUBA1', 'suba1', 'varejo'):
            dados = fundo.info(COM_SUBCLASSES, pedida)
            assert dados['cota'] == 11 and dados['patrimonio'] == 110
            assert dados['retorno_mes'] == 0.1
        assert fundo.rentabilidade(COM_SUBCLASSES, '2026-12-01', None, 'SUBA1')[
            'retorno'
        ].tolist() == [0.1]

    def test_subclasse_que_nao_continua_a_classe(self):
        self._dois_meses()
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            dados = fundo.info(COM_SUBCLASSES, 'SUBB2')
        assert dados['retorno_mes'] is None
        assert 'sem continuar a cota' in logs.output[0]

    def test_emenda_com_variacao_grande_avisa(self):
        self._dois_meses(primeira=10.2)
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            assert fundo.info(COM_SUBCLASSES, 'SUBA1')['retorno_mes'] == 0.1
        assert 'variação de 2.00%' in logs.output[0]

    def test_escolha_invalida(self):
        self._dois_meses()
        with self.assertRaisesRegex(ValueError, 'escolha com --subclasse'):
            fundo.rentabilidade(COM_SUBCLASSES, '2026-12-01')
        with self.assertRaisesRegex(ValueError, '2 subclasses para'):
            fundo.info(COM_SUBCLASSES, 'beta')
        self.arquivos.update(_diario('2026-12', _dia(FEEDER, '2026-12-23', 1)))
        with self.assertRaisesRegex(ValueError, 'não tem subclasses'):
            fundo.info(FEEDER, 'x')

    def test_cotas_traz_todas_ou_uma(self):
        self._dois_meses()
        assert len(fundo.cotas(COM_SUBCLASSES, '2026-12-01')) == 4
        uma = fundo.cotas(COM_SUBCLASSES, '2026-12-01', subclasse='institucional')
        assert uma['cota'].tolist() == [20, 21]


class TestCarteira(TestFundo):
    def _maio(self, mes='2026-05'):
        return _cda(
            mes,
            {FEEDER: 1000, MASTER: 5000, CAIXA: 100},
            fundos=[
                (FEEDER, MASTER, 10, 990),
                (FEEDER, CAIXA, 1, 20),
                (MASTER, CAIXA, 5, 50),
                (CAIXA, MASTER, 0, 0),
            ],
            acoes=[
                (MASTER, 'Ações', 'ENEV3', 100, 5000),
                (
                    MASTER,
                    'Obrigações por ações e outros TVM recebidos em empréstimo',
                    'ITUB4',
                    9,
                    50,
                ),
            ],
            outros=[(FEEDER, 'Valores a pagar', 10), (CAIXA, 'Disponibilidades', 100)],
        )

    def test_carteira_com_passivo_negativo(self):
        self.arquivos.update(self._maio('2026-11'))
        with (
            self.assertNoLogs('finbr.fundo', 'WARNING')
            if hasattr(self, 'assertNoLogs')
            else mock.MagicMock()
        ):
            df = fundo.carteira(FEEDER)
        assert list(df.columns) == fundo.COLUNAS_CARTEIRA
        assert df['valor'].tolist() == [990, 20, -10]
        assert df['percentual'].tolist() == [0.99, 0.02, -0.01]
        assert df['codigo'].tolist()[:2] == [MASTER, CAIXA]
        assert set(df['data']) == {'2026-11-30'}

    def test_nomes_sem_espacos_repetidos(self):
        self.arquivos.update(self._maio('2026-11'))
        assert fundo.carteira(MASTER)['descricao'][0] == 'ENEV3 ON NM'

    def test_vencimento_so_onde_o_papel_vence(self):
        self.arquivos.update(
            _cda(
                '2026-11',
                {MASTER: 100},
                acoes=[
                    (MASTER, 'Ações', 'ENEV3', 1, 60),
                    (MASTER, 'Opções - Posições titulares', 'ENEVL16', 1, 40),
                ],
            )
        )
        df = fundo.carteira(MASTER)
        assert df['codigo'].tolist() == ['ENEV3', 'ENEVL16']
        assert pd.isna(df['vencimento'][0]) and df['vencimento'][1] == '2026-12-18'

    def test_abrir_troca_fundos_pelas_posicoes_deles(self):
        self.arquivos.update(self._maio('2026-11'))
        df = fundo.carteira(FEEDER, abrir=True).set_index('descricao')
        assert df.loc['ENEV3 ON NM', 'valor'] == 990
        self.assertAlmostEqual(df.loc['ENEV3 ON NM', 'quantidade'], 19.8)
        self.assertAlmostEqual(df.loc['ITUB4 ON NM', 'valor'], -9.9)
        self.assertAlmostEqual(df.loc['Disponibilidades', 'valor'], 20 + 9.9)
        assert pd.isna(df.loc['Disponibilidades', 'quantidade'])
        assert df['valor'].sum() == 1000

    def _ocultas(self):
        self.arquivos.update(self._maio())
        for mes, ate in {'2026-10': '2027-04-29', '2026-11': '2027-05-29'}.items():
            self.arquivos.update(
                _cda(mes, {FEEDER: 1000}, ocultos=[(FEEDER, 'Cotas de Fundos', 1000, ate)])
            )

    def test_oculta_vai_direto_ao_mes_aberto(self):
        self._ocultas()
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            df = fundo.carteira(FEEDER)
        assert set(df['data']) == {'2026-05-31'}
        assert 'a carteira de 2026-11 fica oculta até 2027-05-29' in logs.output[0]
        assert [n for n in self.baixados if n.startswith('cda')] == [
            'cda_fi_202611.zip',
            'cda_fi_202605.zip',
        ]

    def test_mes_pedido_mostra_a_soma_oculta(self):
        self._ocultas()
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            df = fundo.carteira(FEEDER, '2026-10')
        assert df['descricao'].tolist() == ['oculto até 2027-04-29']
        assert df['valor'].tolist() == [1000]
        assert 'somadas por tipo' in logs.output[0]

    def test_master_oculto_so_importa_ao_abrir(self):
        self.arquivos.update(self._maio())
        self.arquivos.update(
            _cda(
                '2026-11',
                {FEEDER: 1000, MASTER: 5000},
                fundos=[(FEEDER, MASTER, 10, 1000)],
                ocultos=[(MASTER, 'Ações', 5000, '2027-05-29')],
            )
        )
        assert set(fundo.carteira(FEEDER)['data']) == {'2026-11-30'}
        with self.assertLogs('finbr.fundo', 'WARNING'):
            assert set(fundo.carteira(FEEDER, abrir=True)['data']) == {'2026-05-31'}

    def test_sem_carteira(self):
        with self.assertRaisesRegex(ValueError, 'nenhuma carteira recente'):
            fundo.carteira(FEEDER)
        with self.assertRaisesRegex(ValueError, 'sem carteira de 2026-01'):
            fundo.carteira(FEEDER, '2026-01')
        with self.assertRaisesRegex(ValueError, 'mês inválido'):
            fundo.carteira(FEEDER, '2026-13')
        self.arquivos.update(
            _cda('2026-11', {FEEDER: 10}, ocultos=[(FEEDER, 'Ações', 10, '2027-05-29')])
        )
        with self.assertRaisesRegex(ValueError, 'a de 2026-11 abre em 2027-05-29'):
            fundo.carteira(FEEDER)

    def test_soma_que_nao_fecha_avisa(self):
        self.arquivos.update(
            _cda('2026-11', {FEEDER: 1000}, outros=[(FEEDER, 'Disponibilidades', 500)])
        )
        with self.assertLogs('finbr.fundo', 'WARNING') as logs:
            fundo.carteira(FEEDER)
        assert 'somam 50.0% do patrimônio' in logs.output[0]


if __name__ == '__main__':
    unittest.main()
