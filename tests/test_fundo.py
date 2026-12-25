import io
import os
import re
import unittest
import zipfile
from unittest import mock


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
2;12;22222222000122;2025-05-02;Classes de Cotas de Fundos FIF;ALFA AÇÕES MASTER;Em Funcionamento Normal;Ações;Ações Livre;Profissional;Aberto;N;5000;2026-12-22
3;13;33333333000133;2025-05-02;Classes de Cotas de Fundos FIF;BETA RENDA FIXA;Em Funcionamento Normal;Renda Fixa;;;;;3000;2026-12-22
4;14;44444444000144;2025-05-02;Classes de Cotas de Fundos FII;GAMA LOGÍSTICA;Em Funcionamento Normal;;;;;;9000;2026-12-22
5;15;55555555000155;2025-05-02;Classes de Cotas de Fundos FIF;CAIXA SIMPLES;Em Funcionamento Normal;Renda Fixa;;;;;;
"""
_SUBCLASSES = """ID_Registro_Classe;ID_Subclasse;Denominacao_Social
13;SUBA1;BETA SUBCLASSE VAREJO
13;SUBB2;BETA SUBCLASSE INSTITUCIONAL
"""


def _zip(**arquivos):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for nome, texto in arquivos.items():
            z.writestr(f'{nome}.csv', texto.encode('latin-1'))
    return buffer.getvalue()


class TestFundo(unittest.TestCase):
    def setUp(self):
        self.arquivos = {
            'registro_fundo_classe.zip': _zip(
                registro_fundo=_FUNDOS, registro_classe=_CLASSES, registro_subclasse=_SUBCLASSES
            )
        }
        self.baixados = []
        for alvo, novo in {
            'finbr.fundo._cvm._download': self._download,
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


if __name__ == '__main__':
    unittest.main()
