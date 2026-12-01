# -*- coding: utf-8 -*-
"""
Testes da abertura de chamados "Solicitação de Criação de Usuário" (API v2: POST /chamados/ticket/add).
Nenhum teste acessa a SULTS real: as respostas HTTP são simuladas.

    ..\\.venv\\Scripts\\python -m unittest tests.test_abertura_chamados -v
"""
import json
import logging
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import requests

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import sults_api  # noqa: E402
import abertura_chamados as ac  # noqa: E402

for _h in list(logging.getLogger().handlers):  # não escrever no log diário real
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

TOKEN = "TOKEN-SECRETO-v2-NAO-PODE-VAZAR"
PEDIDO = {"id_pedido": "1001", "nome": "Fulano de Tal Exemplo", "cpf": "100.200.300-88", "telefone": "(11) 98765-4321",
          "cargo": "Vendedor(a)", "cnpj": "11.222.333/0001-81", "diretor": "Diretor Exemplo",
          "visao": "Colaborador - Universidade Diniz"}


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


class TestCorpoChamado(unittest.TestCase):
    def test_obrigatorios_e_opcionais(self):
        corpo = sults_api.SultsAPI.corpo_chamado(57, " Título ", "<p>Olá</p>", "ADMIN_TO_ADMIN", assunto_id="9",
                                                 departamento_destino_id=16, responsavel_id=None, unidade_id="")
        self.assertEqual(corpo, {"requesterUserId": 57, "subject": "Título", "direction": "ADMIN_TO_ADMIN",
                                 "messageHtml": "<p>Olá</p>", "categoryId": 9, "inboundDepartmentId": 16})

    def test_prazo_em_utc_iso(self):
        brasilia = timezone.utc.__class__(__import__("datetime").timedelta(hours=-3))
        corpo = sults_api.SultsAPI.corpo_chamado(57, "T", "<p>x</p>", "COMPANY_TO_ADMIN",
                                                 prazo_utc=datetime(2026, 10, 7, 18, 0, tzinfo=brasilia))
        self.assertEqual(corpo["dueDate"], "2026-10-07T21:00:00Z")

    def test_validacoes(self):
        with self.assertRaises(ValueError):
            sults_api.SultsAPI.corpo_chamado(57, "T", "<p>x</p>", "LOJA_PARA_TI")
        with self.assertRaises(ValueError):
            sults_api.SultsAPI.corpo_chamado(57, "  ", "<p>x</p>", "ADMIN_TO_ADMIN")
        with self.assertRaises(ValueError):
            sults_api.SultsAPI.corpo_chamado(57, "T", "<p> </p>", "ADMIN_TO_ADMIN")
        with self.assertRaises(ValueError):
            sults_api.SultsAPI.corpo_chamado("", "T", "<p>x</p>", "ADMIN_TO_ADMIN")
        with self.assertRaises(ValueError):  # prazo sem fuso
            sults_api.SultsAPI.corpo_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN", prazo_utc=datetime(2026, 1, 1))


class TestCriarChamado(unittest.TestCase):
    def test_envia_post_e_devolve_id(self):
        api, sessao = api_falsa([RespostaFalsa(200, {"id": 4127})])
        novo = api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN", assunto_id=9)
        self.assertEqual(novo, 4127)
        c = sessao.chamadas[0]
        self.assertEqual((c["metodo"], c["url"]), ("POST", "https://api.sults.com.br/api/v2/chamados/ticket/add"))
        self.assertEqual(c["corpo"]["categoryId"], 9)

    def test_5xx_nao_repete_e_fica_incerto(self):
        api, sessao = api_falsa([RespostaFalsa(502), RespostaFalsa(200, {"id": 1})])
        with self.assertRaises(sults_api.ApiResultadoIncerto) as ctx:
            api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN")
        self.assertEqual(len(sessao.chamadas), 1)  # nenhuma 2ª tentativa: evitaria chamado duplicado
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_falha_de_rede_nao_repete(self):
        api, sessao = api_falsa([requests.ConnectionError("x"), RespostaFalsa(200, {"id": 1})])
        with self.assertRaises(sults_api.ApiResultadoIncerto):
            api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN")
        self.assertEqual(len(sessao.chamadas), 1)

    def test_429_repete_porque_nada_foi_gravado(self):
        api, sessao = api_falsa([RespostaFalsa(429), RespostaFalsa(200, {"id": 77})])
        self.assertEqual(api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN"), 77)
        self.assertEqual(len(sessao.chamadas), 2)

    def test_400_e_erro_de_validacao(self):
        api, _ = api_falsa([RespostaFalsa(400, {"error": "categoryId inválido"})])
        with self.assertRaises(sults_api.ApiErroValidacao) as ctx:
            api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN", assunto_id=999)
        self.assertIn("categoryId", str(ctx.exception))

    def test_resposta_sem_id_e_incerta(self):
        api, _ = api_falsa([RespostaFalsa(200, {})])
        with self.assertRaises(sults_api.ApiResultadoIncerto):
            api.criar_chamado(57, "T", "<p>x</p>", "ADMIN_TO_ADMIN")

    def test_leituras_continuam_repetindo_no_5xx(self):
        api, sessao = api_falsa([RespostaFalsa(503), RespostaFalsa(200, [])])
        self.assertEqual(api.timeline(1), [])
        self.assertEqual(len(sessao.chamadas), 2)


class TestMensagem(unittest.TestCase):
    def test_mesmo_modelo_do_formulario_e_leitura_de_volta(self):
        html = ac.mensagem_do_pedido(PEDIDO)
        self.assertIn('<span style="font-weight:bold;">CPF do colaborador</span> <br/> 10020030088', html)
        self.assertEqual(sults_api.extrair_campo(html, "CPF do colaborador"), "10020030088")
        self.assertEqual(sults_api.extrair_campo(html, "CNPJ da loja"), "11222333000181")
        self.assertEqual(sults_api.extrair_campo(html, "Nome completo do colaborador"), "FULANO DE TAL EXEMPLO")
        self.assertIn(ac.PERGUNTA_VISAO, html)

    def test_texto_e_escapado(self):
        html = sults_api.montar_mensagem_formulario([("Nome", "<script>alert(1)</script>")])
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_previa_mascara_o_cpf(self):
        self.assertIn("100.***.***-88", ac.mensagem_do_pedido(PEDIDO, mascarar=True))


class ApiDeAbertura:
    """Simula a API no nível dos métodos usados por abrir_chamados."""

    def __init__(self, existentes=None, criar=None):
        self.existentes = existentes or []
        self.criar = criar or (lambda **k: 5000)
        self.criados = []

    def listar_chamados(self, **filtros):
        return self.existentes

    def criar_chamado(self, **kw):
        novo = self.criar(**kw)
        self.criados.append(kw)
        return novo


class TestAbrirChamados(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pasta = Path(self.tmp.name)
        self.patches = [mock.patch.object(ac, "ARQ_ABERTOS", pasta / "chamados_abertos.csv"),
                        mock.patch.object(ac, "ARQ_UNIDADES", pasta / "unidades_sults.csv"),
                        mock.patch.object(ac, "DIRECAO", "ADMIN_TO_ADMIN"),
                        mock.patch.object(ac, "SOLICITANTE_ID", "57"),
                        mock.patch.object(ac, "CATEGORIA_ID", "9"),
                        mock.patch.object(ac, "DEPARTAMENTO_ID", "16"),
                        mock.patch.object(ac, "RESPONSAVEL_ID", ""),
                        mock.patch.object(ac, "PRAZO_HORAS", ""),
                        mock.patch("builtins.print")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_modo_teste_nao_cria_e_mostra_o_corpo(self):
        api = ApiDeAbertura()
        [r] = ac.abrir_chamados([PEDIDO], api, modo_teste=True)
        self.assertEqual(r["situacao"], "teste")
        self.assertEqual(api.criados, [])
        self.assertEqual(r["corpo"]["categoryId"], 9)
        self.assertEqual(r["corpo"]["inboundDepartmentId"], 16)
        self.assertNotIn("10020030088", r["corpo"]["messageHtml"])  # prévia com CPF mascarado
        self.assertFalse(ac.ARQ_ABERTOS.exists())

    def test_producao_cria_registra_e_nao_duplica(self):
        api = ApiDeAbertura()
        [r] = ac.abrir_chamados([PEDIDO], api, modo_teste=False)
        self.assertEqual((r["situacao"], r["chamado"]), ("aberto", "5000"))
        self.assertEqual(api.criados[0]["titulo"], "Solicitação de Criação de Usuário · Forms 1001")
        self.assertEqual(api.criados[0]["direcao"], "ADMIN_TO_ADMIN")
        [r2] = ac.abrir_chamados([PEDIDO], api, modo_teste=False)  # 2ª vez: já aberto
        self.assertEqual((r2["situacao"], r2["chamado"]), ("ja_aberto", "5000"))
        self.assertEqual(len(api.criados), 1)

    def test_existente_na_sults_nao_e_criado_de_novo(self):
        api = ApiDeAbertura(existentes=[{"id": 4200, "subject": "Solicitação de Criação de Usuário · Forms 1001"}])
        [r] = ac.abrir_chamados([PEDIDO], api, modo_teste=False)
        self.assertEqual((r["situacao"], r["chamado"]), ("ja_aberto", "4200"))
        self.assertEqual(api.criados, [])

    def test_incerto_e_conferido_antes_de_repetir(self):
        def falha(**k):
            raise sults_api.ApiResultadoIncerto("POST ...: HTTP 502", 502)
        [r] = ac.abrir_chamados([PEDIDO], ApiDeAbertura(criar=falha), modo_teste=False)
        self.assertEqual(r["situacao"], "incerto")
        # na execução seguinte a SULTS mostra que o chamado FOI criado: não cria outro
        api = ApiDeAbertura(existentes=[{"id": 4300, "subject": "Solicitação de Criação de Usuário · Forms 1001"}])
        [r2] = ac.abrir_chamados([PEDIDO], api, modo_teste=False)
        self.assertEqual((r2["situacao"], r2["chamado"]), ("ja_aberto", "4300"))
        self.assertEqual(api.criados, [])

    def test_pedido_invalido_nao_vai_para_a_sults(self):
        api = ApiDeAbertura()
        [r] = ac.abrir_chamados([PEDIDO | {"cpf": "111.111.111-11", "cnpj": "123"}], api, modo_teste=False)
        self.assertEqual(r["situacao"], "invalido")
        self.assertIn("CPF inválido", r["detalhe"])
        self.assertIn("CNPJ", r["detalhe"])
        self.assertEqual(api.criados, [])

    def test_loja_para_ti_exige_codigo_da_unidade(self):
        with mock.patch.object(ac, "DIRECAO", "COMPANY_TO_ADMIN"):
            [r] = ac.abrir_chamados([PEDIDO], ApiDeAbertura(), modo_teste=True)
            self.assertEqual(r["situacao"], "invalido")
            ac.ARQ_UNIDADES.write_text("cnpj;unidade_id;solicitante_id\n11222333000181;618;71\n", encoding="utf-8")
            [r] = ac.abrir_chamados([PEDIDO], ApiDeAbertura(), modo_teste=True)
            self.assertEqual(r["situacao"], "teste")
            self.assertEqual((r["corpo"]["companyId"], r["corpo"]["requesterUserId"]), (618, 71))

    def test_planilha_abre_em_nome_do_diretor_na_unidade_administrativa(self):
        class ApiComOrigem(ApiDeAbertura):
            def listar_chamados(self, **f):
                if f.get("id") == 4567:
                    return [{"id": 4567, "requesterUser": {"id": 300, "name": "Diretor Exemplo"}}]
                return []
        planilha = PEDIDO | {"id_pedido": "CH4567-L3", "diretor": ""}
        with mock.patch.object(ac, "DIRECAO", "COMPANY_TO_ADMIN"), \
                mock.patch.object(ac, "PLANILHA_SOLICITANTE_ID", "428"), \
                mock.patch.object(ac, "PLANILHA_UNIDADE_ID", "1080"):
            api = ApiComOrigem()
            [r] = ac.abrir_chamados([planilha], api, modo_teste=False)  # loja fora do mapa: não importa
            self.assertEqual(r["situacao"], "aberto")
            kw = api.criados[0]
            self.assertEqual((kw["solicitante_id"], kw["unidade_id"], kw["direcao"]), (428, 1080, "COMPANY_TO_ADMIN"))
            self.assertIn("DIRETOR EXEMPLO", kw["mensagem_html"])  # nome vindo do chamado de origem
            self.assertTrue(kw["titulo"].endswith("· Chamado 4567 L3"))
            # pedido do Forms continua exigindo a unidade da loja
            [r2] = ac.abrir_chamados([PEDIDO], api, modo_teste=True)
            self.assertEqual(r2["situacao"], "invalido")

    def test_planilha_sem_configuracao_segue_como_forms(self):
        planilha = PEDIDO | {"id_pedido": "CH4567-L3", "diretor": "Fulano Diretor"}
        with mock.patch.object(ac, "PLANILHA_SOLICITANTE_ID", ""), mock.patch.object(ac, "PLANILHA_UNIDADE_ID", ""):
            corpo = ac.corpo_do_pedido(planilha, {})
        self.assertEqual((corpo["requesterUserId"], corpo["direction"]), (57, "ADMIN_TO_ADMIN"))
        self.assertNotIn("companyId", corpo)

    def test_erro_de_validacao_da_api_e_registrado(self):
        def recusa(**k):
            raise sults_api.ApiErroValidacao("POST ...: 400 categoryId inválido", 400)
        [r] = ac.abrir_chamados([PEDIDO], ApiDeAbertura(criar=recusa), modo_teste=False)
        self.assertEqual(r["situacao"], "erro")
        self.assertEqual(ac.ultimo_registro("1001")["situacao"], "erro")


class TestUnidades(unittest.TestCase):
    """Mapa CNPJ -> unidade da SULTS (COMPANY_TO_ADMIN): chamados aprendidos + Base SULTS."""

    def test_cnpj_valido(self):
        self.assertTrue(ac.cnpj_valido("11.222.333/0001-81"))
        for ruim in ("99999999999999", "11222333000182", "123", ""):
            self.assertFalse(ac.cnpj_valido(ruim))

    def test_base_vence_o_chamado_e_cnpj_invalido_sai(self):
        aprendidas = {"11222333000181": {"cnpj": "11222333000181", "unidade_id": "717", "solicitante_id": "900"},
                      "99999999999999": {"cnpj": "99999999999999", "unidade_id": "1080", "solicitante_id": "901"},
                      "11444777000161": {"cnpj": "11444777000161", "unidade_id": "50", "solicitante_id": "902"}}
        base = {"11222333000181": {"unidade_id": "1075", "nome_unidade": "Loja A"},
                "11444777000161": {"unidade_id": "50", "nome_unidade": "Loja B"}}
        u = ac.juntar_unidades(aprendidas, base)
        self.assertNotIn("99999999999999", u)
        self.assertEqual((u["11222333000181"]["unidade_id"], u["11222333000181"]["solicitante_id"]), ("1075", ""))
        self.assertEqual((u["11444777000161"]["unidade_id"], u["11444777000161"]["solicitante_id"]), ("50", "902"))

    def test_le_a_exportacao_pessoas(self):
        from openpyxl import Workbook
        with tempfile.TemporaryDirectory() as d:
            wb = Workbook()
            ws = wb.active
            ws.append(["Unidade ID", "Unidade", "CNPJ", "Nome"])
            ws.append(["1075", "Loja A", "11.222.333/0001-81", "Pessoa 1"])
            ws.append(["1075", "Loja A", "11.222.333/0001-81", "Pessoa 2"])
            ws.append(["1080", "Teste", "99.999.999/9999-99", "Pessoa 3"])
            # dono de várias lojas: ids e CNPJs na mesma ordem; a pessoa de uma loja só vence
            ws.append(["50,1076", "11444777000161,11222333000181", "11444777000161,11222333000181", "Pessoa 4"])
            ws.append(["1077", "Loja C", "3442404000123", "Pessoa 5"])  # zero da frente perdido (CNPJ válido)
            wb.save(Path(d) / "Base_SULTS_2026-11-09_Pessoas.xlsx")
            self.assertEqual(ac.unidades_da_base(Path(d)),
                             {"11222333000181": {"unidade_id": "1075", "nome_unidade": "Loja A"},
                              "11444777000161": {"unidade_id": "50", "nome_unidade": ""},
                              "03442404000123": {"unidade_id": "1077", "nome_unidade": "Loja C"}})
            self.assertEqual(ac.unidades_da_base(Path(d) / "nao_existe"), {})

    def test_company_to_admin_usa_a_unidade_no_corpo(self):
        unidades = {"11222333000181": {"unidade_id": "1075", "solicitante_id": ""}}
        with mock.patch.object(ac, "DIRECAO", "COMPANY_TO_ADMIN"), mock.patch.object(ac, "SOLICITANTE_ID", "57"):
            corpo = ac.corpo_do_pedido(PEDIDO, unidades)
            self.assertEqual((corpo["direction"], corpo["companyId"], corpo["requesterUserId"]),
                             ("COMPANY_TO_ADMIN", 1075, 57))
            self.assertIn("rode 'aprender-unidades'", " ".join(ac.problemas_do_pedido(PEDIDO, {})))


if __name__ == "__main__":
    unittest.main()
