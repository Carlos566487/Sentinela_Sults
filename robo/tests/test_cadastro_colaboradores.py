# -*- coding: utf-8 -*-
"""
Testes do cadastro real de colaboradores (API v2, módulo Empresas: POST /empresa/user/add).
Nenhum teste acessa a SULTS real: as respostas HTTP são simuladas.

    ..\\.venv\\Scripts\\python -m unittest tests.test_cadastro_colaboradores -v
"""
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import sults_api  # noqa: E402
import cadastro_colaboradores as cc  # noqa: E402

for _h in list(logging.getLogger().handlers):
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

TOKEN = "TOKEN-SECRETO-v2-NAO-PODE-VAZAR"
LINHA = {"id_pedido": "38", "nome": "Fulano de Tal Exemplo", "cpf": "100.200.300-88", "celular": "(11) 98765-4321",
         "email": "fulano.exemplo@franquias.oticasdiniz.com.br", "cnpj": "11.222.333/0001-81",
         "cargo": "Vendedor(a) / Consultor(a) de Vendas", "job_title_id": "", "tipo": "Funcionário",
         "login": "fulano.exemplo"}


class RespostaFalsa:
    def __init__(self, status, corpo=None):
        self.status_code = status
        self._corpo = corpo

    def json(self):
        return self._corpo


class SessaoFalsa:
    def __init__(self, respostas):
        self.headers = {}
        self.respostas = list(respostas)
        self.chamadas = []

    def request(self, metodo, url, params=None, data=None, headers=None, timeout=None):
        self.chamadas.append({"metodo": metodo, "url": url, "params": dict(params or {}),
                              "corpo": json.loads(data) if data else None})
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def api_falsa(respostas):
    sessao = SessaoFalsa(respostas)
    return sults_api.SultsAPI(TOKEN, 57, sessao=sessao, dormir=lambda s: None, intervalo=0), sessao


class TestCorpoColaborador(unittest.TestCase):
    def test_corpo_valido(self):
        c = sults_api.SultsAPI.corpo_colaborador(" Fulano  de Tal ", "100.200.300-88", ["a@b.com.br", "ruim"],
                                                 ["(11) 98765-4321", "123"], "618", 54, "EMPLOYEE")
        self.assertEqual(c, {"name": "Fulano de Tal", "cpf": "10020030088", "emails": ["a@b.com.br"],
                             "phones": ["11987654321"],
                             "affiliation": {"companyId": 618, "jobTitleId": 54, "type": "EMPLOYEE"}})

    def test_regras_da_api(self):
        casos = [dict(nome="Fulano"), dict(cpf="123"), dict(emails=["sem-arroba"]), dict(telefones=["1133334444"]),
                 dict(unidade_id=""), dict(cargo_id=None), dict(tipo="ESTAGIARIO")]
        base = dict(nome="Fulano de Tal", cpf="10020030088", emails=["a@b.com"], telefones=["11987654321"],
                    unidade_id=618, cargo_id=54, tipo="EMPLOYEE")
        for caso in casos:
            with self.subTest(caso=caso), self.assertRaises(ValueError):
                sults_api.SultsAPI.corpo_colaborador(**(base | caso))


class TestClienteEmpresas(unittest.TestCase):
    def test_criar_envia_post_e_devolve_id(self):
        api, sessao = api_falsa([RespostaFalsa(200, {"id": 846})])
        corpo = sults_api.SultsAPI.corpo_colaborador("Fulano de Tal", "10020030088", ["a@b.com"], ["11987654321"],
                                                     618, 54)
        self.assertEqual(api.criar_colaborador(corpo), 846)
        c = sessao.chamadas[0]
        self.assertEqual((c["metodo"], c["url"]), ("POST", "https://api.sults.com.br/api/v2/empresa/user/add"))
        self.assertEqual(c["corpo"]["affiliation"]["companyId"], 618)

    def test_5xx_na_criacao_nao_repete(self):
        api, sessao = api_falsa([RespostaFalsa(502), RespostaFalsa(200, {"id": 1})])
        with self.assertRaises(sults_api.ApiResultadoIncerto) as ctx:
            api.criar_colaborador({"name": "x"})
        self.assertEqual(len(sessao.chamadas), 1)
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_rede_na_criacao_nao_repete(self):
        api, sessao = api_falsa([requests.ConnectionError("x")])
        with self.assertRaises(sults_api.ApiResultadoIncerto):
            api.criar_colaborador({"name": "x"})
        self.assertEqual(len(sessao.chamadas), 1)

    def test_403_e_sem_permissao_com_datetime(self):
        api, _ = api_falsa([RespostaFalsa(403, {"error": "Unauthorized", "dateTime": "2026-11-28T14:20:00Z"})])
        with self.assertRaises(sults_api.ApiSemPermissao) as ctx:
            api.listar_unidades()
        self.assertIn("2026-11-28T14:20:00Z", str(ctx.exception))

    def test_listagens_paginam(self):
        pagina0 = [{"id": i} for i in range(100)]
        api, sessao = api_falsa([RespostaFalsa(200, pagina0), RespostaFalsa(200, [{"id": 100}])])
        self.assertEqual(len(api.listar_cargos()), 101)
        self.assertEqual([c["params"]["page"] for c in sessao.chamadas], [0, 1])
        self.assertEqual(sessao.chamadas[0]["params"]["active"], "true")

    def test_cnpj_da_unidade(self):
        u = {"registrations": [{"type": "BR_IE", "value": "1"}, {"type": "BR_CNPJ", "value": "11.222.333/0001-81"}]}
        self.assertEqual(sults_api.cnpj_da_unidade(u), "11222333000181")


class ApiDeCadastro:
    def __init__(self, criar=None, colaboradores=None, unidades=None, cargos=None):
        self.criar = criar or (lambda corpo: 846)
        self.colaboradores = colaboradores or []
        self.unidades = unidades
        self.cargos = cargos
        self.criados = []

    def criar_colaborador(self, corpo):
        novo = self.criar(corpo)
        self.criados.append(corpo)
        return novo

    def listar_colaboradores(self, **f):
        return self.colaboradores

    def listar_unidades(self):
        if isinstance(self.unidades, Exception):
            raise self.unidades
        return self.unidades or []

    def listar_cargos(self):
        return self.cargos or []


class TestCadastrar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pasta = Path(self.tmp.name)
        (pasta / "unidades_sults.csv").write_text("cnpj;unidade_id\n11222333000181;618\n", encoding="utf-8")
        (pasta / "cargos_sults.csv").write_text("id;nome;ativo\n54;Vendedor(a) / Consultor(a) de Vendas;true\n",
                                                encoding="utf-8")
        self.patches = [mock.patch.object(cc, "ARQ_CRIADOS", pasta / "colaboradores_criados.csv"),
                        mock.patch.object(cc, "ARQ_UNIDADES", pasta / "unidades_sults.csv"),
                        mock.patch.object(cc, "ARQ_CARGOS", pasta / "cargos_sults.csv"),
                        mock.patch("builtins.print")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_teste_valida_e_nao_cria(self):
        api = ApiDeCadastro()
        [r] = cc.cadastrar([LINHA], api, modo_teste=True)
        self.assertEqual(r["situacao"], "teste")
        self.assertEqual(api.criados, [])
        self.assertEqual(r["corpo"]["affiliation"], {"companyId": 618, "jobTitleId": 54, "type": "EMPLOYEE"})
        self.assertEqual(r["corpo"]["cpf"], "100.***.***-88")  # prévia mascarada
        self.assertFalse(cc.ARQ_CRIADOS.exists())

    def test_producao_cria_registra_e_nao_duplica(self):
        api = ApiDeCadastro()
        [r] = cc.cadastrar([LINHA], api, modo_teste=False)
        self.assertEqual((r["situacao"], r["colaborador_id"]), ("criado", "846"))
        self.assertEqual(api.criados[0]["cpf"], "10020030088")
        [r2] = cc.cadastrar([LINHA], api, modo_teste=False)
        self.assertEqual((r2["situacao"], r2["colaborador_id"]), ("ja_criado", "846"))
        self.assertEqual(len(api.criados), 1)

    def test_codigo_do_cargo_informado_tem_prioridade(self):
        [r] = cc.cadastrar([LINHA | {"job_title_id": "77", "tipo": "OWNER"}], ApiDeCadastro(), modo_teste=True)
        self.assertEqual(r["corpo"]["affiliation"], {"companyId": 618, "jobTitleId": 77, "type": "OWNER"})

    def test_codigo_da_unidade_da_planilha_tem_prioridade(self):
        linha = LINHA | {"cnpj": "45723174000110", "unidade_id": "991"}
        [r] = cc.cadastrar([linha], ApiDeCadastro(), modo_teste=True)
        self.assertEqual(r["corpo"]["affiliation"]["companyId"], 991)

    def test_sem_unidade_ou_cargo_nao_vai_para_a_sults(self):
        api = ApiDeCadastro()
        [r] = cc.cadastrar([LINHA | {"cnpj": "45723174000110", "cargo": "Cargo novo"}], api, modo_teste=False)
        self.assertEqual(r["situacao"], "invalido")
        self.assertIn("loja sem código", r["detalhe"])
        self.assertIn("cargo 'Cargo novo'", r["detalhe"])
        self.assertEqual(api.criados, [])

    def test_dados_ruins_sao_explicados(self):
        [r] = cc.cadastrar([LINHA | {"cpf": "111.111.111-11"}], ApiDeCadastro(), modo_teste=True)
        self.assertIn("CPF inválido", r["detalhe"])
        [r] = cc.cadastrar([LINHA | {"cpf": "200.300.400-94", "celular": "1133334444"}], ApiDeCadastro(), True)
        self.assertIn("celular", r["detalhe"])

    def test_cpf_repetido_na_lista(self):
        res = cc.cadastrar([LINHA, LINHA | {"id_pedido": "39"}], ApiDeCadastro(), modo_teste=True)
        self.assertEqual([r["situacao"] for r in res], ["teste", "invalido"])

    def test_incerto_e_conferido_antes_de_repetir(self):
        def falha(corpo):
            raise sults_api.ApiResultadoIncerto("POST ...: HTTP 502", 502)
        [r] = cc.cadastrar([LINHA], ApiDeCadastro(criar=falha), modo_teste=False)
        self.assertEqual(r["situacao"], "incerto")
        api = ApiDeCadastro(colaboradores=[{"id": 900, "name": "FULANO DE TAL EXEMPLO"}])
        [r2] = cc.cadastrar([LINHA], api, modo_teste=False)
        self.assertEqual((r2["situacao"], r2["colaborador_id"]), ("ja_criado", "900"))
        self.assertEqual(api.criados, [])

    def test_incerto_sem_cadastro_na_sults_tenta_de_novo(self):
        def falha(corpo):
            raise sults_api.ApiResultadoIncerto("POST ...: HTTP 502", 502)
        cc.cadastrar([LINHA], ApiDeCadastro(criar=falha), modo_teste=False)
        api = ApiDeCadastro(colaboradores=[{"id": 5, "name": "Outra Pessoa"}])
        [r] = cc.cadastrar([LINHA], api, modo_teste=False)
        self.assertEqual(r["situacao"], "criado")

    def test_erro_de_validacao_da_api(self):
        def recusa(corpo):
            raise sults_api.ApiErroValidacao("POST ...: 400 'cpf' already exists", 400)
        [r] = cc.cadastrar([LINHA], ApiDeCadastro(criar=recusa), modo_teste=False)
        self.assertEqual(r["situacao"], "erro")
        self.assertEqual(cc.ultimo_por_cpf("10020030088")["situacao"], "erro")

    def test_sem_permissao_vira_modulo_indisponivel(self):
        def proibido(corpo):
            raise sults_api.ApiSemPermissao("403", 403)
        with self.assertRaises(cc.ModuloIndisponivel):
            cc.cadastrar([LINHA], ApiDeCadastro(criar=proibido), modo_teste=False)

    def test_sincronizar_grava_unidades_e_cargos(self):
        api = ApiDeCadastro(unidades=[{"id": 700, "name": "Loja Nova",
                                       "registrations": [{"type": "BR_CNPJ", "value": "45723174000110"}]}],
                            cargos=[{"id": 60, "name": "Caixa", "active": True}])
        self.assertEqual(cc.sincronizar(api), {"unidades": 2, "cargos": 1})
        self.assertEqual(cc.ler_unidades()["45723174000110"]["unidade_id"], "700")
        self.assertEqual(cc.ler_cargos(), {"caixa": "60"})

    def test_sincronizar_com_modulo_fora(self):
        api = ApiDeCadastro(unidades=sults_api.ApiIndisponivel("502", 502))
        with self.assertRaises(cc.ModuloIndisponivel):
            cc.sincronizar(api)


if __name__ == "__main__":
    unittest.main()
