# -*- coding: utf-8 -*-
"""
Testes do encerramento dos chamados de cadastro (Planilha 1 e Planilha 2) e do chamado do diretor.
Nenhum teste acessa a SULTS real.

    ..\\.venv\\Scripts\\python -m unittest tests.test_encerramento_cadastro -v
"""
import io
import logging
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import sults_api  # noqa: E402
import abertura_chamados as ac  # noqa: E402

for _h in list(logging.getLogger().handlers):  # não escrever no log diário real
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

SENHA = "Prov#Senha-9x2"
FORMS = {"id_pedido": "38", "chamado": "5001", "nome": "Fulano de Tal Exemplo", "cpf": "10020030088",
         "login": "fulano.exemplo", "email": "fulano.exemplo@franquias.oticasdiniz.com.br", "senha": "",
         "operador": "Equipe TI"}
PLANILHA = FORMS | {"id_pedido": "CH4567-L3", "chamado": "5002", "senha": SENHA}


class ApiFalsa:
    def __init__(self, falhar_em=None):
        self.interacoes, self.concluidos, self.falhar_em = [], [], falhar_em

    def adicionar_interacao(self, ticket_id, html_mensagem, privada, status=None):
        if self.falhar_em == ("interacao", str(ticket_id)):
            raise sults_api.ApiIndisponivel("HTTP 502", 502)
        self.interacoes.append({"chamado": str(ticket_id), "html": html_mensagem, "privada": privada,
                                "status": status})
        return 1

    def concluir(self, ticket_id):
        self.concluidos.append(str(ticket_id))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pasta = Path(self.tmp.name)
        self.patches = [mock.patch.object(ac, "ARQ_ABERTOS", pasta / "chamados_abertos.csv"),
                        mock.patch.object(ac, "ARQ_ORIGEM", pasta / "chamados_origem.csv"),
                        mock.patch.object(ac, "ARQ_UNIDADES", pasta / "unidades_sults.csv"),
                        mock.patch.object(ac, "DIRECAO", "ADMIN_TO_ADMIN")]
        for p in self.patches:
            p.start()
        self.saida = io.StringIO()
        self._redir = redirect_stdout(self.saida)
        self._redir.__enter__()
        self.logs = []
        self._log = mock.patch.object(ac.log, "info", side_effect=lambda *a: self.logs.append(a[0] % a[1:]))
        self._log.start()

    def tearDown(self):
        self._log.stop()
        self._redir.__exit__(None, None, None)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def sem_senha_em_lugar_nenhum(self):
        self.assertNotIn(SENHA, self.saida.getvalue())          # saída para o painel
        self.assertNotIn(SENHA, "\n".join(self.logs))            # log
        for arq in (ac.ARQ_ABERTOS, ac.ARQ_ORIGEM):
            if arq.exists():
                self.assertNotIn(SENHA, arq.read_text(encoding="utf-8-sig"))  # registros


class TestTitulo(unittest.TestCase):
    def test_forms_e_planilha(self):
        self.assertTrue(ac.titulo_do_pedido("38").endswith("· Forms 38"))
        self.assertTrue(ac.titulo_do_pedido("CH4567-L3").endswith("· Chamado 4567 L3"))
        self.assertEqual(ac.origem_do_pedido("CH4567-L3"), ("4567", "3"))
        self.assertEqual(ac.origem_do_pedido("38"), ("", ""))

    def test_mensagem_de_abertura_cita_o_chamado_do_diretor(self):
        html = ac.mensagem_do_pedido({"id_pedido": "CH4567-L3", "nome": "A B", "cpf": "10020030088",
                                      "cnpj": "11222333000181"})
        self.assertIn("chamado nº 4567 (linha 3)", html)


class TestEncerrar(Base):
    def test_forms_conclui_so_o_chamado_do_colaborador(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([FORMS], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual(api.concluidos, ["5001"])
        self.assertEqual([(i["chamado"], i["status"], i["privada"]) for i in api.interacoes],
                         [("5001", "RESOLVED", False)])
        self.assertIn("fulano.exemplo", api.interacoes[0]["html"])
        self.assertEqual(ac.ultimo_registro("38")["situacao"], "concluido")

    def test_planilha_informa_o_diretor_com_senha_so_na_interacao(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([PLANILHA], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual(api.concluidos, ["5002"])  # o chamado do diretor NÃO é concluído aqui
        diretor = [i for i in api.interacoes if i["chamado"] == "4567"]
        self.assertEqual(len(diretor), 1)
        self.assertFalse(diretor[0]["privada"])  # visível ao diretor
        self.assertIn(SENHA, diretor[0]["html"])
        self.assertIn("#5002", diretor[0]["html"])
        self.assertNotIn("10020030088", diretor[0]["html"])  # sem CPF
        self.assertNotIn(SENHA, api.interacoes[0]["html"])  # chamado do colaborador sem senha
        self.assertTrue(ac.diretor_ja_informado("CH4567-L3"))
        self.sem_senha_em_lugar_nenhum()

    def test_repetir_nao_duplica(self):
        ac.encerrar_chamados([PLANILHA], ApiFalsa(), modo_teste=False)
        api = ApiFalsa()
        res = ac.encerrar_chamados([PLANILHA], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual((api.interacoes, api.concluidos), ([], []))

    def test_falha_no_aviso_ao_diretor_permite_nova_tentativa(self):
        res = ac.encerrar_chamados([PLANILHA], ApiFalsa(falhar_em=("interacao", "4567")), modo_teste=False)
        self.assertEqual(res[0]["situacao"], "erro")
        self.assertFalse(ac.diretor_ja_informado("CH4567-L3"))
        api = ApiFalsa()
        ac.encerrar_chamados([PLANILHA], api, modo_teste=False)
        self.assertEqual(api.concluidos, [])  # o do colaborador já estava concluído
        self.assertEqual([i["chamado"] for i in api.interacoes], ["4567"])
        self.sem_senha_em_lugar_nenhum()

    def test_modo_teste_nao_envia_e_mascara_a_senha(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([PLANILHA], api, modo_teste=True)
        self.assertEqual(res[0]["situacao"], "teste")
        self.assertEqual((api.interacoes, api.concluidos), ([], []))
        self.assertIn("••••", res[0]["previa"]["diretor"])
        self.assertFalse(ac.ARQ_ABERTOS.exists())
        self.sem_senha_em_lugar_nenhum()

    def test_validacoes(self):
        res = ac.encerrar_chamados([PLANILHA | {"chamado": "", "senha": "", "login": ""}], ApiFalsa(), False)
        self.assertEqual(res[0]["situacao"], "invalido")
        for trecho in ("login vazio", "sem chamado aberto", "senha provisória vazia"):
            self.assertIn(trecho, res[0]["detalhe"])

    def test_sem_chamado_exige_a_opcao(self):
        res = ac.encerrar_chamados([FORMS | {"chamado": ""}], ApiFalsa(), modo_teste=False)
        self.assertEqual(res[0]["situacao"], "invalido")
        self.assertIn("sem chamado aberto", res[0]["detalhe"])

    def test_cadastro_direto_planilha_informa_o_diretor_sem_concluir_chamado(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([PLANILHA | {"chamado": "", "sem_chamado": "1"}], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertIn("cadastro direto", res[0]["detalhe"])
        self.assertEqual(api.concluidos, [])  # não há chamado do colaborador
        self.assertEqual([i["chamado"] for i in api.interacoes], ["4567"])  # só o aviso ao diretor
        self.assertIn("cadastro direto", api.interacoes[0]["html"])
        self.assertIn(SENHA, api.interacoes[0]["html"])
        self.assertEqual(ac.ultimo_registro("CH4567-L3")["situacao"], "sem_chamado")
        # repetir não duplica o aviso nem o registro
        api2 = ApiFalsa()
        ac.encerrar_chamados([PLANILHA | {"chamado": "", "sem_chamado": "1"}], api2, modo_teste=False)
        self.assertEqual(api2.interacoes, [])
        self.assertEqual(sum(l["situacao"] == "sem_chamado" for l in ac.ler_abertos()), 1)
        self.sem_senha_em_lugar_nenhum()

    def test_sem_publicar_ao_diretor(self):
        api = ApiFalsa()
        item = PLANILHA | {"chamado": "", "sem_chamado": "1", "informar_diretor": "0", "senha": ""}
        res = ac.encerrar_chamados([item], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")  # senha vazia não impede: ela não vai ao diretor
        self.assertIn("não publicado", res[0]["detalhe"])
        self.assertEqual((api.interacoes, api.concluidos), ([], []))
        self.assertFalse(ac.diretor_ja_informado("CH4567-L3"))
        prev = ac.encerrar_chamados([item], ApiFalsa(), modo_teste=True)[0]["previa"]
        self.assertEqual(prev["diretor"], "")

    def test_aviso_publico_ao_diretor_informa_a_situacao(self):
        api = ApiFalsa()
        ac.encerrar_chamados([PLANILHA | {"informar_diretor": "1"}], api, modo_teste=False)
        diretor = [i for i in api.interacoes if i["chamado"] == "4567"][0]
        self.assertEqual((diretor["privada"], diretor["status"]), (False, "IN_PROGRESS"))

    def test_resumo_sem_senhas_publicadas(self):
        html = ac.mensagem_resumo_origem([{"linha": "3", "nome": "A", "resultado": "Cadastrado"}], False)
        self.assertIn("entregues aos colaboradores pela equipe de TI", html)
        self.assertNotIn("interações anteriores", html)

    def test_cadastro_direto_forms_nao_chama_a_sults(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([FORMS | {"chamado": "", "sem_chamado": "1"}], api, modo_teste=False)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual((api.interacoes, api.concluidos), ([], []))

    def test_cadastro_direto_nao_impede_abrir_chamado_depois(self):
        ac.encerrar_chamados([FORMS | {"chamado": "", "sem_chamado": "1"}], ApiFalsa(), modo_teste=False)

        class Cria:
            criados = []

            def listar_chamados(self, **f):
                return []

            def criar_chamado(self, **k):
                self.criados.append(k)
                return 7000

        with mock.patch.object(ac, "ler_unidades", return_value={}):
            r = ac.abrir_chamados([{"id_pedido": "38", "nome": "Fulano de Tal", "cpf": "10020030088",
                                    "cnpj": "11222333000181"}], Cria(), modo_teste=False)
        self.assertEqual(r[0]["situacao"], "aberto")

    def test_resumo_conta_cadastro_direto(self):
        html = ac.mensagem_resumo_origem([{"linha": "3", "nome": "A", "resultado": "Cadastrado", "login": "a.b",
                                           "chamado": ""}])
        self.assertIn("1 de 1", html)

    def test_chamado_concluido_conta_como_ja_aberto_na_abertura(self):
        ac.encerrar_chamados([FORMS], ApiFalsa(), modo_teste=False)

        class SemCriar:
            def listar_chamados(self, **f):
                return []

            def criar_chamado(self, **k):
                raise AssertionError("não deveria criar")

        with mock.patch.object(ac, "ler_unidades", return_value={}):
            r = ac.abrir_chamados([{"id_pedido": "38", "nome": "Fulano de Tal", "cpf": "10020030088",
                                    "cnpj": "11222333000181"}], SemCriar(), modo_teste=False)
        self.assertEqual(r[0]["situacao"], "ja_aberto")


class TestConcluirOrigem(Base):
    LINHAS = [{"chamado_origem": "4567", "linha": "3", "nome": "Fulano", "resultado": "Cadastrado",
               "login": "fulano.exemplo", "chamado": "5002"},
              {"chamado_origem": "4567", "linha": "4", "nome": "Beltrano <b>", "resultado": "Recusado: CPF inválido",
               "login": "", "chamado": ""}]

    def test_resumo_e_conclusao(self):
        api = ApiFalsa()
        r = ac.concluir_origem("4567", self.LINHAS, api, modo_teste=False)
        self.assertEqual(r["situacao"], "concluido")
        self.assertEqual(api.concluidos, ["4567"])
        html = api.interacoes[0]["html"]
        self.assertIn("1 de 2", html)
        self.assertIn("&lt;B&gt;", html)  # texto escapado
        self.assertTrue(ac.origem_concluida("4567"))
        api2 = ApiFalsa()
        self.assertEqual(ac.concluir_origem("4567", self.LINHAS, api2, False)["situacao"], "ja_concluido")
        self.assertEqual(api2.interacoes, [])

    def test_modo_teste(self):
        api = ApiFalsa()
        r = ac.concluir_origem("4567", self.LINHAS, api, modo_teste=True)
        self.assertEqual(r["situacao"], "teste")
        self.assertEqual(api.interacoes, [])
        self.assertFalse(ac.origem_concluida("4567"))

    def test_falha_nao_marca_como_concluido(self):
        r = ac.concluir_origem("4567", self.LINHAS, ApiFalsa(falhar_em=("interacao", "4567")), modo_teste=False)
        self.assertEqual(r["situacao"], "erro")
        self.assertFalse(ac.origem_concluida("4567"))


if __name__ == "__main__":
    unittest.main()
