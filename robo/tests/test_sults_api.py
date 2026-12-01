# -*- coding: utf-8 -*-
"""
Testes do modo API (v3.0). Nenhum teste acessa a SULTS real: as respostas HTTP são simuladas.

Rodar (na pasta do projeto):
    ..\\.venv\\Scripts\\python -m unittest -v
"""
import csv
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import sults_api  # noqa: E402
import agente_inativacao_sults as ag  # noqa: E402

# Os testes não devem escrever no log diário real do robô
for _h in list(logging.getLogger().handlers):
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

TOKEN = "TOKEN-SECRETO-v2-NAO-PODE-VAZAR"
HTML_429 = object()  # marca de "corpo em HTML" (json() falha)


# ---------------------------------------------------------------------------
# Simuladores de HTTP
# ---------------------------------------------------------------------------
class RespostaFalsa:
    def __init__(self, status, corpo=None):
        self.status_code = status
        self._corpo = corpo

    def json(self):
        if self._corpo is HTML_429:
            raise ValueError("corpo em HTML")
        return self._corpo


class SessaoFalsa:
    """Devolve as respostas na ordem e guarda cada requisição feita."""

    def __init__(self, respostas):
        self.headers = {}
        self.respostas = list(respostas)
        self.chamadas = []

    def request(self, metodo, url, params=None, data=None, headers=None, timeout=None):
        self.chamadas.append({"metodo": metodo, "url": url, "params": dict(params or {}), "data": data,
                              "headers": dict(headers or {}), "timeout": timeout})
        return self.respostas.pop(0)


def criar_api(respostas, **extra):
    sessao = SessaoFalsa(respostas)
    esperas = []
    api = sults_api.SultsAPI(TOKEN, 55, sessao=sessao, dormir=esperas.append, intervalo=0, **extra)
    return api, sessao, esperas


# ---------------------------------------------------------------------------
# 1. Cliente da API
# ---------------------------------------------------------------------------
class TestSultsAPI(unittest.TestCase):

    def test_paginacao_ate_lista_vazia(self):
        api, sessao, _ = criar_api([
            RespostaFalsa(200, [{"id": 1}, {"id": 2}]),
            RespostaFalsa(200, [{"id": 3}, {"id": 4}]),
            RespostaFalsa(200, []),
        ])
        api.POR_PAGINA = 2  # páginas pequenas para o teste
        chamados = api.listar_chamados(categoryId=23)
        self.assertEqual([c["id"] for c in chamados], [1, 2, 3, 4])
        self.assertEqual([c["params"]["page"] for c in sessao.chamadas], [0, 1, 2])

    def test_paginacao_para_na_pagina_incompleta(self):
        api, sessao, _ = criar_api([RespostaFalsa(200, [{"id": 1}])])
        self.assertEqual(len(api.listar_chamados()), 1)
        self.assertEqual(len(sessao.chamadas), 1)

    def test_429_seguido_de_sucesso(self):
        api, sessao, esperas = criar_api([RespostaFalsa(429, HTML_429), RespostaFalsa(200, [])])
        self.assertEqual(api.listar_chamados(), [])
        self.assertEqual(len(sessao.chamadas), 2)
        self.assertEqual(esperas, [1])  # esperou 1 s antes de repetir

    def test_5xx_esgotado_vira_api_indisponivel(self):
        api, sessao, esperas = criar_api([RespostaFalsa(503, None) for _ in range(5)])
        with self.assertRaises(sults_api.ApiIndisponivel):
            api.timeline(2694)
        self.assertEqual(len(sessao.chamadas), 5)
        self.assertEqual(esperas, [1, 2, 4, 8])

    def test_401_sem_retentativa(self):
        api, sessao, esperas = criar_api([RespostaFalsa(401, {"error": "Acesso não autorizado."})])
        with self.assertRaises(sults_api.ApiTokenInvalido):
            api.listar_chamados()
        self.assertEqual(len(sessao.chamadas), 1)
        self.assertEqual(esperas, [])

    def test_400_e_404_sem_retentativa(self):
        api, sessao, _ = criar_api([RespostaFalsa(400, {"error": "Campo ticketId inválido"})])
        with self.assertRaises(sults_api.ApiErroValidacao):
            api.concluir(1)
        api, sessao2, _ = criar_api([RespostaFalsa(404, {"error": "x"})])
        with self.assertRaises(sults_api.ApiNaoEncontrado):
            api.timeline(1)
        self.assertEqual((len(sessao.chamadas), len(sessao2.chamadas)), (1, 1))

    def test_token_nunca_aparece_no_log_nem_no_erro(self):
        api, sessao, _ = criar_api([RespostaFalsa(429, HTML_429) for _ in range(5)])
        with self.assertLogs("sentinela-sults.api", level="DEBUG") as capturado:
            with self.assertRaises(sults_api.ApiIndisponivel) as erro:
                api.listar_chamados(categoryId=23)
        tudo = "\n".join(capturado.output) + str(erro.exception) + repr(erro.exception) + repr(api)
        self.assertNotIn(TOKEN, tudo)
        self.assertIn("token=***", repr(api))
        # e o token vai só no cabeçalho, SEM "Bearer"
        self.assertEqual(sessao.headers["Authorization"], TOKEN)

    def test_montagem_dos_filtros(self):
        self.assertEqual(
            sults_api.SultsAPI.montar_filtros(categoryId=23, status=["NEW", "IN_PROGRESS", "AWAITING_ASSIGNEE"],
                                              assigneeUserId=None, id=""),
            {"categoryId": 23, "status": "NEW,IN_PROGRESS,AWAITING_ASSIGNEE"},
        )
        api, sessao, _ = criar_api([RespostaFalsa(200, [])])
        api.listar_chamados(categoryId=23, status="NEW,IN_PROGRESS,AWAITING_ASSIGNEE", assigneeUserId=55)
        self.assertEqual(sessao.chamadas[0]["params"], {"categoryId": 23, "status": "NEW,IN_PROGRESS,AWAITING_ASSIGNEE",
                                                        "assigneeUserId": 55, "page": 0})
        self.assertTrue(sessao.chamadas[0]["url"].endswith("/api/v2/chamados/ticket/list"))
        self.assertEqual(sessao.chamadas[0]["timeout"], 30)

    def test_adicionar_interacao_corpo_e_status(self):
        api, sessao, _ = criar_api([RespostaFalsa(200, {"id": 9812})])
        self.assertEqual(api.adicionar_interacao(2694, "<p>ok</p>", privada=True, status="RESOLVED"), 9812)
        req = sessao.chamadas[0]
        self.assertEqual(req["metodo"], "POST")
        self.assertEqual(req["headers"]["Content-Type"], "application/json;charset=UTF-8")
        self.assertEqual(json.loads(req["data"].decode("utf-8")),
                         {"ticketId": 2694, "actionUserId": 55, "messageHtml": "<p>ok</p>", "private": True,
                          "status": "RESOLVED"})
        with self.assertRaises(ValueError):  # CLOSED não é aceito pela API
            api.adicionar_interacao(2694, "<p>x</p>", privada=True, status="CLOSED")

    def test_ritmo_minimo_entre_requisicoes(self):
        # leituras do relógio: 1ª requisição (0,0); 2ª requisição chega 0,1 s depois e, após a espera, 0,5
        relogio = iter([0.0, 0.1, 0.5])
        sessao, esperas = SessaoFalsa([RespostaFalsa(200, []), RespostaFalsa(200, [])]), []
        api = sults_api.SultsAPI(TOKEN, 55, sessao=sessao, dormir=esperas.append, relogio=lambda: next(relogio))
        api.timeline(1)
        api.timeline(1)
        self.assertAlmostEqual(esperas[0], 0.4)  # completou os 0,5 s


# ---------------------------------------------------------------------------
# 2. Extração do CPF do messageHtml
# ---------------------------------------------------------------------------
class TestExtracaoCPF(unittest.TestCase):

    def test_cpf_do_message_html(self):
        html = "<p><b>CPF do colaborador</b><br>10020030088</p><p>1/1 Visto 07/10/2026</p>"
        self.assertEqual(sults_api.extrair_campo(html, "CPF do colaborador"), "10020030088")

    def test_formulario_completo_da_timeline(self):
        eventos = [
            {"createdAt": "2026-11-18T13:50:00Z", "type": "ASSIGNEE_CHANGED"},
            {"createdAt": "2026-11-18T13:44:00Z", "type": "COMMENT", "comment": {"messageHtml":
                "<p><b>CNPJ da loja</b><br>11222333000181</p><p><b>Nome completo do colaborador</b><br>"
                "Jenifer Isabel de Almeida</p><p><b>CPF do colaborador:</b><br>200.300.400-94</p>"}},
        ]
        self.assertEqual(sults_api.extrair_dados_formulario(eventos),
                         [{"cpf": "200.300.400-94", "nome": "Jenifer Isabel de Almeida", "cnpj": "11222333000181"}])
        self.assertEqual(ag.normalizar_cpf("200.300.400-94"), "20030040094")

    def test_sem_cpf_na_timeline(self):
        self.assertEqual(sults_api.extrair_dados_formulario([{"comment": {"messageHtml": "<p>Olá</p>"}}]), [])


class TestRespostaDoSolicitante(unittest.TestCase):
    """Chamado 'Aguardando solicitante': o CPF corrigido vem numa resposta em texto livre."""
    FORM = {"createdAt": "2026-12-01T10:00:00", "user": {"id": 9},
            "comment": {"messageHtml": "<p><b>Nome completo do colaborador</b><br>Jenifer Isabel de Almeida</p>"
                                       "<p><b>CPF do colaborador</b><br>200.300.400-95</p>"}}
    PEDIDO = {"createdAt": "2026-12-01T11:00:00", "user": {"id": 55},
              "comment": {"messageHtml": "<p>CPF inválido: 200.***.***-95. Responda com o CPF correto</p>"}}

    def _resposta(self, texto, quando="2026-12-01T12:00:00", privada=False, autor=9):
        return {"createdAt": quando, "user": {"id": autor}, "comment": {"messageHtml": texto, "private": privada}}

    def test_resposta_com_cpf_vale(self):
        eventos = [self.FORM, self.PEDIDO, self._resposta("<p>Segue o CPF correto: 200.300.400-94</p>")]
        with mock.patch.object(ag, "SULTS_API_USUARIO_ID", "55"):
            self.assertEqual(ag.cpf_da_resposta(eventos), ("20030040094", "2026-12-01T12:00:00"))

    def test_resposta_mais_recente_vence(self):
        eventos = [self.FORM, self._resposta("20030040094"), self._resposta("cpf 52998224725", "2026-12-01T13:00")]
        with mock.patch.object(ag, "SULTS_API_USUARIO_ID", "55"):
            self.assertEqual(ag.cpf_da_resposta(eventos)[0], "52998224725")

    def test_ignora_robo_privada_cpf_invalido_e_antes_do_formulario(self):
        eventos = [self._resposta("20030040094", "2026-12-01T09:00"), self.FORM,
                   self._resposta("20030040094", autor=55), self._resposta("20030040094", privada=True),
                   self._resposta("CPF 200.300.400-95 (mesmo de antes, inválido)")]
        with mock.patch.object(ag, "SULTS_API_USUARIO_ID", "55"):
            self.assertEqual(ag.cpf_da_resposta(eventos), (None, ""))

    def test_dois_cpfs_na_resposta_para(self):
        eventos = [self.FORM, self._resposta("20030040094 ou 52998224725")]
        with mock.patch.object(ag, "SULTS_API_USUARIO_ID", "55"), self.assertRaises(ag.ParadaControlada):
            ag.cpf_da_resposta(eventos)

    def test_captar_usa_cpf_da_resposta(self):
        api = mock.MagicMock()
        api.timeline.return_value = [self.FORM, self._resposta("CPF correto 200.300.400-94")]
        with mock.patch.multiple(ag, SULTS_API_USUARIO_ID="55", CONFERIR_NOME=True):
            dados, origem = ag.captar_dados_api_ou_tela(api, mock.MagicMock(), "100")
        self.assertEqual((dados["cpf"], dados["nome"], origem), ("20030040094", "Jenifer Isabel de Almeida", "api"))

    def test_status_aguardando_solicitante_pelo_ambiente(self):
        import importlib
        import os
        with mock.patch.dict(os.environ, {"INCLUIR_AGUARDANDO_SOLICITANTE": "true"}):
            m = importlib.reload(ag)
            self.assertIn("AWAITING_REQUESTER", m.STATUS_BUSCA_API)
        with mock.patch.dict(os.environ, {"INCLUIR_AGUARDANDO_SOLICITANTE": "false"}):
            m = importlib.reload(ag)
            self.assertEqual(m.STATUS_BUSCA_API, "NEW,IN_PROGRESS,AWAITING_ASSIGNEE")


# ---------------------------------------------------------------------------
# 3. Agente: escolha do modo, busca, fechamento e rastreabilidade
# ---------------------------------------------------------------------------
API_COMPLETA = dict(USAR_API=True, SULTS_API_TOKEN=TOKEN, SULTS_API_USUARIO_ID="55",
                    SULTS_CATEGORIA_INATIVACAO_ID="23")


class TestModoDoAgente(unittest.TestCase):

    def _executar(self, **config):
        """Roda executar() com o navegador e os ciclos simulados."""
        playwright = mock.MagicMock()
        with mock.patch.multiple(ag, USUARIO="robo", SENHA="x", MANTER_ABERTO=False, **config), \
                mock.patch.object(ag, "sync_playwright", return_value=playwright), \
                mock.patch.object(ag, "ciclo", return_value="fim") as ciclo, \
                mock.patch.object(ag, "ciclo_api", return_value="ok") as ciclo_api, \
                mock.patch.object(ag, "criar_api") as criar_api, \
                mock.patch.object(sults_api, "SultsAPI") as classe_api:
            codigo = ag.executar()
        return codigo, ciclo, ciclo_api, criar_api, classe_api, playwright

    def test_usar_api_false_usa_exatamente_o_fluxo_de_hoje(self):
        codigo, ciclo, ciclo_api, criar_api, classe_api, _ = self._executar(USAR_API=False)
        self.assertEqual(codigo, 0)
        ciclo.assert_called_once()          # fluxo navegador de sempre
        ciclo_api.assert_not_called()
        criar_api.assert_not_called()
        classe_api.assert_not_called()      # nenhuma conexão com a API

    def test_config_incompleta_volta_para_o_navegador(self):
        for falta in ("SULTS_API_TOKEN", "SULTS_API_USUARIO_ID", "SULTS_CATEGORIA_INATIVACAO_ID"):
            with self.subTest(falta=falta):
                config = API_COMPLETA | {falta: ""}
                with mock.patch.multiple(ag, **config):
                    modo, motivo = ag.modo_ativo()
                self.assertEqual(modo, "navegador")
                self.assertIn(falta, motivo)
                self.assertNotIn(TOKEN, motivo)
        with mock.patch.multiple(ag, **API_COMPLETA):
            self.assertEqual(ag.modo_ativo()[0], "api")

    def test_modo_api_com_lista_vazia_nao_abre_o_navegador(self):
        api = mock.MagicMock()
        api.listar_chamados.return_value = []
        with mock.patch.multiple(ag, USUARIO="robo", SENHA="x", **API_COMPLETA), \
                mock.patch.object(ag, "criar_api", return_value=api), \
                mock.patch.object(ag, "sync_playwright") as playwright:
            self.assertEqual(ag.executar(), 0)
        playwright.assert_not_called()

    def test_busca_prefere_os_do_robo_e_ignora_outros_responsaveis(self):
        api = mock.MagicMock()
        api.listar_chamados.return_value = [
            {"id": 30, "openedAt": "2026-11-18T10:00:00Z", "assigneeUser": None},             # Fila
            {"id": 31, "openedAt": "2026-11-17T10:00:00Z", "assigneeUser": {"id": 99}},       # outra pessoa
            {"id": 32, "openedAt": "2026-11-19T10:00:00Z", "assigneeUser": {"id": 55}},       # robô (mais novo)
            {"id": 33, "openedAt": "2026-11-16T10:00:00Z", "assigneeUser": {}},               # Fila (mais antigo)
        ]
        with mock.patch.multiple(ag, **API_COMPLETA):
            self.assertEqual(ag.buscar_chamado_api(api)["id"], 32)
            api.listar_chamados.return_value = api.listar_chamados.return_value[:2] + [api.listar_chamados.return_value[3]]
            self.assertEqual(ag.buscar_chamado_api(api)["id"], 33)  # sem os do robô: o mais antigo da Fila
        api.listar_chamados.assert_called_with(categoryId=23, status="NEW,IN_PROGRESS,AWAITING_ASSIGNEE")


class TestFechamentoDoChamado(unittest.TestCase):
    DADOS = {"cpf": "30040050009", "nome": "Fulana de Tal", "cnpj": "1"}

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.encerrados = self.pasta / "chamados_encerrados.csv"

    def _registrar(self, **config):
        api = mock.MagicMock()
        api.adicionar_interacao.return_value = 9812
        base = {"MODO_TESTE": False, "FECHAR_CHAMADO": "resolver", "ARQUIVO_ENCERRADOS": self.encerrados,
                "PASTA_HISTORICO": self.pasta}
        with mock.patch.multiple(ag, **(base | config)):
            reg = ag.registrar_no_chamado_api(api, "2694", self.DADOS, "20261124-101530-2694")
        return api, reg

    def _encerrados(self):
        if not self.encerrados.exists():
            return []
        with open(self.encerrados, encoding="utf-8-sig") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def test_modo_teste_nao_escreve_nada(self):
        api, reg = self._registrar(MODO_TESTE=True)
        api.adicionar_interacao.assert_not_called()
        api.concluir.assert_not_called()
        self.assertEqual(reg["chamado_fechado"], "nao")
        self.assertEqual(self._encerrados(), [])

    def test_fechar_nao_nao_escreve_nada(self):
        api, reg = self._registrar(FECHAR_CHAMADO="nao")
        api.adicionar_interacao.assert_not_called()
        self.assertEqual(reg, {"interacao_id": "", "chamado_fechado": "nao", "erro": ""})
        self.assertEqual(self._encerrados(), [])

    def test_resolver_envia_a_mensagem_de_encerramento(self):
        api, reg = self._registrar()
        args, kwargs = api.adicionar_interacao.call_args
        self.assertEqual(kwargs, {"privada": False, "status": "RESOLVED"})  # o solicitante vê a mensagem
        self.assertEqual(args[1], "<p>Informamos que a remoção do usuário foi realizada com sucesso no sistema "
                                  "SULTS.</p>")
        self.assertNotIn("30040050009", args[1])
        api.concluir.assert_not_called()
        self.assertEqual(reg, {"interacao_id": "9812", "chamado_fechado": "resolvido", "erro": ""})

    def test_chamado_encerrado_fica_registrado(self):
        self._registrar(FECHAR_CHAMADO="concluir")
        linhas = self._encerrados()
        self.assertEqual(len(linhas), 1)
        self.assertEqual({k: linhas[0][k] for k in ("chamado", "situacao", "cpf", "interacao_id", "id_tratamento",
                                                     "origem")},
                         {"chamado": "2694", "situacao": "concluido", "cpf": "30040050009", "interacao_id": "9812",
                          "id_tratamento": "20261124-101530-2694", "origem": "robo"})
        self._registrar()  # segundo encerramento: acrescenta, não apaga
        self.assertEqual(len(self._encerrados()), 2)

    def test_concluir(self):
        api, reg = self._registrar(FECHAR_CHAMADO="concluir")
        api.concluir.assert_called_once_with("2694")
        self.assertEqual(reg["chamado_fechado"], "concluido")

    def test_falha_da_api_nao_desfaz_e_informa_erro(self):
        api = mock.MagicMock()
        api.adicionar_interacao.side_effect = sults_api.ApiIndisponivel("POST x: 503 após 5 tentativas", 503, "x")
        with mock.patch.multiple(ag, MODO_TESTE=False, FECHAR_CHAMADO="concluir",
                                 ARQUIVO_ENCERRADOS=self.encerrados, PASTA_HISTORICO=self.pasta):
            reg = ag.registrar_no_chamado_api(api, "2694", self.DADOS, "id")
        self.assertTrue(reg["erro"].startswith("30º"))
        api.concluir.assert_not_called()
        self.assertEqual(self._encerrados(), [])  # não fechou: não registra como encerrado


class TestRastreabilidade(unittest.TestCase):

    def test_csv_antigo_e_colunas_novas(self):
        pasta = Path(tempfile.mkdtemp())
        arquivo = pasta / "rastreabilidade.csv"
        antigos = ["id_tratamento", "id_execucao", "chamado", "cpf", "cpf_formatado", "colaborador", "cnpj_loja",
                   "inicio", "fim", "tentativas", "resultado", "detalhe"]
        with open(arquivo, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(antigos)
            w.writerow(["A-1", "A", "2694", "10020030088", "100.200.300-88", "Teste", "1", "09/10/2026 10:15:38",
                        "09/10/2026 10:16:02", "1", "inativado", ""])
        with mock.patch.multiple(ag, ARQUIVO_RASTREIO=arquivo, PASTA_HISTORICO=pasta, ID_EXECUCAO="B"), \
                mock.patch.dict(ag._TRATAMENTOS, clear=True):
            antigas = ag._ler_rastreio()
            self.assertEqual((antigas[0]["modo"], antigas[0]["chamado_fechado"]), ("", ""))
            ag.armazenar_rastreio("3030", {"cpf": "20030040094", "nome": "X"}, modo="api", origem_cpf="api")
            ag.finalizar_rastreio("3030", None, "inativado", interacao_id="9812", chamado_fechado="resolvido",
                                  modo="api")
            linhas = ag._ler_rastreio()
        self.assertEqual(len(linhas), 2)
        self.assertEqual(linhas[0]["resultado"], "inativado")   # linha antiga preservada
        self.assertEqual({k: linhas[1][k] for k in ("modo", "origem_cpf", "interacao_id", "chamado_fechado")},
                         {"modo": "api", "origem_cpf": "api", "interacao_id": "9812", "chamado_fechado": "resolvido"})
        with open(arquivo, encoding="utf-8-sig") as f:
            self.assertTrue(f.readline().strip().endswith("modo;origem_cpf;interacao_id;chamado_fechado"))


if __name__ == "__main__":
    unittest.main()
