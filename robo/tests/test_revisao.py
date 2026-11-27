# -*- coding: utf-8 -*-
"""
Testes das correções de produção (revisão de 27/11/2026):
  - CPF inválido vindo da API -> parada clara (sem cair na leitura da tela)
  - chamado que já parou não trava a fila (vai para o fim)
  - pedir correção ao solicitante (Aguardando solicitante) respeita o MODO_TESTE
  - leitura do "CPF do colaborador" dentro de web components (shadow DOM), como na SULTS real
Nenhum teste acessa a SULTS real.
"""
import logging
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import agente_inativacao_sults as ag  # noqa: E402

for _h in list(logging.getLogger().handlers):
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

API_COMPLETA = dict(USAR_API=True, SULTS_API_TOKEN="x", SULTS_API_USUARIO_ID="55", SULTS_CATEGORIA_INATIVACAO_ID="23")


class TestCpfInvalido(unittest.TestCase):

    def test_cpf_invalido_na_api_para_com_mensagem_clara(self):
        api = mock.MagicMock()
        api.timeline.return_value = [{"createdAt": "1", "comment": {"messageHtml":
                                      "<b>CPF do colaborador</b><br>40050060008<br>"
                                      "<b>Nome completo do colaborador</b><br>Fulana"}}]
        pagina = mock.MagicMock()
        with mock.patch.object(ag, "captar_dados_chamado") as tela:
            with self.assertRaises(ag.ParadaControlada) as ctx:
                ag.captar_dados_api_ou_tela(api, pagina, "3037")
        tela.assert_not_called()
        self.assertIn("400.***.***-08", str(ctx.exception))
        self.assertIn("correção", str(ctx.exception))

    def test_cpf_valido_na_api_segue_normal(self):
        api = mock.MagicMock()
        api.timeline.return_value = [{"createdAt": "1", "comment": {"messageHtml":
                                      "<b>CPF do colaborador</b><br>20030040094<br>"
                                      "<b>Nome completo do colaborador</b><br>Fulana"}}]
        dados, origem = ag.captar_dados_api_ou_tela(api, mock.MagicMock(), "3030")
        self.assertEqual((dados["cpf"], origem), ("20030040094", "api"))


class TestFilaNaoTrava(unittest.TestCase):

    def test_chamado_que_parou_vai_para_o_fim(self):
        api = mock.MagicMock()
        api.listar_chamados.return_value = [
            {"id": 3037, "openedAt": "2026-11-18T19:44:46Z", "assigneeUser": {"id": 55}},  # mais antigo, parou
            {"id": 3040, "openedAt": "2026-11-20T10:00:00Z", "assigneeUser": {"id": 55}},
            {"id": 3050, "openedAt": "2026-11-15T10:00:00Z", "assigneeUser": None},        # Fila
        ]
        rastreio = [{"chamado": "3037", "resultado": "inativado"}, {"chamado": "3037", "resultado": "parada"}]
        with mock.patch.multiple(ag, **API_COMPLETA), mock.patch.object(ag, "_ler_rastreio", return_value=rastreio):
            self.assertEqual(ag.buscar_chamado_api(api)["id"], 3040)
            # se só sobrou o que parou, ele volta a ser tentado
            api.listar_chamados.return_value = api.listar_chamados.return_value[:1]
            self.assertEqual(ag.buscar_chamado_api(api)["id"], 3037)

    def test_chamado_corrigido_volta_a_ordem_normal(self):
        api = mock.MagicMock()
        api.listar_chamados.return_value = [
            {"id": 3037, "openedAt": "2026-11-18T19:44:46Z", "assigneeUser": {"id": 55}},
            {"id": 3040, "openedAt": "2026-11-20T10:00:00Z", "assigneeUser": {"id": 55}},
        ]
        rastreio = [{"chamado": "3037", "resultado": "parada"},
                    {"chamado": "3037", "resultado": "devolvido_ao_solicitante"}]
        with mock.patch.multiple(ag, **API_COMPLETA), mock.patch.object(ag, "_ler_rastreio", return_value=rastreio):
            self.assertEqual(ag.buscar_chamado_api(api)["id"], 3037)


class TestPedirCorrecao(unittest.TestCase):

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.patch = mock.patch.multiple(ag, ARQUIVO_RASTREIO=self.pasta / "r.csv", PASTA_HISTORICO=self.pasta,
                                         ID_EXECUCAO="T")
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_modo_teste_nao_envia(self):
        api = mock.MagicMock()
        with mock.patch.object(ag, "MODO_TESTE", True):
            self.assertEqual(ag.pedir_correcao_api(api, "3037", "Olá"), "")
        api.adicionar_interacao.assert_not_called()
        self.assertEqual(ag._ler_rastreio(), [])

    def test_envia_aguardando_solicitante_e_registra(self):
        api = mock.MagicMock()
        api.adicionar_interacao.return_value = 9100
        with mock.patch.object(ag, "MODO_TESTE", False):
            self.assertEqual(ag.pedir_correcao_api(api, "3037", "Olá!\nO CPF <x> é inválido."), "9100")
        args, kwargs = api.adicionar_interacao.call_args
        self.assertEqual(args[0], "3037")
        self.assertEqual(args[1], "<p>Olá!</p><p>O CPF &lt;x&gt; é inválido.</p>")
        self.assertEqual(kwargs, {"privada": False, "status": "AWAITING_REQUESTER"})
        linha = ag._ler_rastreio()[-1]
        self.assertEqual((linha["chamado"], linha["resultado"], linha["interacao_id"]),
                         ("3037", "devolvido_ao_solicitante", "9100"))


PAGINA_SHADOW = """
<html><body>
<swc-os-interacao id="host"></swc-os-interacao>
<script>
  const raiz = document.getElementById('host').attachShadow({mode: 'open'});
  raiz.innerHTML = `<div><b>CNPJ da loja</b><br>11222333000181</div>
     <inner-card id="card"></inner-card>`;
  const card = raiz.getElementById('card').attachShadow({mode: 'open'});
  card.innerHTML = `<div><b>Nome completo do colaborador</b><br>Ciclana Exemplo</div>
     <div><b>CPF do colaborador</b><br>20030040094</div>`;
</script></body></html>
"""


class TestShadowDom(unittest.TestCase):
    """A SULTS desenha o chamado em web components: o CPF fica dentro de shadow roots."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
            cls.pw = sync_playwright().start()
            cls.nav = cls.pw.chromium.launch(channel=ag.CANAL_NAVEGADOR or None, headless=True)
        except Exception as erro:  # noqa: BLE001
            raise unittest.SkipTest(f"navegador indisponível: {erro}")

    @classmethod
    def tearDownClass(cls):
        cls.nav.close()
        cls.pw.stop()

    def test_le_cpf_nome_e_cnpj_dentro_do_shadow_dom(self):
        page = self.nav.new_page()
        page.set_content(PAGINA_SHADOW)
        self.assertEqual(ag.valores_do_rotulo(page, "CPF do colaborador"), ["20030040094"])
        with mock.patch.object(ag, "TIMEOUT_MS", 3000):
            dados = ag.captar_dados_chamado(page)
        self.assertEqual(dados, {"cpf": "20030040094", "cpf_formatado": "200.300.400-94",
                                 "nome": "Ciclana Exemplo", "cnpj": "11222333000181"})
        page.close()

    def test_plano_b_pelo_locator(self):
        page = self.nav.new_page()
        page.set_content(PAGINA_SHADOW)
        self.assertEqual(ag.valores_pelo_texto(page, "CPF do colaborador"), ["20030040094"])
        page.close()


def pagina_fila(tipo: str) -> str:
    """Fila como na SULTS REAL (sonda somente leitura de 27/11/2026, chamado #3088):
    cada linha é um web component <swc-os-cardmode-ticketlist-list-card> com shadow DOM próprio, dentro da lista
    (também em shadow DOM); o nº é <swc-link href="/chamados/interacoes/N">#<!--lit-->N</swc-link> (texto partido)
    e o "Assumir" é <div class="custom-link btn">Assumir</div>.
    tipo: 'real' (div, como na SULTS) | 'button' | 'componente' (web component com <button> no shadow)."""
    botao = {
        "real": "<div class='custom-link btn' onclick='window.assumido = this.dataset.n' data-n='${n}'>Assumir</div>",
        "button": "<button onclick='window.assumido = this.dataset.n' data-n='${n}'>Assumir</button>",
        "componente": "<swc-button data-n='${n}'></swc-button>",
    }[tipo]
    return """<html><body style="margin:0">
      <div style="position:fixed;left:0;top:0;width:78px;height:100%"><span>Recebido</span> <span>(8)</span>
        <div><span>Fila</span> <span>(2)</span></div></div>
      <style>.x { color: #5959; }</style>
      <swc-os-cardmode-ticketlist-list id="lista" style="display:block;margin-left:80px;padding-top:80px">
      </swc-os-cardmode-ticketlist-list>
      <script>
        customElements.define('swc-button', class extends HTMLElement {
          connectedCallback() {
            const r = this.attachShadow({mode: 'open'});
            r.innerHTML = '<button>Assumir</button>';
            r.querySelector('button').onclick = () => window.assumido = this.dataset.n;
          }
        });
        customElements.define('swc-link', class extends HTMLElement {});
        customElements.define('swc-os-cardmode-ticketlist-list-card', class extends HTMLElement {
          connectedCallback() {
            const n = this.dataset.n;
            this.attachShadow({mode: 'open'}).innerHTML = `<div style="display:flex;height:80px">
              <div style="width:70px;padding:6px"><swc-link class="custom-link" href="/chamados/interacoes/${n}">#<!--?lit$1$-->${n}</swc-link>
                <br>BOTAO</div>
              <div style="width:300px">diretor teste<br>oticas diniz</div>
              <div><b>Solicitação: Solicitação de inativação de Usuário</b><br>Departamento: Tecnologia</div></div>`
              .replace('BOTAO', `__BOTAO__`);
          }
        });
        document.getElementById('lista').attachShadow({mode: 'open'}).innerHTML =
          ['3088', '3091'].map(n => `<swc-os-cardmode-ticketlist-list-card data-n="${n}"></swc-os-cardmode-ticketlist-list-card>`).join('');
      </script></body></html>""".replace("__BOTAO__", botao)


class TestAssumirNaFila(unittest.TestCase):
    """Passo 12: 'Assumir' da linha certa na Fila, dentro do shadow DOM (erro de 27/11/2026, chamado #3088)."""

    @classmethod
    def setUpClass(cls):
        TestShadowDom.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        cls.nav.close()
        cls.pw.stop()

    def _pagina(self, tipo):
        page = self.nav.new_page(viewport={"width": 1400, "height": 800})
        page.set_content(pagina_fila(tipo))
        return page

    def test_js_acha_a_linha_e_o_assumir_do_chamado(self):
        for tipo in ("real", "button", "componente"):
            with self.subTest(tipo=tipo):
                page = self._pagina(tipo)
                info = page.evaluate(ag.JS_LINHA_DO_CHAMADO, "3091")
                self.assertTrue(info and info["temAssumir"], info)
                self.assertIn("3091", info["texto"])
                self.assertNotIn("3088", info["texto"])
                with mock.patch.object(ag, "esperar"):
                    ag.clicar_assumir_marcado(page)
                self.assertEqual(page.evaluate("window.assumido"), "3091")
                page.close()

    def test_plano_b_pela_posicao(self):
        for tipo in ("real", "button", "componente"):
            with self.subTest(tipo=tipo):
                page = self._pagina(tipo)
                with mock.patch.object(ag, "esperar"):
                    self.assertTrue(ag.clicar_assumir_por_posicao(page, "3088"))
                self.assertEqual(page.evaluate("window.assumido"), "3088")
                with mock.patch.object(ag, "esperar"):
                    self.assertFalse(ag.clicar_assumir_por_posicao(page, "9999"))
                page.close()

    def _pagina_com_sim(self, sim_na_frente: bool):
        """Depois do Assumir: um "Sim" (div s-custom-btn) COBERTO pelo painel do chamado (caso real de
        27/11/2026) ou uma confirmação de verdade, na frente de tudo."""
        page = self._pagina("real")
        page.evaluate("""(frente) => {
            const sim = document.createElement('div');
            sim.className = 's-custom-btn s-custom-btn-blue unselectable';
            sim.textContent = 'Sim';
            sim.style.cssText = 'position:fixed;top:200px;left:400px;width:80px;height:30px;' + (frente ? 'z-index:20' : '');
            sim.onclick = () => window.simClicado = true;
            document.body.appendChild(sim);
            if (!frente) {
                const painel = document.createElement('div');
                painel.className = 'os-panel';
                painel.style.cssText = 'position:fixed;inset:0;background:rgba(255,255,255,.9);z-index:10';
                painel.textContent = 'Solicitação: Solicitação de inativação de Usuário';
                document.body.appendChild(painel);
            }
        }""", sim_na_frente)
        return page

    def test_sim_coberto_nao_trava_nem_e_clicado(self):
        page = self._pagina_com_sim(sim_na_frente=False)
        inicio = time.monotonic()
        with mock.patch.object(ag, "esperar"):
            ag.confirmar_sim_se_houver(page)
        self.assertLess(time.monotonic() - inicio, 10)
        self.assertIsNone(page.evaluate("window.simClicado"))
        page.close()

    def test_confirmacao_de_verdade_e_clicada(self):
        page = self._pagina_com_sim(sim_na_frente=True)
        with mock.patch.object(ag, "esperar"):
            ag.confirmar_sim_se_houver(page)
        self.assertTrue(page.evaluate("window.simClicado"))
        page.close()

    def test_primeira_linha_da_fila(self):
        page = self._pagina("real")
        info = page.evaluate(ag.JS_PRIMEIRA_LINHA)
        self.assertEqual((info["numero"], info["temAssumir"]), ("3088", True))
        self.assertTrue(ag.eh_inativacao(info["texto"]))
        page.close()


if __name__ == "__main__":
    unittest.main()
