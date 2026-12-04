# -*- coding: utf-8 -*-
"""Atendimento dos chamados de criação de usuário, extração da Base pela API v1 e nova senha no cPanel.
Nenhum teste abre o navegador nem acessa a SULTS ou o cPanel (dados fictícios)."""
import io
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import abertura_chamados as ab  # noqa: E402
import base_sults as bs  # noqa: E402
import cadastro_tela as ct  # noqa: E402
import cpanel_api  # noqa: E402
import criacao_usuario as cu  # noqa: E402

DOM = "franquias.exemplo.com.br"
CPF = "52998224725"
SENHA = "DF@2026#fulan"
FORM = ("<p><b>Nome completo do colaborador</b><br/>Fulano de Tal</p><p><b>CPF do colaborador</b><br/>"
        "529.982.247-25</p><p><b>Telefone de contato</b><br/>(11) 98765-4321</p><p><b>Cargo / Função</b><br/>"
        "Vendedora</p><p><b>Nome do Diretor Responsável</b><br/>Beltrano Diretor</p><p><b>CNPJ da loja</b><br/>"
        "11222333000181</p><table><tr><th>Item 1</th><th>Valor</th></tr><tr><td>Qual tipo de visualização o "
        "colaborador (a) vai ter acesso?</td><td>Módulo Universidade Diniz</td></tr></table>")


def evento(html, quando="2026-12-01T10:00:00Z", autor=77, privado=False):
    return {"createdAt": quando, "user": {"id": autor}, "comment": {"messageHtml": html, "private": privado}}


class ApiFalsa:
    def __init__(self, chamados=(), eventos=None):
        self.chamados, self.eventos = list(chamados), eventos or {}
        self.interacoes, self.concluidos = [], []

    def listar_chamados(self, **filtros):
        self.filtros = filtros
        return self.chamados

    def timeline(self, chamado):
        return self.eventos.get(str(chamado), [])

    def adicionar_interacao(self, chamado, html, privada, status=None):
        self.interacoes.append((str(chamado), html, privada, status))
        return 900 + len(self.interacoes)

    def concluir(self, chamado):
        self.concluidos.append(str(chamado))


class CpanelFalso:
    dominio = DOM

    def listar_logins(self):
        return set()


def item(**extra):
    return {"chamado": "3141", "onde": "fila", "nome": "Fulano de Tal", "cpf": CPF, "celular": "11987654321",
            "cnpj": "11222333000181", "unidade": "", "cargo": "Vendedora", "visao": "Colaborador - Universidade Diniz",
            "qualificacao": "Funcionário", "login": "fulano.tal", "senha": SENHA, "diretor": "Beltrano"} | extra


@contextmanager
def sessao():
    yield SimpleNamespace(context=None)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        p = mock.patch.object(cu, "ARQ_ATENDIDOS", Path(self.dir.name) / "criacao_atendidos.csv")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)

    def rodar(self, funcao, *args, **kw):
        with redirect_stdout(io.StringIO()):
            return funcao(*args, **kw)


class TestLeitura(Base):
    def test_le_os_campos_do_formulario_e_a_visao(self):
        f = cu.ler_formulario([evento(FORM)])
        self.assertEqual((f["nome"], f["cpf"], f["telefone"], f["cargo"], f["diretor"], f["cnpj"], f["visao"]),
                         ("Fulano de Tal", "529.982.247-25", "(11) 98765-4321", "Vendedora", "Beltrano Diretor",
                          "11222333000181", "Módulo Universidade Diniz"))

    def test_listar_marca_fila_e_cpf_da_resposta(self):
        resposta = evento("<p>O CPF certo é 111.444.777-35</p>", "2026-12-02T10:00:00Z")
        api = ApiFalsa([{"id": 3141, "status": "NEW", "openedAt": "2026-12-01"}],
                       {"3141": [evento(FORM), resposta]})
        c = cu.listar(api)[0]
        self.assertEqual((c["onde"], c["cpf"], c["cpf_formulario"], c["cpf_da_resposta"]),
                         ("fila", "11144477735", CPF, True))
        self.assertEqual(api.filtros["categoryId"], cu.CATEGORIA_CRIACAO_ID)

    def test_chamado_sem_formulario(self):
        api = ApiFalsa([{"id": 1, "status": "NEW"}], {"1": [evento("<p>oi</p>")]})
        self.assertIn("formulário não encontrado", cu.listar(api)[0]["leitura"])


class TestAtender(Base):
    def test_teste_nao_assume_nao_cria_caixa_nem_responde(self):
        api = ApiFalsa()
        with mock.patch.object(ct, "ja_criado", return_value=None), \
                mock.patch.object(ct, "cadastrar", return_value=[{"situacao": "teste", "detalhe": ""}]), \
                mock.patch.object(cu.ag, "assumir_chamado_api") as assumir, \
                mock.patch.object(ab, "criar_caixa") as criar:
            r = self.rodar(cu.atender, [item()], api, CpanelFalso(), True, sessao)[0]
        self.assertEqual(r["situacao"], "teste")
        self.assertNotIn(SENHA, r["previa"])
        assumir.assert_not_called()
        criar.assert_not_called()
        self.assertEqual(api.interacoes, [])

    def test_producao_assume_cadastra_cria_caixa_responde_com_senha_e_encerra(self):
        api = ApiFalsa()
        with mock.patch.object(ct, "ja_criado", return_value=None), \
                mock.patch.object(ct, "cadastrar", return_value=[{"situacao": "criado", "detalhe": ""}]), \
                mock.patch.object(cu.ag, "assumir_chamado_api") as assumir, \
                mock.patch.object(cu.ag, "FECHAR_CHAMADO", "concluir"), \
                mock.patch.object(ab, "caixa_criada_pelo_robo", return_value=""), \
                mock.patch.object(ab, "criar_caixa", return_value=("criada", "e-mail criado")) as criar:
            r = self.rodar(cu.atender, [item()], api, CpanelFalso(), False, sessao)[0]
        self.assertEqual(r["situacao"], "concluido")
        assumir.assert_called_once()
        self.assertEqual(criar.call_args.args[2:4], ("fulano.tal", SENHA))      # a mesma senha da SULTS
        chamado, html, privada, status = api.interacoes[0]
        self.assertEqual((chamado, privada, status), ("3141", False, "RESOLVED"))  # resposta pública
        self.assertIn(SENHA, html)
        self.assertIn(f"fulano.tal@{DOM}", html)
        self.assertEqual(api.concluidos, ["3141"])
        self.assertNotIn(SENHA, r["detalhe"])
        self.assertNotIn(SENHA, cu.ARQ_ATENDIDOS.read_text(encoding="utf-8-sig"))

    def test_ja_existe_na_tela_nao_cria_caixa_nem_responde(self):
        api = ApiFalsa()
        with mock.patch.object(ct, "ja_criado", return_value=None), \
                mock.patch.object(ct, "cadastrar", return_value=[{"situacao": "ja_existe", "detalhe": ""}]), \
                mock.patch.object(cu.ag, "assumir_chamado_api"), \
                mock.patch.object(ab, "criar_caixa") as criar:
            r = self.rodar(cu.atender, [item(onde="robo")], api, CpanelFalso(), False, sessao)[0]
        self.assertEqual(r["situacao"], "ja_existe")
        criar.assert_not_called()
        self.assertEqual(api.interacoes, [])

    def test_caixa_falhou_nao_responde(self):
        api = ApiFalsa()
        with mock.patch.object(ct, "ja_criado", return_value=None), \
                mock.patch.object(ct, "cadastrar", return_value=[{"situacao": "criado", "detalhe": ""}]), \
                mock.patch.object(cu.ag, "assumir_chamado_api"), \
                mock.patch.object(ab, "caixa_criada_pelo_robo", return_value=""), \
                mock.patch.object(ab, "criar_caixa", return_value=("erro", "e-mail não criado: x")):
            r = self.rodar(cu.atender, [item()], api, CpanelFalso(), False, sessao)[0]
        self.assertEqual(r["situacao"], "erro")
        self.assertEqual(api.interacoes, [])

    def test_ja_atendido_nao_repete(self):
        cu.registrar(item(), "concluido", "ok", f"fulano.tal@{DOM}")
        with mock.patch.object(ct, "cadastrar") as cad:
            r = self.rodar(cu.atender, [item()], ApiFalsa(), CpanelFalso(), False, sessao)[0]
        self.assertEqual(r["situacao"], "concluido")
        cad.assert_not_called()

    def test_dados_invalidos_e_sem_cpanel(self):
        r = self.rodar(cu.atender, [item(cpf="123")], ApiFalsa(), CpanelFalso(), True, sessao)[0]
        self.assertEqual(r["situacao"], "invalido")
        r = self.rodar(cu.atender, [item()], ApiFalsa(), None, True, sessao)[0]
        self.assertEqual(r["situacao"], "erro")

    def test_devolver(self):
        api = ApiFalsa()
        self.assertTrue(self.rodar(cu.devolver, api, "3141", "CPF inválido", True)["teste"])
        self.assertEqual(api.interacoes, [])
        self.rodar(cu.devolver, api, "3141", "CPF inválido\nResponda com o CPF", False)
        self.assertEqual(api.interacoes[0][2:], (False, "AWAITING_REQUESTER"))


class AbaFalsa:
    context = None

    def close(self):
        pass


class CpanelComCaixa(CpanelFalso):
    def __init__(self, caixas=()):
        self.caixas, self.senhas = set(caixas), []

    def listar_logins(self):
        return set(self.caixas)

    def alterar_senha(self, login, senha):
        self.senhas.append((login, senha))


class TestJaCadastrado(Base):
    def existente(self, pessoa, cpanel, modo_teste=False, definir_falha=None, **extra):
        api = ApiFalsa()
        with mock.patch.object(cu, "abrir_pessoa_existente", return_value=AbaFalsa()), \
                mock.patch.object(cu, "definir_senha", side_effect=definir_falha) as definir, \
                mock.patch.object(cu, "reativar_pessoa", side_effect=lambda aba, salvar: salvar) as reativar, \
                mock.patch("inativacao_email.ler_pessoa_na_tela", return_value=pessoa), \
                mock.patch.object(cu.ag, "assumir_chamado_api") as assumir, \
                mock.patch.object(cu.ag, "FECHAR_CHAMADO", "resolver"), \
                mock.patch.object(ab, "criar_caixa", return_value=("criada", "e-mail criado")) as criar:
            r = self.rodar(cu.atender, [item(caminho="existente", mesma_loja="1", login="") | extra], api, cpanel,
                           modo_teste, sessao)[0]
        self.reativar = reativar
        return r, api, definir, assumir, criar

    PESSOA = {"cpf": CPF, "login": "fulano.tal", "emails": [], "ativar_pessoa": False}

    def test_nova_senha_na_sults_e_no_email_com_a_mesma_senha(self):
        cp = CpanelComCaixa({"fulano.tal"})
        r, api, definir, assumir, criar = self.existente(self.PESSOA, cp)
        self.assertEqual((r["situacao"], r["login"]), ("concluido", "fulano.tal"))
        self.assertEqual(definir.call_args.args[1:], (SENHA,))
        self.assertTrue(definir.call_args.kwargs["salvar"])
        self.assertEqual(cp.senhas, [("fulano.tal", SENHA)])
        criar.assert_not_called()
        html = api.interacoes[0][1]
        self.assertIn("já tinha acesso", html)
        self.assertIn(SENHA, html)

    def test_sem_caixa_cria_com_a_mesma_senha(self):
        r, _api, _d, _a, criar = self.existente(self.PESSOA, CpanelComCaixa())
        self.assertEqual(r["situacao"], "concluido")
        self.assertEqual(criar.call_args.args[2:4], ("fulano.tal", SENHA))

    def test_inativa_e_reativada_antes_da_nova_senha(self):
        cp = CpanelComCaixa({"fulano.tal"})
        r, _api, _d, _a, _c = self.existente(self.PESSOA | {"ativar_pessoa": True}, cp)
        self.assertEqual(r["situacao"], "concluido")
        self.assertTrue(self.reativar.call_args.kwargs["salvar"])
        self.assertTrue(r["detalhe"].startswith("pessoa reativada; nova senha"))
        self.assertEqual(cp.senhas, [("fulano.tal", SENHA)])
        self.existente(self.PESSOA, CpanelComCaixa({"fulano.tal"}))
        self.reativar.assert_not_called()                          # ativa: não reativa

    def test_reativada_mas_senha_falhou_nao_responde(self):
        cp = CpanelComCaixa({"fulano.tal"})
        r, api, _d, _a, _c = self.existente(self.PESSOA | {"ativar_pessoa": True}, cp,
                                            definir_falha=RuntimeError("sem quadro"))
        self.assertEqual(r["situacao"], "erro")
        self.assertIn("REATIVADA", r["detalhe"])
        self.assertEqual((cp.senhas, api.interacoes), ([], []))

    def test_teste_com_inativa_nao_reativa(self):
        cp = CpanelComCaixa({"fulano.tal"})
        r, api, _d, _a, _c = self.existente(self.PESSOA | {"ativar_pessoa": True}, cp, modo_teste=True,
                                            definir_falha=RuntimeError("Alterar Senha não aparece"))
        self.assertEqual(r["situacao"], "teste")
        self.assertFalse(self.reativar.call_args.kwargs["salvar"])
        self.assertIn("seria reativada", r["detalhe"])
        self.assertEqual((cp.senhas, api.interacoes), ([], []))

    def test_cpf_diferente_ou_sem_login_para_sem_alterar(self):
        for pessoa in (self.PESSOA | {"cpf": "11144477735"}, self.PESSOA | {"login": ""}):
            cp = CpanelComCaixa({"fulano.tal"})
            r, api, definir, _a, _c = self.existente(pessoa, cp)
            self.assertEqual(r["situacao"], "conferir")
            definir.assert_not_called()
            self.assertEqual((cp.senhas, api.interacoes), ([], []))

    def test_outra_loja_nem_assume(self):
        r, _api, definir, assumir, _c = self.existente(self.PESSOA, CpanelComCaixa(), mesma_loja="0")
        self.assertEqual(r["situacao"], "conferir")
        assumir.assert_not_called()
        definir.assert_not_called()

    def test_teste_preenche_sem_salvar_e_nao_mexe_no_email(self):
        cp = CpanelComCaixa({"fulano.tal"})
        r, api, definir, assumir, _c = self.existente(self.PESSOA, cp, modo_teste=True)
        self.assertEqual(r["situacao"], "teste")
        self.assertFalse(definir.call_args.kwargs["salvar"])
        assumir.assert_not_called()
        self.assertEqual((cp.senhas, api.interacoes), ([], []))


class TestBaseV1(unittest.TestCase):
    def test_linhas_por_pessoa_e_loja_com_login_da_exportacao(self):
        pessoas = [{"id": 1, "nome": "Fulano de Tal", "cpf": CPF, "celular": ["11987654321"], "email": ["a@b.c"],
                    "empresa": [{"id": 10, "nomeFantasia": "Loja A", "cargo": {"nome": "Vendedor"},
                                 "qualificacao": {"nome": "Funcionário"}},
                                {"id": 11, "nomeFantasia": "Loja B", "cargo": {"nome": "Diretor"},
                                 "qualificacao": {"nome": "Proprietário"}}]}]
        linhas = bs.montar_linhas(pessoas, {"10": {"cnpj": "11222333000181"}},
                                  {CPF: {"Login": "fulano.tal", "Visão": "Colaborador"}})
        self.assertEqual(len(linhas), 2)
        self.assertEqual((linhas[0]["CNPJ"], linhas[0]["Login"], linhas[1]["CNPJ"]), ("11222333000181", "fulano.tal", ""))
        self.assertEqual([bs.eh_diretor(l["Qualificação"], l["Cargo"]) for l in linhas], [False, True])

    def test_paginacao_e_token_recusado(self):
        paginas = [[{"id": i} for i in range(100)], [{"id": 100}]]
        sessao = mock.MagicMock(headers={})
        sessao.get.side_effect = [SimpleNamespace(status_code=200, json=lambda p=p: p) for p in paginas]
        cli = bs.SultsV1("TOKEN", sessao=sessao, dormir=lambda s: None)
        self.assertEqual(len(cli.listar("pessoas")), 101)
        self.assertEqual(sessao.get.call_args.kwargs["params"]["start"], 1)
        self.assertNotIn("TOKEN", repr(cli))
        sessao.get.side_effect = [SimpleNamespace(status_code=401, json=lambda: {})]
        with self.assertRaises(bs.TokenV1Recusado):
            cli.listar("pessoas")
        with self.assertRaises(bs.TokenV1Ausente):
            bs.SultsV1("")

    def test_grava_abas_pessoas_e_diretores(self):
        import pandas as pd
        with tempfile.TemporaryDirectory() as d:
            arq = bs.gravar([{"Nome": "A", "CPF": CPF, "Qualificação": "Funcionário", "Cargo": "Vendedor"},
                             {"Nome": "B", "CPF": "11144477735", "Qualificação": "Proprietário", "Cargo": "Franqueado"}],
                            Path(d))
            abas = pd.read_excel(arq, sheet_name=None, dtype=str)
            self.assertEqual(list(abas), ["Pessoas", "Diretores"])
            self.assertEqual((len(abas["Pessoas"]), list(abas["Diretores"]["Nome"])), (2, ["B"]))
            self.assertTrue(arq.name.startswith("Base_SULTS_") and arq.name.endswith("_API.xlsx"))


class TestCpanelSenha(unittest.TestCase):
    def test_alterar_senha_por_post_sem_senha_na_url(self):
        sessao = mock.MagicMock(headers={})
        sessao.request.return_value = SimpleNamespace(status_code=200, json=lambda: {"status": 1, "data": None})
        cp = cpanel_api.CpanelAPI("https://cpanel.exemplo:2083", "conta", "TOKEN", DOM, sessao=sessao)
        self.assertEqual(cp.alterar_senha("Fulano.Tal", SENHA), f"fulano.tal@{DOM}")
        metodo, url = sessao.request.call_args.args
        self.assertEqual((metodo, url.endswith("/Email/passwd_pop")), ("POST", True))
        self.assertNotIn(SENHA, url)
        self.assertEqual(sessao.request.call_args.kwargs["data"]["password"], SENHA)
        with self.assertRaises(ValueError):
            cp.alterar_senha("fulano.tal", "curta")


if __name__ == "__main__":
    unittest.main()
