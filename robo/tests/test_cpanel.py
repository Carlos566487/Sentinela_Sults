# -*- coding: utf-8 -*-
"""
Testes do cliente do cPanel e da criação de e-mail no encerramento do cadastro. Nenhum teste acessa o cPanel real.

    ..\\.venv\\Scripts\\python -m unittest tests.test_cpanel -v
"""
import io
import logging
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import requests

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import cpanel_api  # noqa: E402
import abertura_chamados as ac  # noqa: E402

for _h in list(logging.getLogger().handlers):
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

TOKEN = "TOKEN-CPANEL-NAO-PODE-VAZAR"
SENHA = "Prov#Senha-9x2K"
DOM = "franquias.oticasdiniz.com.br"


class Resp:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo

    def json(self):
        if isinstance(self._corpo, Exception):
            raise self._corpo
        return self._corpo


class Sessao:
    def __init__(self, respostas):
        self.headers, self.respostas, self.chamadas = {}, list(respostas), []

    def request(self, metodo, url, params=None, data=None, timeout=None):
        self.chamadas.append({"metodo": metodo, "url": url, "params": params, "data": data})
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def ok(data=None):
    return Resp(200, {"status": 1, "data": data, "errors": None})


def lista(*logins):
    return ok([{"email": f"{l}@{DOM}"} for l in logins] + [{"email": "franquiasoticas"}])


def cliente(respostas):
    s = Sessao(respostas)
    return cpanel_api.CpanelAPI("https://cpanel.exemplo:2083/", "franquiasoticas", TOKEN, DOM, sessao=s,
                                dormir=lambda x: None), s


class TestCliente(unittest.TestCase):
    def test_autenticacao_e_token_fora_do_repr(self):
        cp, s = cliente([lista("ana.souza")])
        self.assertEqual(s.headers["Authorization"], f"cpanel franquiasoticas:{TOKEN}")
        self.assertNotIn(TOKEN, repr(cp))
        self.assertEqual(cp.listar_logins(), {"ana.souza"})
        self.assertEqual(s.chamadas[0]["url"], "https://cpanel.exemplo:2083/execute/Email/list_pops")

    def test_aceita_envelope_result_da_documentacao(self):
        cp, _ = cliente([Resp(200, {"result": {"status": 1, "data": [{"email": f"x@{DOM}"}]}})])
        self.assertEqual(cp.listar_logins(), {"x"})

    def test_criar_usa_post_com_senha_no_corpo(self):
        cp, s = cliente([ok(f"novo+{DOM}")])
        self.assertEqual(cp.criar_caixa("Novo.Login", SENHA), f"novo.login@{DOM}")
        c = s.chamadas[0]
        self.assertEqual(c["metodo"], "POST")
        self.assertNotIn(SENHA, c["url"])
        self.assertEqual((c["data"]["password"], c["data"]["quota"], c["data"]["send_welcome_email"]), (SENHA, 0, 0))

    def test_status_zero_com_http_200_e_erro(self):
        cp, _ = cliente([Resp(200, {"status": 0, "errors": ["The password has a strength rating of 40."]})])
        with self.assertRaises(cpanel_api.CpanelErro) as ctx:
            cp.criar_caixa("a.b", SENHA)
        self.assertIn("strength", str(ctx.exception))

    def test_caixa_existente(self):
        cp, _ = cliente([Resp(200, {"status": 0, "errors": [f"The account a.b@{DOM} already exists!"]})])
        with self.assertRaises(cpanel_api.CpanelCaixaExistente):
            cp.criar_caixa("a.b", SENHA)

    def test_criacao_nao_repete_em_falha_incerta(self):
        cp, s = cliente([requests.ConnectionError("x"), ok()])
        with self.assertRaises(cpanel_api.CpanelResultadoIncerto):
            cp.criar_caixa("a.b", SENHA)
        self.assertEqual(len(s.chamadas), 1)
        cp, s = cliente([Resp(502, {}), ok()])
        with self.assertRaises(cpanel_api.CpanelResultadoIncerto):
            cp.criar_caixa("a.b", SENHA)
        self.assertEqual(len(s.chamadas), 1)

    def test_leitura_repete_em_5xx(self):
        cp, s = cliente([Resp(503, {}), lista()])
        self.assertEqual(cp.listar_logins(), set())
        self.assertEqual(len(s.chamadas), 2)

    def test_token_invalido(self):
        cp, _ = cliente([Resp(401, {})])
        with self.assertRaises(cpanel_api.CpanelTokenInvalido) as ctx:
            cp.listar_logins()
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_validacoes_locais(self):
        cp, s = cliente([])
        for login in ("", "joão.silva", "a..b", ".a"):
            with self.assertRaises(ValueError):
                cp.criar_caixa(login, SENHA)
        with self.assertRaises(ValueError):
            cp.criar_caixa("a.b", "curta")
        self.assertEqual(s.chamadas, [])


class ApiFalsa:
    def __init__(self):
        self.interacoes, self.concluidos = [], []

    def adicionar_interacao(self, ticket_id, html_mensagem, privada, status=None):
        self.interacoes.append((str(ticket_id), html_mensagem))

    def concluir(self, ticket_id):
        self.concluidos.append(str(ticket_id))


class CpanelFalso:
    dominio = DOM

    def __init__(self, existentes=(), falha=None, existe_depois=False):
        self.logins, self.falha, self.existe_depois, self.criadas = set(existentes), falha, existe_depois, []

    def listar_logins(self):
        return set(self.logins)

    def caixa_existe(self, login):
        return self.existe_depois

    def criar_caixa(self, login, senha):
        if self.falha:
            raise self.falha
        self.criadas.append((login, senha))
        self.logins.add(login)


ITEM = {"id_pedido": "CH4567-L3", "chamado": "5002", "nome": "Fulano de Tal", "cpf": "10020030088",
        "login": "fulano.tal", "email": f"fulano.tal@{DOM}", "senha": SENHA, "operador": "Equipe TI"}


class BaseEmail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = [mock.patch.object(ac, "ARQ_ABERTOS", d / "a.csv"), mock.patch.object(ac, "ARQ_ORIGEM", d / "o.csv"),
                        mock.patch.object(ac, "ARQ_CAIXAS", d / "c.csv"),
                        mock.patch.object(ac, "ARQ_LOGINS_EMAIL", d / "logins.csv")]
        for p in self.patches:
            p.start()
        self.saida = io.StringIO()
        self.r = redirect_stdout(self.saida)
        self.r.__enter__()
        self.logs = []
        self.l = mock.patch.object(ac.log, "info", side_effect=lambda *a: self.logs.append(a[0] % a[1:]))
        self.l.start()

    def tearDown(self):
        self.l.stop()
        self.r.__exit__(None, None, None)
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def sem_senha(self):
        self.assertNotIn(SENHA, self.saida.getvalue())
        self.assertNotIn(SENHA, "\n".join(self.logs))
        for arq in (ac.ARQ_ABERTOS, ac.ARQ_ORIGEM, ac.ARQ_CAIXAS, ac.ARQ_LOGINS_EMAIL):
            if arq.exists():
                self.assertNotIn(SENHA, arq.read_text(encoding="utf-8-sig"))


class TestEncerrarComEmail(BaseEmail):
    def test_cria_caixa_com_a_mesma_senha_antes_de_concluir(self):
        api, cp = ApiFalsa(), CpanelFalso()
        res = ac.encerrar_chamados([ITEM], api, modo_teste=False, cpanel=cp)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual(cp.criadas, [("fulano.tal", SENHA)])
        self.assertEqual(api.concluidos, ["5002"])
        self.assertIn("vale para a SULTS e para o e-mail", api.interacoes[-1][1])
        self.assertEqual(ac.caixa_criada_pelo_robo("CH4567-L3"), f"fulano.tal@{DOM}")
        self.sem_senha()

    def test_repetir_nao_cria_de_novo(self):
        ac.encerrar_chamados([ITEM], ApiFalsa(), False, CpanelFalso())
        cp = CpanelFalso(existentes={"fulano.tal"})
        res = ac.encerrar_chamados([ITEM], ApiFalsa(), False, cp)
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual(cp.criadas, [])

    def test_email_de_outra_pessoa_bloqueia(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([ITEM], api, False, CpanelFalso(existentes={"fulano.tal"}))
        self.assertEqual(res[0]["situacao"], "invalido")
        self.assertIn("já existe no cPanel", res[0]["detalhe"])
        self.assertEqual(api.concluidos, [])

    def test_caixa_ja_criada_com_outro_login_bloqueia(self):
        ac.registrar_caixa("CH4567-L3", f"fulano.tal@{DOM}", "criada")  # execução anterior parou depois da caixa
        api, cp = ApiFalsa(), CpanelFalso(existentes={"fulano.tal"})
        res = ac.encerrar_chamados([ITEM | {"login": "fulano.tal2"}], api, False, cp)
        self.assertEqual(res[0]["situacao"], "invalido")
        self.assertIn("use o login fulano.tal", res[0]["detalhe"])
        self.assertEqual((cp.criadas, api.interacoes), ([], []))

    def test_falha_na_criacao_nao_conclui_o_chamado(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([ITEM], api, False, CpanelFalso(
            falha=cpanel_api.CpanelErro(f"strength rating too low for {SENHA}")))
        self.assertEqual(res[0]["situacao"], "erro")
        self.assertEqual((api.interacoes, api.concluidos), ([], []))
        self.sem_senha()  # a senha é tirada até da mensagem de erro

    def test_incerto_confirmado_segue(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([ITEM], api, False, CpanelFalso(
            falha=cpanel_api.CpanelResultadoIncerto("rede"), existe_depois=True))
        self.assertEqual(res[0]["situacao"], "concluido")
        self.assertEqual(api.concluidos, ["5002"])

    def test_incerto_nao_confirmado_para(self):
        api = ApiFalsa()
        res = ac.encerrar_chamados([ITEM], api, False, CpanelFalso(
            falha=cpanel_api.CpanelResultadoIncerto("rede"), existe_depois=False))
        self.assertEqual(res[0]["situacao"], "erro")
        self.assertEqual(api.concluidos, [])

    def test_planilha_1_tambem_exige_senha_com_email(self):
        res = ac.encerrar_chamados([ITEM | {"id_pedido": "38", "senha": ""}], ApiFalsa(), False, CpanelFalso())
        self.assertEqual(res[0]["situacao"], "invalido")
        self.assertIn("senha provisória", res[0]["detalhe"])

    def test_modo_teste_so_confere(self):
        cp = CpanelFalso()
        res = ac.encerrar_chamados([ITEM], ApiFalsa(), True, cp)
        self.assertEqual(res[0]["situacao"], "teste")
        self.assertIn("seria criada", res[0]["detalhe"])
        self.assertEqual(cp.criadas, [])
        self.sem_senha()

    def test_sem_cpanel_segue_como_antes(self):
        res = ac.encerrar_chamados([ITEM], ApiFalsa(), False, None)
        self.assertEqual(res[0]["situacao"], "concluido")


class TestEmailsAvulsos(BaseEmail):
    AVULSO = {"id_pedido": "EM-20261129-1", "nome": "Fulano de Tal", "login": "fulano.tal", "senha": SENHA}

    def test_cria_registra_e_atualiza_logins(self):
        cp = CpanelFalso(existentes={"outro"})
        [r] = ac.criar_emails([self.AVULSO], cp, modo_teste=False)
        self.assertEqual((r["situacao"], r["email"]), ("criada", f"fulano.tal@{DOM}"))
        self.assertEqual(cp.criadas, [("fulano.tal", SENHA)])
        self.assertIn("fulano.tal", ac.ARQ_LOGINS_EMAIL.read_text(encoding="utf-8-sig"))
        self.assertEqual(ac.caixa_criada_pelo_robo("EM-20261129-1"), f"fulano.tal@{DOM}")
        self.sem_senha()

    def test_existente_repetido_e_senha_curta_nao_criam(self):
        cp = CpanelFalso(existentes={"fulano.tal"})
        res = ac.criar_emails([self.AVULSO, self.AVULSO | {"login": "bia", "senha": "curta"},
                               self.AVULSO | {"login": "Nome Invalido"}], cp, modo_teste=False)
        self.assertEqual([r["situacao"] for r in res], ["invalido"] * 3)
        self.assertIn("já existe", res[0]["detalhe"])
        self.assertIn("menos de 8", res[1]["detalhe"])
        self.assertIn("inválido", res[2]["detalhe"])
        self.assertEqual(cp.criadas, [])

    def test_repetido_na_lista_e_modo_teste(self):
        cp = CpanelFalso()
        res = ac.criar_emails([self.AVULSO, self.AVULSO | {"id_pedido": "EM-2"}], cp, modo_teste=True)
        self.assertEqual([r["situacao"] for r in res], ["teste", "invalido"])
        self.assertEqual(cp.criadas, [])
        self.sem_senha()

    def test_falha_do_cpanel_e_erro_sem_senha(self):
        cp = CpanelFalso(falha=cpanel_api.CpanelErro(f"falhou com {SENHA}"))
        [r] = ac.criar_emails([self.AVULSO], cp, modo_teste=False)
        self.assertEqual(r["situacao"], "erro")
        self.sem_senha()


if __name__ == "__main__":
    unittest.main()
