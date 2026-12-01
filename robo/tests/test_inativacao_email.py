# -*- coding: utf-8 -*-
"""Depois da inativação: exclusão do e-mail no cPanel e planilha definitiva (dados fictícios)."""
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cpanel_api
import inativacao_email as pos

LOG = logging.getLogger("teste")
DOM = "franquias.exemplo.com.br"
CPF = "52998224725"


class CpanelFalso:
    def __init__(self, caixas=(), some_ao_excluir=True, falha=None):
        self.dominio = DOM
        self.caixas = set(caixas)
        self.excluidas = []
        self.some = some_ao_excluir
        self.falha = falha

    def caixa_existe(self, login):
        return login in self.caixas

    def excluir_caixa(self, login):
        self.excluidas.append(login)
        if self.falha:
            raise self.falha
        if self.some:
            self.caixas.discard(login)


def pessoa(*emails, cpf=CPF):
    return {"cpf": cpf, "nome": "Fulano de Tal", "emails": list(emails), "login": "fulano.tal"}


class TestLeituraDaPagina(unittest.TestCase):
    def test_interpreta_campos_da_pessoa(self):
        bruto = {"ativar": True, "campos": [
            {"id": "pessoa-form:cpf", "valor": "529.982.247-25", "ph": "", "rotulo": "CPF"},
            {"id": "pessoa-form:pessoa-nome", "valor": "Fulano de Tal", "ph": "", "rotulo": "Nome"},
            {"id": "pessoa-form:multiplus-pessoa-email:0", "valor": "Fulano.Tal@" + DOM, "ph": "", "rotulo": "Email"},
            {"id": "pessoa-form:multiplus-pessoa-email:1", "valor": "fulano@gmail.com", "ph": "", "rotulo": "Email"},
            {"id": "pessoa-form:celular", "valor": "(11) 98765-4321", "ph": "", "rotulo": "Celulares"},
            {"id": "pessoa-form:login", "valor": "fulano.tal", "ph": "Nome do usuário", "rotulo": "Usuário"},
        ]}
        p = pos.interpretar_pessoa(bruto)
        self.assertEqual(p["cpf"], CPF)
        self.assertEqual(p["emails"], ["fulano.tal@" + DOM, "fulano@gmail.com"])
        self.assertEqual((p["nome"], p["login"], p["ativar_pessoa"]), ("Fulano de Tal", "fulano.tal", True))


class TestExclusao(unittest.TestCase):
    def excluir(self, cp, p, cpf=CPF, teste=False, opcao="excluir"):
        return pos.excluir_email(cp, p, cpf, teste, opcao, LOG)

    def test_exclui_a_unica_caixa_do_dominio_e_confere(self):
        cp = CpanelFalso({"fulano.tal"})
        r = self.excluir(cp, pessoa("fulano.tal@" + DOM, "fulano@gmail.com"))
        self.assertEqual((r["situacao"], r["email"]), ("excluido", "fulano.tal@" + DOM))
        self.assertEqual(cp.excluidas, ["fulano.tal"])

    def test_opcao_desligada_nao_mexe(self):
        cp = CpanelFalso({"fulano.tal"})
        self.assertEqual(self.excluir(cp, pessoa("fulano.tal@" + DOM), opcao="nao")["situacao"], "nao_solicitado")
        self.assertEqual(cp.excluidas, [])

    def test_modo_teste_so_informa(self):
        cp = CpanelFalso({"fulano.tal"})
        self.assertEqual(self.excluir(cp, pessoa("fulano.tal@" + DOM), teste=True)["situacao"], "teste")
        self.assertEqual(cp.excluidas, [])

    def test_travas_nao_excluem(self):
        casos = {
            "cpf_diferente": (CpanelFalso({"fulano.tal"}), pessoa("fulano.tal@" + DOM, cpf="11144477735")),
            "sem_email": (CpanelFalso({"fulano.tal"}), pessoa("fulano@gmail.com")),
            "varios_emails": (CpanelFalso({"a", "b"}), pessoa("a@" + DOM, "b@" + DOM)),
            "caixa_inexistente": (CpanelFalso(), pessoa("fulano.tal@" + DOM)),
            "sem_tela": (CpanelFalso({"fulano.tal"}), None),
        }
        for esperado, (cp, p) in casos.items():
            with self.subTest(esperado):
                self.assertEqual(self.excluir(cp, p)["situacao"], esperado)
                self.assertEqual(cp.excluidas, [])

    def test_sem_cpanel(self):
        self.assertEqual(self.excluir(None, pessoa("fulano.tal@" + DOM))["situacao"], "cpanel_nao_configurado")

    def test_caixa_que_continua_e_erro(self):
        cp = CpanelFalso({"fulano.tal"}, some_ao_excluir=False)
        self.assertEqual(self.excluir(cp, pessoa("fulano.tal@" + DOM))["situacao"], "erro")

    def test_falha_incerta_decide_pela_conferencia(self):
        # resposta perdida e a caixa continua lá: não é dada como excluída
        cp = CpanelFalso({"fulano.tal"}, falha=cpanel_api.CpanelResultadoIncerto("rede"))
        self.assertEqual(self.excluir(cp, pessoa("fulano.tal@" + DOM))["situacao"], "erro")

    def test_falha_incerta_mas_caixa_sumiu_e_excluida(self):
        cp = CpanelFalso({"fulano.tal"}, falha=cpanel_api.CpanelResultadoIncerto("rede"))
        cp.caixa_existe = mock.Mock(side_effect=[True, False])  # existia antes; depois, não
        self.assertEqual(self.excluir(cp, pessoa("fulano.tal@" + DOM))["situacao"], "excluido")


class TestCpanelExcluir(unittest.TestCase):
    def test_delete_pop_por_post_sem_guardar_mensagens(self):
        sessao = mock.MagicMock()
        sessao.headers = {}
        sessao.request.return_value = SimpleNamespace(status_code=200, json=lambda: {"status": 1, "data": None})
        cp = cpanel_api.CpanelAPI("https://cpanel.exemplo:2083", "conta", "TOKEN", DOM, sessao=sessao)
        self.assertEqual(cp.excluir_caixa("Fulano.Tal"), "fulano.tal@" + DOM)
        metodo, url = sessao.request.call_args.args
        self.assertEqual((metodo, url.endswith("/Email/delete_pop")), ("POST", True))
        self.assertEqual(sessao.request.call_args.kwargs["data"], {"email": "fulano.tal", "domain": DOM})
        self.assertNotIn("flags", sessao.request.call_args.kwargs["data"])

    def test_login_invalido_nao_chama(self):
        cp = cpanel_api.CpanelAPI("https://x:2083", "c", "T", DOM, sessao=mock.MagicMock(headers={}))
        with self.assertRaises(ValueError):
            cp.excluir_caixa("../x")


class TestPlanilha(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.arq = Path(self.dir.name) / "Inativacoes.xlsx"

    def tearDown(self):
        self.dir.cleanup()

    def linhas(self):
        from openpyxl import load_workbook
        return list(load_workbook(self.arq)["Inativações"].iter_rows(values_only=True))

    def test_cria_com_cabecalho_e_acrescenta(self):
        pos.gravar_planilha({"Chamado": "3100", "Colaborador": "Fulano"}, LOG, self.arq)
        pos.gravar_planilha({"Chamado": "3101", "Colaborador": "Beltrano"}, LOG, self.arq)
        l = self.linhas()
        self.assertEqual(list(l[0]), pos.COLUNAS)
        self.assertEqual([x[1] for x in l[1:]], ["3100", "3101"])

    def test_arquivo_travado_guarda_pendente_e_junta_depois(self):
        pos.gravar_planilha({"Chamado": "1"}, LOG, self.arq)
        with mock.patch("openpyxl.load_workbook", side_effect=PermissionError("aberto no Excel")):
            self.assertFalse(pos.gravar_planilha({"Chamado": "2"}, LOG, self.arq))
        self.assertTrue(self.arq.with_suffix(".pendentes.csv").exists())
        pos.gravar_planilha({"Chamado": "3"}, LOG, self.arq)
        self.assertEqual([x[1] for x in self.linhas()[1:]], ["1", "2", "3"])
        self.assertFalse(self.arq.with_suffix(".pendentes.csv").exists())


class TestAposInativar(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.arq = Path(self.dir.name) / "Inativacoes.xlsx"
        self.api = mock.MagicMock()
        self.api.obter_chamado.return_value = {"requesterUser": {"id": 77, "name": "Loja Exemplo"},
                                               "company": {"name": "OTICA EXEMPLO"}, "openedAt": "2026-12-01T10:00Z",
                                               "subject": "Solicitação de inativação de Usuário"}
        self.cp = CpanelFalso({"fulano.tal"})
        self.env = {"PLANILHA_INATIVACOES": str(self.arq), "EMAIL_INATIVACAO": "excluir",
                    "SENTINELA_OPERADOR": "operador.teste"}

    def tearDown(self):
        self.dir.cleanup()

    def rodar(self, estado, modo_teste=False):
        ag = SimpleNamespace(MODO_TESTE=modo_teste, log=LOG)
        dados = {"cpf": CPF, "cpf_formatado": "529.982.247-25", "nome": "Fulano de Tal", "cnpj": "11222333000181"}
        with mock.patch.dict("os.environ", self.env), mock.patch.object(pos, "criar_cpanel", return_value=self.cp):
            return pos.apos_inativar(ag, self.api, "3100", dados, pessoa("fulano.tal@" + DOM), estado, "R-1", "api")

    def test_producao_exclui_e_grava_planilha_com_solicitante(self):
        r = self.rodar("ok")
        self.assertEqual(r["situacao"], "excluido")
        from openpyxl import load_workbook
        cab, linha = list(load_workbook(self.arq)["Inativações"].iter_rows(values_only=True))
        d = dict(zip(cab, linha))
        self.assertEqual((d["Chamado"], d["Situação do e-mail"], d["E-mail excluído"]),
                         ("3100", "Excluído", "fulano.tal@" + DOM))
        self.assertEqual((d["Solicitante"], d["Id do solicitante"], d["Unidade do solicitante"], d["Operador"]),
                         ("Loja Exemplo", "77", "OTICA EXEMPLO", "operador.teste"))
        self.assertTrue(d["Data da exclusão do e-mail"])

    def test_teste_nao_grava_planilha_nem_exclui(self):
        self.assertEqual(self.rodar("teste", modo_teste=True)["situacao"], "teste")
        self.assertFalse(self.arq.exists())
        self.assertEqual(self.cp.excluidas, [])

    def test_sem_garantia_nao_faz_nada(self):
        for estado in ("repetir", "parada", "erro"):
            self.assertEqual(self.rodar(estado)["situacao"], "")
        self.assertFalse(self.arq.exists())

    def test_planilha_mesmo_com_exclusao_desligada(self):
        self.env["EMAIL_INATIVACAO"] = "nao"
        self.assertEqual(self.rodar("ok")["situacao"], "nao_solicitado")
        self.assertTrue(self.arq.exists())
        self.assertEqual(self.cp.excluidas, [])


if __name__ == "__main__":
    unittest.main()
