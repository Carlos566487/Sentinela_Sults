# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Agente de automação SULTS - Chamados de "Inativação de Usuários"

Sequência executada:
  1  - Abrir o navegador Edge
  2  - Abrir https://oticasdiniz.sults.com.br/
  3  - Digitar usuário
  4  - Digitar senha
  6  - Clicar em "Entrar"
  5  - Clicar na opção "Aplicativos" (canto esquerdo da tela)
       (ordem 6 -> 5 mantida conforme ajuste validado em produção)
  7  - Clicar no ícone "Chamados"
  8  - Verificar a 4ª opção "Fila"
        8.1 - contador != 0 -> clicar em "Fila" e ir para o passo 11
        8.2 - contador == 0 -> ir para o passo 9
  9  - Verificar a 1ª opção "Recebido"
        9.1 - contador != 0 -> ir para o passo 10
        9.2 - contador == 0 -> FIM
  10 - Clicar em "Recebido"
  11 - Validar o enunciado do 1º chamado da lista
        11.1 - igual a "Solicitação:Solicitação de inativação de Usuário" -> passo 12
        11.2 - diferente -> clicar em "Assumir" nesse chamado e voltar ao passo 8
               (limitado a MAX_VOLTAS; em Recebido, se o chamado já estiver
               assumido, procura o próximo chamado de inativação da lista)
  12 - Clicar em "Assumir" no chamado de inativação
  13 - Captar o "CPF do colaborador" do chamado
  14 - Armazenar o nº do chamado e o nº do CPF (rastreabilidade)
       -> historico/rastreabilidade.csv; o resultado final é gravado no fim
  15 - Abrir uma nova guia no navegador
  16 - Abrir https://oticasdiniz.sults.com.br/
  17 - Digitar usuário   (pulado se a sessão já estiver ativa)
  18 - Digitar senha     (pulado se a sessão já estiver ativa)
  19 - Clicar em "Entrar" (pulado se a sessão já estiver ativa)
  20 - Clicar em "Aplicativos"
  21 - Clicar no ícone "Unidades"
  22 - Clicar em "Colaboradores"
  23 - Clicar em "+ Nova Pessoa"
  24 - Inserir o CPF no campo do "Cadastro rápido de pessoa"
  25 - Clicar em "Verificar CPF"
  26 - Clicar em "Editar pessoa já existente"
  27 - Clicar em "Inativar Pessoa"
  28 - Clicar em "Sim"
  29 - Verificar se "Mais ações" mostra o botão verde "Ativar Pessoa"
        29.1 - sim -> passo 30
        29.2 - não -> fechar o navegador e voltar ao passo 1
               (limitado a MAX_TENTATIVAS para não ficar em ciclo infinito)
  30 - Finalizar e parar o processo

MODO API (v3.0) - ativo com USAR_API=true e token/usuário/categoria preenchidos no .env:
  0  - Registrar no log qual modo está ativo (api ou navegador)
  8/9 (API) - Listar pela API os chamados do assunto de inativação (NEW, IN_PROGRESS,
       AWAITING_ASSIGNEE): primeiro os já assumidos pelo robô, depois os da Fila,
       do mais antigo para o mais novo. Lista vazia -> FIM sem abrir o navegador.
  1 a 6 - Abrir o Edge e fazer login (iguais ao modo navegador)
  5 e 7 - Não usados (o chamado é aberto direto pelo endereço); 10 e 11 não existem
  12 - Abrir o chamado e clicar em "Assumir" (navegador) e confirmar pela API
  13 - CPF pela timeline da API; se não achar, pela tela
  14 a 29 - Iguais ao modo navegador
  30 - (API) Registrar a inativação no chamado (interação privada + status RESOLVED)
  31 - (API) Concluir o chamado (só com FECHAR_CHAMADO=concluir)
  32 - Finalizar e parar o processo
  Os passos 30 e 31 só acontecem com garantia de inativação (29.1) e MODO_TESTE=false.

Credenciais e configurações ficam no arquivo .env (nunca no código).
"""

import csv
import html as html_lib
import logging
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import (
    BrowserContext,
    Page,
    TimeoutError as PWTimeout,
    sync_playwright,
)

# Cliente da API v2 do SULTS (modo API). Se a biblioteca "requests" não estiver
# instalada, o robô continua funcionando no modo navegador.
try:
    import sults_api
except ImportError:  # pragma: no cover
    sults_api = None

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

URL = os.getenv("SULTS_URL", "https://oticasdiniz.sults.com.br/")
USUARIO = os.getenv("SULTS_USUARIO", "")
SENHA = os.getenv("SULTS_SENHA", "")
CANAL_NAVEGADOR = os.getenv("NAVEGADOR_CANAL", "msedge")  # msedge = Microsoft Edge
HEADLESS = os.getenv("HEADLESS", "false").lower() == "true"
MANTER_ABERTO = os.getenv("MANTER_NAVEGADOR_ABERTO", "true").lower() == "true"
TIMEOUT_MS = int(os.getenv("TIMEOUT_MS", "30000"))
LENTIDAO_MS = int(os.getenv("LENTIDAO_MS", "250"))  # pausa entre ações (estilo RPA)

# Novos parâmetros (Parte 2)
MAX_TENTATIVAS = int(os.getenv("MAX_TENTATIVAS", "3"))  # limite do passo 29.2
MAX_VOLTAS = int(os.getenv("MAX_VOLTAS", "20"))  # limite de voltas 11.2 -> 8
MODO_TESTE = os.getenv("MODO_TESTE", "false").lower() == "true"  # true = clica "Não" no passo 28
CONFERIR_NOME = os.getenv("CONFERIR_NOME", "true").lower() == "true"

# Modo API (v3.0). Sem estas variáveis no .env, o robô funciona como antes (modo navegador).
USAR_API = os.getenv("USAR_API", "false").lower() == "true"
SULTS_API_URL = os.getenv("SULTS_API_URL", "https://api.sults.com.br")
SULTS_API_TOKEN = os.getenv("SULTS_API_TOKEN", "").strip()          # NUNCA escrever em log
SULTS_API_USUARIO_ID = os.getenv("SULTS_API_USUARIO_ID", "").strip()  # usuário do robô na SULTS
SULTS_CATEGORIA_INATIVACAO_ID = os.getenv("SULTS_CATEGORIA_INATIVACAO_ID", "").strip()
_FECHAR = os.getenv("FECHAR_CHAMADO", "resolver").strip().lower()
# resolver = interação + RESOLVED | concluir = resolver + concluir | nao = não mexe no chamado
FECHAR_CHAMADO = _FECHAR if _FECHAR in ("resolver", "concluir", "nao") else "nao"
# true = também atende chamados "Aguardando solicitante" (ex.: devolvidos para correção do CPF)
INCLUIR_AGUARDANDO_SOLICITANTE = os.getenv("INCLUIR_AGUARDANDO_SOLICITANTE", "false").lower() == "true"
STATUS_BUSCA_API = "NEW,IN_PROGRESS,AWAITING_ASSIGNEE" + (",AWAITING_REQUESTER" if INCLUIR_AGUARDANDO_SOLICITANTE else "")
# Mensagem enviada ao solicitante no encerramento (só com a garantia do 29.1)
MENSAGEM_ENCERRAMENTO = os.getenv(
    "MENSAGEM_ENCERRAMENTO",
    "Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS.",
).strip()
# false = o solicitante vê a mensagem; true = interação interna (só a equipe vê)
ENCERRAMENTO_PRIVADO = os.getenv("ENCERRAMENTO_PRIVADO", "false").lower() == "true"

ENUNCIADO_ALVO = "Solicitação:Solicitação de inativação de Usuário"
PADRAO_ALVO = re.compile(
    r"Solicita[cç][aã]o\s*:\s*Solicita[cç][aã]o\s+de\s+inativa[cç][aã]o\s+de\s+usu[aá]rio",
    re.IGNORECASE,
)

# Endereços de apoio, usados só se o botão correspondente não for encontrado
BASE_URL = URL.split("#")[0].split("?")[0].rstrip("/")
URL_CHAMADOS = os.getenv("SULTS_URL_CHAMADOS", f"{BASE_URL}/chamados/fila")
URL_UNIDADES = os.getenv("SULTS_URL_UNIDADES", f"{BASE_URL}/empresa/i/grid/2")
URL_NOVA_PESSOA = os.getenv("SULTS_URL_NOVA_PESSOA", f"{BASE_URL}/pessoa/i/novo/2")

# Seletores candidatos (o primeiro que estiver visível é usado).
# Se a SULTS mudar o layout, ajuste APENAS aqui.
SELETORES = {
    "usuario": [
        "input[name='login']",
        "input[name='usuario']",
        "input[name='username']",
        "input[name='email']",
        "input[type='email']",
        "input[placeholder*='usu' i]",
        "input[placeholder*='login' i]",
        "input[placeholder*='e-mail' i]",
        "form input[type='text']",
    ],
    "senha": [
        "input[type='password']",
    ],
    "aplicativos": [
        "[title='Aplicativos']",
        "[aria-label='Aplicativos']",
        "[data-original-title='Aplicativos']",
        "a:has-text('Aplicativos')",
        "button:has-text('Aplicativos')",
        "text=Aplicativos",
    ],
    "entrar": [
        "button:has-text('Entrar')",
        "input[type='submit'][value*='Entrar' i]",
        "a:has-text('Entrar')",
        "[role='button']:has-text('Entrar')",
    ],
    "chamados": [
        "a:has-text('Chamados')",
        "[title='Chamados']",
        "[aria-label='Chamados']",
        "[data-original-title='Chamados']",
        "a[href*='chamado' i]",
        "nav >> text=Chamados",
        "text=Chamados",
    ],
    "unidades": [
        "[title='Unidades']",
        "[aria-label='Unidades']",
        "[data-original-title='Unidades']",
        "a:has-text('Unidades')",
        "text=Unidades",
    ],
    "colaboradores": [
        "[title='Colaboradores']",
        "[aria-label='Colaboradores']",
        "a:has-text('Colaboradores')",
        "text=Colaboradores",
    ],
    "nova_pessoa": [
        "a:has-text('Nova pessoa')",
        "button:has-text('Nova pessoa')",
        "[role='button']:has-text('Nova pessoa')",
    ],
    "campo_cpf": [
        "input[name*='cpf' i]",
        "input[id*='cpf' i]",
        "input[placeholder*='cpf' i]",
        "input[data-mask*='999' i]",
        "main input[type='text']",
        "form input[type='text']",
    ],
    "verificar_cpf": [
        "button:has-text('Verificar CPF')",
        "a:has-text('Verificar CPF')",
        "[role='button']:has-text('Verificar CPF')",
    ],
    "editar_existente": [
        "button:has-text('Editar pessoa já existente')",
        "a:has-text('Editar pessoa já existente')",
        "[role='button']:has-text('Editar pessoa')",
        "text=Editar pessoa já existente",
    ],
}

# Botões cujo texto precisa ser EXATO (ex.: "Ativar Pessoa" x "Inativar Pessoa")
CLICAVEIS = "button, a, [role='button']"

PASTA_LOGS = BASE_DIR / "logs"
PASTA_PRINTS = BASE_DIR / "prints"
PASTA_LOGS.mkdir(exist_ok=True)
PASTA_PRINTS.mkdir(exist_ok=True)
PASTA_HISTORICO = BASE_DIR / "historico"
PASTA_HISTORICO.mkdir(exist_ok=True)
ARQUIVO_RASTREIO = PASTA_HISTORICO / "rastreabilidade.csv"
ARQUIVO_ENCERRADOS = PASTA_HISTORICO / "chamados_encerrados.csv"  # chamados fechados com êxito
ID_EXECUCAO = datetime.now().strftime("%Y%m%d-%H%M%S")  # identifica esta execução

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    handlers=[
        logging.FileHandler(
            PASTA_LOGS / f"execucao_{datetime.now():%Y%m%d}.log", encoding="utf-8"
        ),
        logging.StreamHandler(sys.stdout),
    ],
)
NOME_PROJETO = "Sentinela_Sults"
log = logging.getLogger("sentinela-sults")


class ParadaControlada(Exception):
    """Situação em que o robô deve parar SEM inativar ninguém (precisa de uma pessoa)."""


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------
def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e sem espaços (para comparar enunciados)."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", "", texto).lower()


def normalizar_nome(texto: str) -> str:
    """Minúsculas, sem acentos, espaços simples (para comparar nomes de pessoas)."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def mascarar_cpf(cpf: str) -> str:
    """Mostra só o início e o fim do CPF no log (LGPD)."""
    return f"{cpf[:3]}.***.***-{cpf[-2:]}" if len(cpf) == 11 else "***"


def cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for tam in (9, 10):
        soma = sum(int(cpf[i]) * (tam + 1 - i) for i in range(tam))
        dig = (soma * 10) % 11 % 10
        if dig != int(cpf[tam]):
            return False
    return True


def print_tela(page: Page, nome: str) -> None:
    arquivo = PASTA_PRINTS / f"{datetime.now():%Y%m%d_%H%M%S}_{nome}.png"
    try:
        page.screenshot(path=str(arquivo), full_page=True)
        log.info("Print salvo: %s", arquivo.name)
    except Exception:  # noqa: BLE001
        pass


def esperar(page: Page) -> None:
    """Aguarda a página terminar de carregar (sem travar se a SULTS mantiver conexões abertas)."""
    try:
        page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)
    except PWTimeout:
        pass


def primeiro_visivel(page: Page, seletores: list[str], descricao: str, timeout=TIMEOUT_MS):
    """Retorna o primeiro elemento visível dentre os seletores candidatos."""
    passo = 500
    tempo = 0
    while tempo <= timeout:
        for sel in seletores:
            loc = page.locator(sel)
            try:
                n = loc.count()
            except Exception:  # noqa: BLE001
                continue
            for i in range(n):
                el = loc.nth(i)
                if el.is_visible():
                    return el
        page.wait_for_timeout(passo)
        tempo += passo
    raise RuntimeError(f"Elemento não encontrado: {descricao}")


def botao_exato(page: Page, texto: str):
    """
    Botão/link visível cujo texto é exatamente `texto`, aceitando ícones/símbolos
    em volta (ex.: "✔ Sim"). "Inativar Pessoa" NÃO casa com "Ativar Pessoa".
    """
    padrao = re.compile(rf"^\W*{re.escape(texto)}\W*$", re.IGNORECASE)
    return page.locator(CLICAVEIS).filter(has_text=padrao).filter(visible=True)


def aparece(loc, timeout_ms: int) -> bool:
    try:
        loc.first.wait_for(state="visible", timeout=timeout_ms)
        return True
    except PWTimeout:
        return False


def clicar_e_seguir(contexto: BrowserContext, page: Page, elemento) -> Page:
    """Clica e devolve a guia em que o sistema continuou (a mesma ou uma nova)."""
    abertas = len(contexto.pages)
    elemento.click()
    page.wait_for_timeout(700)
    if len(contexto.pages) > abertas:
        nova = contexto.pages[-1]
        nova.wait_for_load_state("domcontentloaded")
        esperar(nova)
        return nova
    esperar(page)
    return page


def ler_contador(page: Page, nome_opcao: str) -> tuple[int, object]:
    """
    Localiza a opção do menu de Chamados (ex.: 'Fila', 'Recebido') e lê o
    número exibido logo abaixo do nome. Retorna (contador, elemento_clicavel).
    """
    # Aceita "Fila" ou "Fila (3)" / "Fila\n3" no mesmo elemento
    padrao = re.compile(
        rf"^\s*{re.escape(nome_opcao)}\s*(\(?\s*\d+\s*\)?)?\s*$", re.IGNORECASE
    )
    candidatos = page.get_by_text(padrao).filter(visible=True)
    candidatos.first.wait_for(state="visible", timeout=TIMEOUT_MS)

    # O mesmo nome pode aparecer no título da página (ex.: "Recebido").
    # Usa o que estiver mais à esquerda da tela = menu lateral.
    rotulo, menor_x = candidatos.first, None
    for i in range(candidatos.count()):
        caixa = candidatos.nth(i).bounding_box()
        if caixa and (menor_x is None or caixa["x"] < menor_x):
            rotulo, menor_x = candidatos.nth(i), caixa["x"]

    # Sobe na árvore enquanto o bloco tiver apenas "Nome" + "(número)".
    # Quando aparecer texto de outra opção, para no último bloco válido.
    # Na SULTS, quando a opção está zerada, o número NÃO aparece -> vale 0.
    numeros = re.findall(r"\d+", rotulo.inner_text())
    item, contador = rotulo, (int(numeros[0]) if numeros else 0)
    alvo = rotulo
    for _ in range(6):
        pai = alvo.locator("xpath=..")
        texto = pai.inner_text(timeout=2000)
        restante = re.sub(rf"\b{re.escape(nome_opcao)}\b", "", texto, flags=re.I)
        if re.search(r"[A-Za-zÀ-ÿ]", restante):  # texto de outra opção
            break
        numeros = re.findall(r"\d+", restante)
        item, contador = pai, (int(numeros[0]) if numeros else 0)
        alvo = pai

    return contador, item


# Lê a 1ª linha (chamado) da lista exibida: número, texto e se tem "Assumir".
# Marca a linha e o botão Assumir dela para o Python clicar.
# Funções JS comuns: a SULTS desenha as listas (Fila/Recebido) em web components com shadow DOM,
# que document.querySelectorAll / innerText / TreeWalker NÃO enxergam. Estas funções percorrem também
# os shadowRoot (v3.2). Usadas por JS_PRIMEIRA_LINHA e JS_LINHA_DO_CHAMADO.
_JS_PROFUNDO = r"""
  const _colecionar = (raiz, out) => { for (const e of raiz.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) _colecionar(e.shadowRoot, out); } return out; };
  const _todos = () => _colecionar(document, []);
  const _desc = el => { const out = []; if (el.shadowRoot) _colecionar(el.shadowRoot, out); return _colecionar(el, out); };
  const _pai = el => el.parentElement || ((el.getRootNode && el.getRootNode() instanceof ShadowRoot) ? el.getRootNode().host : null);
  const _dentro = (a, b) => { for (let p = _pai(b); p; p = _pai(p)) { if (p === a) return true; } return false; };
  const _texto = no => {
    const partes = [];
    const w = n => {
      if (n.nodeType === 3) { partes.push(n.nodeValue); return; }
      if (n.nodeType === 1 && /^(STYLE|SCRIPT|NOSCRIPT|TEMPLATE)$/.test(n.nodeName)) return;
      if (n.shadowRoot) w(n.shadowRoot);
      for (const c of n.childNodes) w(c);
    };
    w(no);
    return partes.join(' ').replace(/\s+/g, ' ').trim();
  };
  const _textos = () => {
    const out = [];
    const col = r => { const w = document.createTreeWalker(r, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT); let n;
      while ((n = w.nextNode())) { if (n.nodeType === 3) out.push(n); else if (n.shadowRoot) col(n.shadowRoot); } };
    col(document);
    return out.filter(n => n.parentElement && !/^(STYLE|SCRIPT|NOSCRIPT|TEMPLATE)$/.test(n.parentElement.nodeName));
  };
  const _ehAssumir = b => /^\W*assumir\W*$/i.test(_texto(b) || b.value || '');
  // Na SULTS real (sonda de 27/11/2026) o "Assumir" é <div class="custom-link btn">Assumir</div>
  // e o nº é <swc-link href="/chamados/interacoes/3088">#<!--lit-->3088</swc-link> (texto partido em 2 nós)
  const _clicavel = e => e.matches("button, a, [role=button], input[type=button], input[type=submit], .btn, .s-custom-btn, .custom-link")
    || /-(button|btn|link)$/i.test(e.tagName);
  const _botoes = el => { const bs = _desc(el).filter(e => _clicavel(e) && _ehAssumir(e));
    return bs.filter(b => !bs.some(o => o !== b && _dentro(b, o))); };   // um por botão (o mais interno)
  const _numDoHref = a => ((a.getAttribute && a.getAttribute('href') || '').match(/interacoes\/(\d+)/) || [])[1];
  const _ehLink = e => !!_numDoHref(e);          // <a href> ou <swc-link href> com /chamados/interacoes/NNNN
  // elemento mais interno cujo texto (juntando os nós) é exatamente "#NNNN"
  const _rotuloNumero = (re, filtro) => _todos().find(e => re.test(_texto(e)) && filtro(e)
    && ![...e.children].some(c => re.test(_texto(c)))) || null;
  _todos().forEach(x => { x.removeAttribute('data-agente-linha'); x.removeAttribute('data-agente-assumir'); });
"""

JS_PRIMEIRA_LINHA = r"""
() => {
""" + _JS_PROFUNDO + r"""
  const qtdNumeros = t => ((t || '').match(/#\s*\d{2,}/g) || []).length;
  const links = el => new Set(_desc(el).filter(_ehLink).map(_numDoHref));
  const naLista = el => {   // visível e fora do menu lateral / barra do topo
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.left > 40 && r.top > 60;   // a lista começa logo após o menu (~80px)
  };
  const todos = _todos();

  // Ponto de partida da 1ª linha, em ordem de confiança:
  // 1) link do chamado (.../chamados/interacoes/NNNN)  2) botão "Assumir"  3) texto "#NNNN"
  let alvo = todos.find(a => _ehLink(a) && naLista(a)) || null;
  let origem = 'link';
  if (!alvo) { alvo = todos.filter(e => _clicavel(e) && _ehAssumir(e)).find(naLista) || null; origem = 'assumir'; }
  if (!alvo) {
    origem = 'numero';
    alvo = _rotuloNumero(/^\s*#\s*\d{2,}\s*$/, naLista);
  }
  if (!alvo) return null;

  // sobe até o bloco da linha: 1 chamado e no máximo 1 "Assumir" (atravessando os shadow roots)
  let linha = alvo;
  const esquerda = alvo.getBoundingClientRect().left;
  for (let p = _pai(linha); p && p !== document.body && p !== document.documentElement; p = _pai(linha)) {
    if (links(p).size > 1 || qtdNumeros(_texto(p)) > 1 || _botoes(p).length > 1) break;
    if (p.getBoundingClientRect().left < Math.min(esquerda, 140) - 60) break;  // menu lateral
    linha = p;
  }
  linha.setAttribute('data-agente-linha', '1');
  const b = _botoes(linha).find(naLista);
  if (b) b.setAttribute('data-agente-assumir', '1');
  const texto = _texto(linha);
  const lk = _ehLink(linha) ? linha : (_desc(linha).find(_ehLink) || null);
  const num = (lk && _numDoHref(lk)) || (texto.match(/#\s*(\d{2,})/) || [])[1] || null;
  return { numero: num, texto: texto.slice(0, 200), temAssumir: !!b, origem: origem };
}
"""
ALVO_SEM_ACENTO = r"solicitacao\s*:\s*solicitacao\s+de\s+inativacao\s+de\s+usuario"


# ---------------------------------------------------------------------------
# Etapas
# ---------------------------------------------------------------------------
def aguardar_login_concluir(page: Page) -> None:
    """
    Depois de 'Entrar', espera a tela de login SAIR e a tela inicial da SULTS
    (com o menu 'Aplicativos') aparecer. Evita clicar antes da hora.
    """
    try:
        page.locator("input[type='password']").first.wait_for(state="hidden", timeout=TIMEOUT_MS)
    except PWTimeout:
        print_tela(page, "falha_login")
        raise RuntimeError("Login não concluído - verifique usuário/senha")
    esperar(page)
    try:
        primeiro_visivel(page, SELETORES["aplicativos"], "opção Aplicativos", timeout=TIMEOUT_MS)
    except RuntimeError:
        pass  # algumas telas já abrem direto no módulo; o próximo passo trata isso


def abrir_aplicativos_ate(page: Page, chave_destino: str, passo: str, tentativas: int = 3):
    """
    Clica em 'Aplicativos' e espera o ícone de destino (ex.: Chamados, Unidades)
    aparecer. Se não aparecer, clica de novo (até `tentativas` vezes).
    Retorna o elemento de destino já visível.
    """
    for n in range(1, tentativas + 1):
        try:
            return primeiro_visivel(page, SELETORES[chave_destino], chave_destino, timeout=1500)
        except RuntimeError:
            pass
        log.info("%s - Clicando em 'Aplicativos'%s", passo, f" (tentativa {n})" if n > 1 else "")
        try:
            primeiro_visivel(page, SELETORES["aplicativos"], "opção Aplicativos").click()
        except RuntimeError:
            log.warning("%s - 'Aplicativos' não encontrado na tela", passo)
        try:
            return primeiro_visivel(page, SELETORES[chave_destino], chave_destino, timeout=8000)
        except RuntimeError:
            log.warning("%s - '%s' ainda não apareceu", passo, chave_destino)
    print_tela(page, f"sem_{chave_destino}")
    return None


def login_se_preciso(page: Page, passos: tuple[str, str, str]) -> bool:
    """Digita usuário/senha e clica em Entrar, se a tela de login aparecer."""
    try:
        page.locator("input[type='password']").first.wait_for(state="visible", timeout=8000)
    except PWTimeout:
        log.info("Sessão já autenticada - passos %s a %s não necessários", passos[0], passos[2])
        return False

    log.info("%s - Digitando usuário", passos[0])
    primeiro_visivel(page, SELETORES["usuario"], "campo usuário").fill(USUARIO)
    log.info("%s - Digitando senha", passos[1])
    primeiro_visivel(page, SELETORES["senha"], "campo senha").fill(SENHA)
    log.info("%s - Clicando em 'Entrar'", passos[2])
    primeiro_visivel(page, SELETORES["entrar"], "botão Entrar").click()
    aguardar_login_concluir(page)
    return True


def eh_inativacao(texto: str) -> bool:
    return bool(PADRAO_ALVO.search(texto or ""))


def salvar_diagnostico(page: Page, nome: str) -> None:
    """Salva o HTML da tela em logs/ para análise quando a lista não é reconhecida."""
    try:
        arq = PASTA_LOGS / f"diagnostico_{nome}_{datetime.now():%Y%m%d_%H%M%S}.html"
        arq.write_text(page.content(), encoding="utf-8")
        log.info("Diagnóstico salvo: %s", arq.name)
    except Exception:  # noqa: BLE001
        pass


def ler_primeira_linha(page: Page, tela: str):
    """Passo 11: dados do 1º chamado da lista exibida (ou None se a lista estiver vazia)."""
    page.wait_for_timeout(800)
    fim = datetime.now().timestamp() + TIMEOUT_MS / 1000
    while True:
        info = page.evaluate(JS_PRIMEIRA_LINHA)
        if info:
            if not info.get("numero"):
                salvar_diagnostico(page, tela)
            return info
        if datetime.now().timestamp() > fim:
            salvar_diagnostico(page, tela)
            print_tela(page, f"lista_{tela}_nao_reconhecida")
            return None
        page.wait_for_timeout(1000)


def clicar_assumir_marcado(page: Page) -> None:
    """Clica no 'Assumir' da linha marcada (e confirma, se a SULTS pedir)."""
    page.locator("[data-agente-assumir='1']").first.click()
    esperar(page)
    confirmar_sim_se_houver(page)


def voltar_para_chamados(page: Page) -> None:
    """Recarrega a tela de Chamados para os contadores do passo 8 ficarem atualizados."""
    page.reload(wait_until="domcontentloaded")
    esperar(page)


def chamado_esta_aberto(page: Page) -> bool:
    return aparece(page.get_by_text(re.compile(r"CPF do colaborador", re.I)), 3000)


def abrir_chamado_assumido(page: Page, numero: str) -> None:
    """
    Depois do 'Assumir' na Fila: se a SULTS já abriu o chamado, segue.
    Senão, abre o mesmo chamado (agora em 'Recebido') para ler o CPF no passo 13.
    """
    if chamado_esta_aberto(page):
        return
    log.info("12º - Abrindo o chamado #%s assumido", numero)
    page.reload(wait_until="domcontentloaded")
    esperar(page)
    try:
        _, opcao_recebido = ler_contador(page, "Recebido")
        opcao_recebido.click()
        esperar(page)
        linha = page.get_by_text(PADRAO_ALVO).filter(visible=True)
        if numero and numero != "?":
            daquele = page.locator("*").filter(has_text=re.compile(rf"#\s*{numero}\b")) \
                .filter(has_text=PADRAO_ALVO).last
            if aparece(daquele, 3000):
                linha = daquele.get_by_text(PADRAO_ALVO)
        linha.first.click()
        esperar(page)
    except Exception:  # noqa: BLE001
        pass
    if not chamado_esta_aberto(page) and numero and numero != "?":
        page.goto(f"{BASE_URL}/chamados/interacoes/{numero}", wait_until="domcontentloaded")
        esperar(page)
    if not chamado_esta_aberto(page):
        print_tela(page, "chamado_nao_abriu")
        raise RuntimeError(f"Não foi possível abrir o chamado #{numero} depois de assumir")


# Lê o VALOR que está logo abaixo de um rótulo do formulário do chamado
# (ex.: rótulo "CPF do colaborador" -> valor "10020030088").
# Trabalha na estrutura da página (DOM), não em imagem: o resultado é texto puro.
JS_VALOR_DO_ROTULO = r"""
(rotulo) => {
  const norm = t => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '')
    .replace(/\s+/g, ' ').replace(/:\s*$/, '').trim().toLowerCase();
  const alvo = norm(rotulo);
  const visivel = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const valores = [];
  // A SULTS desenha o chamado em web components (shadow DOM): percorre também os shadowRoot
  const todos = [];
  const coletar = raiz => { for (const e of raiz.querySelectorAll('*')) { todos.push(e); if (e.shadowRoot) coletar(e.shadowRoot); } };
  coletar(document);
  for (const el of todos) {
    if (!visivel(el)) continue;
    // elemento cujo texto PRÓPRIO é exatamente o rótulo
    const proprio = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.nodeValue).join(' ');
    if (norm(proprio) !== alvo && !(norm(el.innerText) === alvo && el.children.length === 0)) continue;
    // 1) texto logo depois do rótulo, dentro do mesmo bloco (ex.: <b>rótulo</b><br>valor)
    let txt = '';
    let n = el.nextSibling;
    while (n && !txt) {
      txt = (n.nodeType === 3 ? n.nodeValue : (n.innerText || '')).trim();
      n = n.nextSibling;
    }
    // 2) senão, o próximo elemento visível (ex.: <div>rótulo</div><div>valor</div>)
    if (!txt) {
      let p = el;
      while (p && !p.nextElementSibling) p = p.parentElement;
      if (p && p.nextElementSibling) txt = (p.nextElementSibling.innerText || '').trim();
    }
    if (txt) valores.push(txt.split('\n')[0].trim());   // só a 1ª linha do valor
  }
  return valores;
}
"""


def normalizar_cpf(bruto: str) -> str | None:
    """
    Converte o texto digitado no chamado em CPF numérico com 11 dígitos (texto).
    Aceita "10020030088", "100.200.300-88", "100 200 300 88".
    Se vier com 10 dígitos (zero à esquerda perdido), completa com 0 e valida.
    Retorna None se não for um CPF válido.
    """
    digitos = re.sub(r"\D", "", bruto or "")
    if len(digitos) == 10:
        digitos = digitos.zfill(11)
    if len(digitos) != 11 or not cpf_valido(digitos):
        return None
    return digitos


def formatar_cpf(cpf: str) -> str:
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


def valores_do_rotulo(page: Page, rotulo: str) -> list[str]:
    """Valor(es) abaixo do rótulo, procurando na página e em eventuais iframes."""
    valores = []
    for frame in page.frames:
        try:
            valores += frame.evaluate(JS_VALOR_DO_ROTULO, rotulo)
        except Exception:  # noqa: BLE001
            continue
    return [v for v in valores if v]


JS_TEXTO_APOS = r"""
el => {
  let n = el.nextSibling, txt = '';
  while (n && !txt) { txt = (n.nodeType === 3 ? n.nodeValue : (n.innerText || '')).trim(); n = n.nextSibling; }
  if (!txt) {
    let p = el;
    while (p && !p.nextElementSibling) p = p.parentElement;
    if (p && p.nextElementSibling) txt = (p.nextElementSibling.innerText || '').trim();
  }
  return (txt || '').split('\n')[0].trim();
}
"""


def valores_pelo_texto(page: Page, rotulo: str) -> list[str]:
    """Plano B: localiza o rótulo pelo Playwright (que enxerga o shadow DOM) e pega o texto logo depois.
    Plano C: texto da página (body) e a 1ª linha não vazia DEPOIS do rótulo."""
    valores = []
    try:
        loc = page.get_by_text(re.compile(rf"^\s*{re.escape(rotulo)}\s*:?\s*$", re.I))
        for i in range(min(loc.count(), 10)):
            valor = loc.nth(i).evaluate(JS_TEXTO_APOS)
            if valor:
                valores.append(valor)
    except Exception:  # noqa: BLE001
        pass
    if valores:
        return valores
    texto = page.locator("body").inner_text()
    padrao = rf"{re.escape(rotulo)}\s*:?[ \t]*\n+[ \t]*([^\n]+)"
    return [m.strip() for m in re.findall(padrao, texto, re.I)]


def captar_dados_chamado(page: Page) -> dict:
    """
    Passo 13: capta o CPF do colaborador em formato numérico (11 dígitos),
    além do nome e do CNPJ para conferência e histórico.
    """
    # Espera o conteúdo do chamado carregar (a SULTS carrega as interações depois)
    rotulo_cpf = page.get_by_text(re.compile(r"^\s*CPF do colaborador\s*:?\s*$", re.I))
    if not aparece(rotulo_cpf, TIMEOUT_MS):
        raise ParadaControlada("Campo 'CPF do colaborador' não apareceu no chamado")

    brutos = valores_do_rotulo(page, "CPF do colaborador") or \
        valores_pelo_texto(page, "CPF do colaborador")
    log.info("13º - Valor lido no campo 'CPF do colaborador': %s",
             [mascarar_cpf(re.sub(r"\D", "", b)) for b in brutos] or "nenhum")

    cpfs = {c for c in (normalizar_cpf(b) for b in brutos) if c}
    if not cpfs:
        if brutos:
            digitos = re.sub(r"\D", "", brutos[0])
            if len(digitos) == 11:
                raise ParadaControlada(f"CPF inválido no chamado: {mascarar_cpf(digitos)} "
                                       "(dígitos verificadores não conferem) - peça a correção ao solicitante")
            raise ParadaControlada(f"CPF inválido no chamado (valor digitado com {len(digitos)} dígitos)"
                                   " - peça a correção ao solicitante")
        raise ParadaControlada("CPF do colaborador não encontrado no chamado")
    if len(cpfs) > 1:
        raise ParadaControlada("O chamado tem mais de um CPF diferente - verificar manualmente")
    cpf = cpfs.pop()

    nomes = valores_do_rotulo(page, "Nome completo do colaborador") or \
        valores_pelo_texto(page, "Nome completo do colaborador")
    cnpjs = valores_do_rotulo(page, "CNPJ da loja") or valores_pelo_texto(page, "CNPJ da loja")
    return {
        "cpf": cpf,                        # "10020030088"  (texto, 11 dígitos)
        "cpf_formatado": formatar_cpf(cpf),  # "100.200.300-88"
        "nome": nomes[-1].strip() if nomes else "",
        "cnpj": re.sub(r"\D", "", cnpjs[-1]) if cnpjs else "",
    }


CAMPOS_RASTREIO = [
    "id_tratamento", "id_execucao", "chamado", "cpf", "cpf_formatado", "colaborador",
    "cnpj_loja", "inicio", "fim", "tentativas", "resultado", "detalhe",
    # v3.0: modo (api/navegador), origem_cpf (api/tela), interacao_id e chamado_fechado (resolvido/concluido/nao)
    "modo", "origem_cpf", "interacao_id", "chamado_fechado",
]
# Tratamentos abertos nesta execução: {chamado: id_tratamento}
_TRATAMENTOS: dict[str, str] = {}


def _ler_rastreio() -> list[dict]:
    """Lê o CSV. Um arquivo antigo (sem as colunas da v3.0) é aceito: as colunas novas ficam vazias."""
    if not ARQUIVO_RASTREIO.exists():
        return []
    with open(ARQUIVO_RASTREIO, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    for linha in linhas:
        for campo in CAMPOS_RASTREIO:
            if linha.get(campo) is None:
                linha[campo] = ""
    return linhas


def _gravar_rastreio(linhas: list[dict]) -> None:
    """Regrava o arquivo de forma segura (arquivo temporário + troca)."""
    tmp = ARQUIVO_RASTREIO.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_RASTREIO, delimiter=";", extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(linhas)
    try:
        os.replace(tmp, ARQUIVO_RASTREIO)
    except PermissionError:
        # arquivo aberto no Excel: guarda numa cópia para não perder o registro
        reserva = PASTA_HISTORICO / f"rastreabilidade_pendente_{ID_EXECUCAO}.csv"
        os.replace(tmp, reserva)
        log.warning("rastreabilidade.csv está aberto (Excel?). Registro salvo em %s", reserva.name)


def armazenar_rastreio(chamado: str, dados: dict, modo: str = "navegador", origem_cpf: str = "tela") -> str:
    """
    Passo 14: armazena o nº do chamado e o nº do CPF antes de qualquer alteração
    na SULTS. Cria a linha do tratamento com resultado 'em_andamento'.
    Retorna o id do tratamento (ex.: 20261009-101530-2694).
    `modo` (api/navegador) e `origem_cpf` (api/tela) são as colunas da v3.0.
    """
    linhas = _ler_rastreio()

    anteriores = [l for l in linhas if l.get("chamado") == chamado
                  and l.get("id_execucao") != ID_EXECUCAO]
    if anteriores:
        ult = anteriores[-1]
        log.info("14º - Chamado #%s já foi tratado antes: %s em %s (id %s)",
                 chamado, ult.get("resultado"), ult.get("fim") or ult.get("inicio"),
                 ult.get("id_tratamento"))

    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    id_trat = _TRATAMENTOS.get(chamado)
    linha = next((l for l in linhas if id_trat and l.get("id_tratamento") == id_trat), None)
    if linha:  # nova tentativa (29.2) do mesmo chamado nesta execução
        linha["tentativas"] = str(int(linha.get("tentativas") or 1) + 1)
        linha["resultado"], linha["fim"] = "em_andamento", ""
        linha["modo"], linha["origem_cpf"] = modo, origem_cpf
    else:
        id_trat = f"{ID_EXECUCAO}-{chamado}"
        _TRATAMENTOS[chamado] = id_trat
        linhas.append({
            "id_tratamento": id_trat, "id_execucao": ID_EXECUCAO, "chamado": chamado,
            "cpf": dados.get("cpf", ""), "cpf_formatado": dados.get("cpf_formatado", ""),
            "colaborador": dados.get("nome", ""), "cnpj_loja": dados.get("cnpj", ""),
            "inicio": agora, "fim": "", "tentativas": "1",
            "resultado": "em_andamento", "detalhe": "",
            "modo": modo, "origem_cpf": origem_cpf, "interacao_id": "", "chamado_fechado": "",
        })
    _gravar_rastreio(linhas)
    log.info("14º - Rastreabilidade armazenada: id %s | chamado #%s | CPF %s",
             id_trat, chamado, mascarar_cpf(dados.get("cpf", "")))
    return id_trat


def finalizar_rastreio(chamado: str | None, dados: dict | None, resultado: str,
                       detalhe: str = "", interacao_id: str = "", chamado_fechado: str = "nao",
                       modo: str | None = None) -> None:
    """Grava o resultado final do tratamento (inativado, parada, erro, ...).
    v3.0: também grava o id da interação registrada pela API e se o chamado foi fechado."""
    if not chamado:
        return
    linhas = _ler_rastreio()
    id_trat = _TRATAMENTOS.get(chamado)
    linha = next((l for l in linhas if id_trat and l.get("id_tratamento") == id_trat), None)
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    if linha is None:  # parou antes do passo 14 (ex.: CPF inválido): registra mesmo assim
        d = dados or {}
        id_trat = f"{ID_EXECUCAO}-{chamado}"
        _TRATAMENTOS[chamado] = id_trat
        linha = {
            "id_tratamento": id_trat, "id_execucao": ID_EXECUCAO, "chamado": chamado,
            "cpf": d.get("cpf", ""), "cpf_formatado": d.get("cpf_formatado", ""),
            "colaborador": d.get("nome", ""), "cnpj_loja": d.get("cnpj", ""),
            "inicio": agora, "tentativas": "1", "modo": modo or "navegador", "origem_cpf": "",
        }
        linhas.append(linha)
    linha["fim"], linha["resultado"], linha["detalhe"] = agora, resultado, detalhe[:250]
    linha["interacao_id"], linha["chamado_fechado"] = str(interacao_id or ""), chamado_fechado
    if modo:
        linha["modo"] = modo
    _gravar_rastreio(linhas)
    log.info("Rastreabilidade atualizada: id %s -> %s", id_trat, resultado)

def inativar_pessoa(contexto: BrowserContext, dados: dict) -> str:
    """Passos 15 a 29. Retorna 'ok' (29.1) ou 'repetir' (29.2)."""
    # 15º - Nova guia
    log.info("15º - Abrindo nova guia")
    aba = contexto.new_page()
    aba.set_default_timeout(TIMEOUT_MS)

    # 16º - Site
    log.info("16º - Acessando %s", URL)
    aba.goto(URL, wait_until="domcontentloaded")

    # 17º a 19º - Login (só se a SULTS pedir)
    login_se_preciso(aba, ("17º", "18º", "19º"))
    if aba.locator("input[type='password']").first.is_visible():
        print_tela(aba, "falha_login_nova_guia")
        raise RuntimeError("Login não concluído na nova guia - verifique usuário/senha")

    # 20º - Aplicativos (repete o clique até o ícone Unidades aparecer)
    el = abrir_aplicativos_ate(aba, "unidades", "20º")

    # 21º - Unidades
    if el is not None:
        log.info("21º - Clicando no ícone 'Unidades'")
        aba = clicar_e_seguir(contexto, aba, el)
    else:
        log.warning("21º - Ícone 'Unidades' não encontrado; abrindo pelo endereço direto")
        aba.goto(URL_UNIDADES, wait_until="domcontentloaded")
        esperar(aba)

    # 22º - Colaboradores
    log.info("22º - Clicando em 'Colaboradores'")
    el = primeiro_visivel(aba, SELETORES["colaboradores"], "opção Colaboradores")
    aba = clicar_e_seguir(contexto, aba, el)

    # 23º - + Nova Pessoa
    log.info("23º - Clicando em '+ Nova Pessoa'")
    try:
        el = primeiro_visivel(aba, SELETORES["nova_pessoa"], "botão Nova Pessoa", timeout=10000)
        aba = clicar_e_seguir(contexto, aba, el)
    except RuntimeError:
        log.warning("23º - Botão '+ Nova Pessoa' não encontrado; abrindo pelo endereço direto")
        aba.goto(URL_NOVA_PESSOA, wait_until="domcontentloaded")
        esperar(aba)

    # 24º - CPF
    log.info("24º - Inserindo CPF %s", mascarar_cpf(dados["cpf"]))
    campo = primeiro_visivel(aba, SELETORES["campo_cpf"], "campo CPF")
    campo.click()
    campo.fill("")
    campo.press_sequentially(dados["cpf"], delay=40)  # equivale a colar (Ctrl+V)
    if re.sub(r"\D", "", campo.input_value()) != dados["cpf"]:
        campo.fill(dados["cpf"])

    # 25º - Verificar CPF
    log.info("25º - Clicando em 'Verificar CPF'")
    primeiro_visivel(aba, SELETORES["verificar_cpf"], "botão Verificar CPF").click()

    # 26º - Editar pessoa já existente
    try:
        editar = primeiro_visivel(
            aba, SELETORES["editar_existente"], "botão Editar pessoa já existente", timeout=15000
        )
    except RuntimeError:
        print_tela(aba, "cpf_nao_cadastrado")
        raise ParadaControlada(
            f"CPF {mascarar_cpf(dados['cpf'])} não está cadastrado na SULTS - nada foi alterado"
        )

    aviso = aba.locator("body").inner_text()
    m_nome = re.search(r"pessoa com nome\s*['\"‘’]([^'\"‘’]+)['\"‘’]", aviso, re.I)
    m_cod = re.search(r"c[oó]digo igual a\s*['\"‘’]?(\d+)", aviso, re.I)
    nome_sults = m_nome.group(1).strip() if m_nome else ""
    log.info(
        "26º - CPF já cadastrado: '%s' (código %s)",
        nome_sults or "?", m_cod.group(1) if m_cod else "?",
    )
    if CONFERIR_NOME:
        if not dados["nome"] or not nome_sults:
            print_tela(aba, "nome_nao_conferido")
            raise ParadaControlada("Não foi possível conferir o nome (chamado x SULTS)")
        if normalizar_nome(dados["nome"]) != normalizar_nome(nome_sults):
            print_tela(aba, "nome_divergente")
            raise ParadaControlada(
                f"Nome divergente: chamado='{dados['nome']}' x SULTS='{nome_sults}' "
                "- nada foi alterado"
            )
        log.info("26º - Nome conferido com o chamado")

    log.info("26º - Clicando em 'Editar pessoa já existente'")
    aba = clicar_e_seguir(contexto, aba, editar)

    # 27º - Inativar Pessoa
    ativar = botao_exato(aba, "Ativar Pessoa")
    inativar = botao_exato(aba, "Inativar Pessoa")
    aparece(aba.locator(CLICAVEIS).filter(has_text=re.compile(r"ativar pessoa", re.I)), TIMEOUT_MS)

    if ativar.count() > 0 and inativar.count() == 0:
        log.info("27º - A pessoa já está inativa (botão 'Ativar Pessoa' presente)")
    else:
        if inativar.count() == 0:
            print_tela(aba, "sem_botao_inativar")
            raise RuntimeError("Botão 'Inativar Pessoa' não encontrado")
        log.info("27º - Clicando em 'Inativar Pessoa'")
        inativar.first.scroll_into_view_if_needed()
        inativar.first.click()

        # 28º - Sim
        sim, nao = botao_exato(aba, "Sim"), botao_exato(aba, "Não")
        if not aparece(sim, TIMEOUT_MS):
            print_tela(aba, "sem_confirmacao")
            raise RuntimeError("Janela 'Deseja realmente inativar esta pessoa?' não apareceu")
        if MODO_TESTE:
            log.warning("28º - MODO_TESTE ativo: clicando em 'Não' (ninguém foi inativado)")
            nao.first.click()
            print_tela(aba, "modo_teste")
            return "teste"
        log.info("28º - Clicando em 'Sim'")
        sim.first.click()
        esperar(aba)

    # 29º - Conferir botão verde 'Ativar Pessoa'
    ativar = botao_exato(aba, "Ativar Pessoa")
    if aparece(ativar, TIMEOUT_MS):
        cor = ativar.first.evaluate("e => getComputedStyle(e).backgroundColor")
        nums = [int(n) for n in re.findall(r"\d+", cor or "")[:3]]
        verde = len(nums) == 3 and nums[1] > nums[0] and nums[1] > nums[2]
        log.info("29º - Botão 'Ativar Pessoa' presente (cor %s)", cor)
        if verde or len(nums) < 3:
            log.info("29.1 - Pessoa inativada com sucesso -> passo 30")
            print_tela(aba, "pessoa_inativada")
            return "ok"
    log.warning("29.2 - Botão verde 'Ativar Pessoa' não apareceu")
    print_tela(aba, "inativacao_nao_confirmada")
    return "repetir"


def _pos_inativacao(contexto, api, chamado, dados, resultado, id_trat, modo) -> dict:
    """Depois do 29.1 (não altera os passos 15 a 29): lê a página da pessoa, inativa (suspende) ou exclui o
    e-mail no cPanel conforme EMAIL_INATIVACAO e grava a planilha definitiva. Nunca interrompe o processo."""
    if resultado not in ("ok", "teste"):
        return {}
    import inativacao_email as pos
    pessoa = pos.ler_pessoa_na_tela(contexto, log)
    return pos.apos_inativar(sys.modules[__name__], api, chamado, dados, pessoa, resultado, id_trat, modo, log)


def ciclo(contexto: BrowserContext) -> str:
    """
    Passos 1 a 29 em um navegador já aberto.
    Retorna: 'ok', 'fim' (nada a fazer), 'repetir', 'teste', 'parada' ou 'erro'.
    """
    page = contexto.new_page()
    page.set_default_timeout(TIMEOUT_MS)
    chamado, dados = None, None
    try:
        # 2º - Abrir o site
        log.info("2º - Acessando %s", URL)
        page.goto(URL, wait_until="domcontentloaded")

        # 3º, 4º, 6º e 5º - Login (somente se a tela de login aparecer)
        precisa_login = True
        try:
            page.locator("input[type='password']").first.wait_for(state="visible", timeout=8000)
        except PWTimeout:
            precisa_login = False
            log.info("Sessão já autenticada - login não necessário")

        if precisa_login:
            log.info("3º - Digitando usuário")
            primeiro_visivel(page, SELETORES["usuario"], "campo usuário").fill(USUARIO)

            log.info("4º - Digitando senha")
            primeiro_visivel(page, SELETORES["senha"], "campo senha").fill(SENHA)

            log.info("6º - Clicando em 'Entrar'")
            primeiro_visivel(page, SELETORES["entrar"], "botão Entrar").click()
            aguardar_login_concluir(page)  # espera a tela inicial carregar

        # 5º - Aplicativos (repete o clique até o ícone Chamados aparecer)
        icone = abrir_aplicativos_ate(page, "chamados", "5º")

        # 7º - Ícone Chamados
        if icone is not None:
            log.info("7º - Abrindo 'Chamados'")
            page = clicar_e_seguir(contexto, page, icone)
        else:
            log.warning("7º - Ícone 'Chamados' não encontrado; abrindo pelo endereço direto")
            page.goto(URL_CHAMADOS, wait_until="domcontentloaded")
            esperar(page)

        numero = None
        for volta in range(1, MAX_VOLTAS + 1):
            # 8º - Opção 'Fila'
            qtd_fila, opcao_fila = ler_contador(page, "Fila")
            log.info("8º - 'Fila' = %s", qtd_fila)
            if qtd_fila != 0:
                log.info("8.1 - Fila diferente de 0 -> clicando em 'Fila' e indo para o passo 11")
                opcao_fila.click()
                esperar(page)

                # 11º - Validar o enunciado do 1º chamado da Fila
                info = ler_primeira_linha(page, "fila")
                if info is None:
                    log.warning("11º - Nenhum chamado listado na Fila -> indo para o passo 9")
                elif not info["temAssumir"]:
                    log.warning("11º - 1º chamado da Fila (#%s) sem botão 'Assumir' -> passo 9",
                                info["numero"])
                elif eh_inativacao(info["texto"]):
                    log.info("11.1 - 1º chamado da Fila (#%s) é de inativação -> passo 12",
                             info["numero"])
                    # 12º - Assumir
                    log.info("12º - Clicando em 'Assumir' no chamado #%s", info["numero"])
                    clicar_assumir_marcado(page)
                    numero = info["numero"] or "?"
                    abrir_chamado_assumido(page, numero)
                    break
                else:
                    log.info("11.2 - 1º chamado da Fila (#%s) NÃO é de inativação: %s",
                             info["numero"], info["texto"][:90])
                    log.info("11.2 - Clicando em 'Assumir' no chamado #%s e voltando ao passo 8",
                             info["numero"])
                    clicar_assumir_marcado(page)
                    voltar_para_chamados(page)
                    continue
            else:
                log.info("8.2 - Fila igual a 0 -> indo para o passo 9")

            # 9º - Opção 'Recebido'
            qtd_recebido, opcao_recebido = ler_contador(page, "Recebido")
            log.info("9º - 'Recebido' = %s", qtd_recebido)
            if qtd_recebido == 0:
                log.info("9.2 - Recebido igual a 0 -> FIM")
                return "fim"
            log.info("9.1 - Recebido diferente de 0 -> indo para o passo 10")

            # 10º - Clicar em 'Recebido'
            log.info("10º - Clicando em 'Recebido'")
            opcao_recebido.click()
            esperar(page)

            # 11º - Validar o enunciado do 1º chamado de Recebido
            info = ler_primeira_linha(page, "recebido")
            if info and not eh_inativacao(info["texto"]) and info["temAssumir"]:
                log.info("11.2 - 1º chamado de Recebido (#%s) NÃO é de inativação: %s",
                         info["numero"], info["texto"][:90])
                log.info("11.2 - Clicando em 'Assumir' no chamado #%s e voltando ao passo 8",
                         info["numero"])
                clicar_assumir_marcado(page)
                voltar_para_chamados(page)
                continue

            if info and eh_inativacao(info["texto"]):
                log.info("11.1 - 1º chamado de Recebido (#%s) é de inativação -> passo 12",
                         info["numero"])
                page.locator("[data-agente-linha='1']").get_by_text(PADRAO_ALVO).first.click()
            else:
                # Já assumido e de outro assunto: não há "Assumir" para clicar.
                # Para não ficar em ciclo, procura o próximo chamado de inativação da lista.
                log.info("11.2 - 1º chamado de Recebido (#%s) não é de inativação e já está "
                         "assumido -> procurando o próximo chamado de inativação",
                         info["numero"] if info else "?")
                chamados = page.get_by_text(PADRAO_ALVO).filter(visible=True)
                if not aparece(chamados, 5000):
                    log.info("Nenhum chamado de inativação de usuário em 'Recebido' -> FIM")
                    print_tela(page, "sem_chamado_inativacao")
                    return "fim"
                chamados.first.click()
            esperar(page)

            # 12º - Assumir (em Recebido o chamado normalmente já está assumido)
            assumir = botao_exato(page, "Assumir")
            if aparece(assumir, 1500):
                log.info("12º - Clicando em 'Assumir'")
                assumir.first.click()
                esperar(page)
            else:
                log.info("12º - Chamado já assumido")
            break
        else:
            log.warning("Limite de %d voltas (11.2 -> 8) atingido sem achar chamado de "
                        "inativação -> FIM", MAX_VOLTAS)
            return "fim"

        m = re.search(r"(\d+)\s*$", page.url.rstrip("/"))
        chamado = m.group(1) if m else (numero or "?")
        log.info("Chamado aberto: #%s", chamado)
        print_tela(page, "chamado_aberto")

        # 13º - CPF do colaborador (formato numérico)
        dados = captar_dados_chamado(page)
        log.info(
            "13º - CPF captado: %s | Colaborador: %s | CNPJ loja: %s",
            mascarar_cpf(dados["cpf"]), dados["nome"] or "?", dados["cnpj"] or "?",
        )

        # 14º - Armazenar nº do chamado e nº do CPF (rastreabilidade)
        armazenar_rastreio(chamado, dados)

        # 15º a 29º
        resultado = inativar_pessoa(contexto, dados)
        # depois do 29.1: e-mail do colaborador (cPanel) e planilha definitiva de inativações
        _pos_inativacao(contexto, None, chamado, dados, resultado, "", "navegador")
        finalizar_rastreio(chamado, dados, {
            "ok": "inativado", "teste": "modo_teste", "repetir": "nao_confirmado",
        }.get(resultado, resultado))
        return resultado

    except ParadaControlada as motivo:
        log.error("PARADA - %s", motivo)
        print_tela(contexto.pages[-1] if contexto.pages else page, "parada")
        finalizar_rastreio(chamado, dados, "parada", str(motivo))
        return "parada"
    except Exception as erro:  # noqa: BLE001
        log.exception("Erro na automação: %s", erro)
        print_tela(contexto.pages[-1] if contexto.pages else page, "erro")
        finalizar_rastreio(chamado, dados, "erro", str(erro))
        return "erro"


def aguardar_fechamento(navegador, contexto) -> None:
    """Mantém o Edge aberto até o usuário fechá-lo (sem erros ao fechar ou ao usar Ctrl+C)."""
    log.info("Navegador mantido aberto. Feche-o para encerrar o agente.")
    try:
        while navegador.is_connected() and contexto.pages:
            try:
                contexto.pages[-1].wait_for_event("close", timeout=0)
            except Exception:  # noqa: BLE001
                break
    except KeyboardInterrupt:
        log.info("Encerrado pelo usuário (Ctrl+C)")


# ---------------------------------------------------------------------------
# Modo API (v3.0): API do SULTS para ENCONTRAR e FECHAR o chamado;
# navegador para ASSUMIR e INATIVAR (a API não tem esses endpoints).
# ---------------------------------------------------------------------------
def modo_ativo() -> tuple[str, str]:
    """Devolve ('api' ou 'navegador', motivo). O modo API só liga com tudo preenchido no .env."""
    if not USAR_API:
        return "navegador", "USAR_API=false"
    faltando = [nome for nome, valor in (
        ("SULTS_API_TOKEN", SULTS_API_TOKEN),
        ("SULTS_API_USUARIO_ID", SULTS_API_USUARIO_ID),
        ("SULTS_CATEGORIA_INATIVACAO_ID", SULTS_CATEGORIA_INATIVACAO_ID),
    ) if not valor]
    if faltando:
        return "navegador", f"{', '.join(faltando)} vazio(s) no .env"
    if not (SULTS_API_USUARIO_ID.isdigit() and SULTS_CATEGORIA_INATIVACAO_ID.isdigit()):
        return "navegador", "SULTS_API_USUARIO_ID e SULTS_CATEGORIA_INATIVACAO_ID devem ser números"
    if sults_api is None:
        return "navegador", "biblioteca 'requests' não instalada (pip install -r requirements.txt)"
    aviso = "" if _FECHAR == FECHAR_CHAMADO else f" (valor '{_FECHAR}' inválido: usando 'nao')"
    return "api", f"FECHAR_CHAMADO={FECHAR_CHAMADO}{aviso}"


def criar_api():
    """Cria o cliente da API com os dados do .env (o token não aparece em log)."""
    return sults_api.SultsAPI(SULTS_API_TOKEN, SULTS_API_USUARIO_ID, base_url=SULTS_API_URL)


def _responsavel_id(chamado: dict) -> str:
    """id do responsável do chamado como texto ('' = sem responsável, ou seja, na Fila)."""
    return str((chamado.get("assigneeUser") or {}).get("id") or "")


def buscar_chamado_api(api) -> dict | None:
    """
    Passos 8 e 9 no modo API: lista os chamados de inativação abertos e escolhe UM.
    Ordem: primeiro os já assumidos pelo robô, depois os da Fila (sem responsável),
    sempre do mais antigo para o mais novo. Chamados de outro responsável são ignorados.
    """
    log.info("8º (API) - Buscando chamados do assunto %s (%s)", SULTS_CATEGORIA_INATIVACAO_ID, STATUS_BUSCA_API)
    chamados = api.listar_chamados(categoryId=int(SULTS_CATEGORIA_INATIVACAO_ID), status=STATUS_BUSCA_API)
    robo = str(SULTS_API_USUARIO_ID)
    meus, fila = [], []
    for c in sorted(chamados, key=lambda c: c.get("openedAt") or ""):
        responsavel = _responsavel_id(c)
        if responsavel == robo:
            meus.append(c)
        elif not responsavel:
            fila.append(c)
        else:
            log.info("8º (API) - Chamado #%s ignorado: responsável é %s (id %s)", c.get("id"),
                     (c.get("assigneeUser") or {}).get("name") or "?", responsavel)
    log.info("8º (API) - %d chamado(s) de inativação: %d já assumido(s) pelo robô, %d na Fila",
             len(chamados), len(meus), len(fila))
    candidatos = meus + fila
    if not candidatos:
        return None
    # Um chamado que já parou (CPF inválido, nome divergente...) não pode travar a fila:
    # vai para o fim, e os demais são atendidos primeiro.
    ultimo = {l.get("chamado"): l.get("resultado") for l in _ler_rastreio()}
    travados = {str(c.get("id")) for c in candidatos
                if ultimo.get(str(c.get("id"))) in ("parada", "erro", "nao_confirmado")}
    if travados:
        log.info("8º (API) - Chamado(s) que pararam antes vão para o fim da fila: %s",
                 ", ".join(f"#{n}" for n in sorted(travados)))
        candidatos.sort(key=lambda c: str(c.get("id")) in travados)  # sort estável: mantém a ordem
    alvo = candidatos[0]
    log.info("9º (API) - Chamado escolhido: #%s (%s, aberto em %s)", alvo.get("id"),
             "já assumido pelo robô" if alvo in meus else "na Fila", alvo.get("openedAt") or "?")
    return alvo


# Acha na lista (Fila) a linha do chamado #numero e marca a linha e o "Assumir" dela,
# no mesmo formato do JS_PRIMEIRA_LINHA (assim reaproveitamos clicar_assumir_marcado).
JS_LINHA_DO_CHAMADO = r"""
(numero) => {
""" + _JS_PROFUNDO + r"""
  const visivel = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  let alvo = _todos().find(a => _ehLink(a) && _numDoHref(a) === String(numero) && visivel(a)) || null;
  if (!alvo) alvo = _rotuloNumero(new RegExp('^\\s*#\\s*' + numero + '\\s*$'), visivel);
  if (!alvo) return null;
  let linha = alvo;   // sobe até o bloco da linha: 1 chamado e no máximo 1 "Assumir" (atravessando shadow roots)
  for (let p = _pai(linha); p && p !== document.body && p !== document.documentElement; p = _pai(linha)) {
    const nums = (_texto(p).match(/#\s*\d{2,}/g) || []).length;
    if (nums > 1 || _botoes(p).length > 1) break;
    linha = p;
  }
  linha.setAttribute('data-agente-linha', '1');
  const b = _botoes(linha).find(visivel);
  if (b) b.setAttribute('data-agente-assumir', '1');
  return { temAssumir: !!b, texto: _texto(linha).slice(0, 200) };
}
"""


def clicar_assumir_por_posicao(page: Page, numero: str) -> bool:
    """
    Plano B do passo 12: os localizadores do Playwright atravessam o shadow DOM. Acha o texto "#numero"
    e clica no botão "Assumir" alinhado com ele (mesma linha da lista: centro vertical a até 60 px e
    horizontal a até 250 px do número). Devolve True se clicou.
    """
    rotulo = page.get_by_text(re.compile(rf"^\s*#\s*{re.escape(str(numero))}\s*$")).filter(visible=True)
    if not aparece(rotulo, 5000):
        return False
    caixa = rotulo.first.bounding_box()
    if not caixa:
        return False
    cy, cx = caixa["y"] + caixa["height"] / 2, caixa["x"] + caixa["width"] / 2
    botoes = botao_ou_texto(page, "Assumir")
    melhor, menor = None, None
    for i in range(botoes.count()):
        b = botoes.nth(i).bounding_box()
        if not b:
            continue
        dy = abs(b["y"] + b["height"] / 2 - cy)
        dx = abs(b["x"] + b["width"] / 2 - cx)
        if dy <= 60 and dx <= 250 and (menor is None or dy + dx < menor):
            melhor, menor = botoes.nth(i), dy + dx
    if melhor is None:
        return False
    melhor.click()
    esperar(page)
    confirmar_sim_se_houver(page)
    return True


def confirmar_sim_se_houver(page: Page) -> None:
    """Passo 12: clica em "Sim" SÓ se houver uma confirmação de verdade na frente da tela.
    Na SULTS, depois do "Assumir", o painel do chamado cobre a página e pode haver outros "Sim" escondidos
    (erro de 27/11/2026: o clique ficou 30 s tentando um "Sim" coberto). O clique de teste (trial) confere
    se o botão está realmente clicável, sem clicar; se não estiver, segue (a API confere o responsável depois)."""
    sim = botao_ou_texto(page, "Sim")
    if not aparece(sim, 1500):
        return
    try:
        sim.first.click(trial=True, timeout=2500)
    except Exception:  # noqa: BLE001  (coberto/não clicável: não é a confirmação do Assumir)
        log.info("12º - Nenhuma confirmação 'Sim' pendente na tela")
        return
    sim.first.click(timeout=5000)
    esperar(page)


def botao_ou_texto(page: Page, texto: str):
    """Só para o passo 12 (Assumir/Sim): na SULTS esses "botões" podem ser <div class="custom-link btn">.
    Tenta o botão de verdade (botao_exato) e, se não houver, o elemento visível cujo texto é exatamente `texto`
    (get_by_text atravessa o shadow DOM). botao_exato não foi alterado: os passos 15 a 29 continuam iguais."""
    por_texto = page.get_by_text(re.compile(rf"^\W*{re.escape(texto)}\W*$", re.I)).filter(visible=True)
    return botao_exato(page, texto).or_(por_texto)


def assumir_chamado_api(contexto: BrowserContext, page: Page, api, alvo: dict) -> Page:
    """
    Passo 12 no modo API: abre o chamado direto pelo endereço e clica em "Assumir".
    Se o botão não estiver na tela do chamado, procura a linha #id na Fila.
    No fim, confere pela API que o responsável passou a ser o robô.
    """
    numero = str(alvo["id"])
    endereco = f"{BASE_URL}/chamados/interacoes/{numero}"
    log.info("12º - Abrindo o chamado #%s (%s)", numero, endereco)
    page.goto(endereco, wait_until="domcontentloaded")
    esperar(page)

    if _responsavel_id(alvo) == str(SULTS_API_USUARIO_ID):
        log.info("12º - Chamado #%s já assumido pelo robô", numero)
        return page

    assumir = botao_ou_texto(page, "Assumir")
    if aparece(assumir, 5000):
        log.info("12º - Clicando em 'Assumir' na tela do chamado #%s", numero)
        assumir.first.click()
        esperar(page)
        confirmar_sim_se_houver(page)
    else:
        log.info("12º - 'Assumir' não está na tela do chamado; procurando a linha #%s na Fila", numero)
        page.goto(URL_CHAMADOS, wait_until="domcontentloaded")
        esperar(page)
        try:
            _, opcao_fila = ler_contador(page, "Fila")
            opcao_fila.click()
            esperar(page)
        except Exception:  # noqa: BLE001  (a página de apoio já pode ser a Fila)
            pass
        info, fim = None, datetime.now().timestamp() + TIMEOUT_MS / 1000
        while datetime.now().timestamp() < fim:  # a lista carrega alguns segundos depois
            info = page.evaluate(JS_LINHA_DO_CHAMADO, numero)
            if info and info.get("temAssumir"):
                break
            page.wait_for_timeout(1000)
        if info and info.get("temAssumir"):
            log.info("12º - Clicando em 'Assumir' na linha #%s da Fila", numero)
            clicar_assumir_marcado(page)
        elif clicar_assumir_por_posicao(page, numero):
            log.info("12º - 'Assumir' da linha #%s clicado (localizado pela posição na tela)", numero)
        else:
            salvar_diagnostico(page, "fila_assumir")
            print_tela(page, "sem_assumir_na_fila")
            raise ParadaControlada(f"Botão 'Assumir' do chamado #{numero} não encontrado na Fila")

    # Confirma pela API (a atualização pode levar alguns segundos)
    for _ in range(5):
        atual = api.obter_chamado(numero)
        if atual and _responsavel_id(atual) == str(SULTS_API_USUARIO_ID):
            log.info("12º - API confirma: chamado #%s assumido pelo robô", numero)
            break
        page.wait_for_timeout(2000)
    else:
        print_tela(page, "assumir_nao_confirmado")
        raise ParadaControlada(f"Depois de 'Assumir', a API não mostra o robô como responsável do chamado #{numero}")

    page.goto(endereco, wait_until="domcontentloaded")  # volta à tela do chamado (CPF pela tela, se preciso)
    esperar(page)
    return page


def cpf_da_resposta(eventos: list[dict]) -> tuple[str | None, str]:
    """CPF corrigido pelo solicitante: a resposta pública mais recente (depois do formulário, de quem não é o robô)
    com um CPF válido. Devolve (cpf, data) ou (None, ""). Mais de um CPF válido na mesma resposta: ParadaControlada."""
    for r in reversed(sults_api.respostas_com_cpf(eventos, ignorar_usuario=SULTS_API_USUARIO_ID)):
        validos = {c for c in (normalizar_cpf(x) for x in r["cpfs"]) if c}
        if len(validos) > 1:
            raise ParadaControlada("A resposta do solicitante tem mais de um CPF diferente - verificar manualmente")
        if validos:
            return validos.pop(), r["data"]
    return None, ""


def captar_dados_api_ou_tela(api, page: Page, chamado: str) -> tuple[dict, str]:
    """
    Passo 13 no modo API: CPF (e nome/CNPJ) primeiro pela timeline da API.
    Se não achar, ou se faltar o nome para a conferência, lê a tela (captar_dados_chamado).
    Devolve (dados, origem) com origem 'api' ou 'tela'.
    """
    try:
        eventos = api.timeline(chamado)
        achados = sults_api.extrair_dados_formulario(eventos)
        corrigido, quando = cpf_da_resposta(eventos)
    except sults_api.ApiErro as erro:
        log.warning("13º - Timeline da API indisponível (%s) -> lendo a tela", erro)
        achados, corrigido, quando = [], None, ""

    if corrigido:
        # o solicitante respondeu (ex.: depois do pedido de correção) com o CPF: vale o mais recente
        primeiro = achados[0] if achados else {}
        nome = (primeiro.get("nome") or "").strip()
        log.info("13º - CPF corrigido pelo solicitante na resposta de %s: %s", quando[:16] or "?",
                 mascarar_cpf(corrigido))
        if not nome and CONFERIR_NOME:
            raise ParadaControlada("CPF corrigido na resposta do solicitante, mas o chamado não tem o nome para "
                                   "conferir - desligue 'Conferir o nome' ou confira manualmente")
        return {"cpf": corrigido, "cpf_formatado": formatar_cpf(corrigido), "nome": nome,
                "cnpj": re.sub(r"\D", "", primeiro.get("cnpj") or "")}, "api"

    if achados:
        validos = {c for c in (normalizar_cpf(a["cpf"]) for a in achados) if c}
        if len(validos) > 1:
            raise ParadaControlada("O chamado tem mais de um CPF diferente - verificar manualmente")
        if validos:
            primeiro = achados[0]  # formulário de abertura (evento mais antigo)
            nome = (primeiro.get("nome") or "").strip()
            if nome or not CONFERIR_NOME:
                cpf = validos.pop()
                return {
                    "cpf": cpf, "cpf_formatado": formatar_cpf(cpf), "nome": nome,
                    "cnpj": re.sub(r"\D", "", primeiro.get("cnpj") or ""),
                }, "api"
            log.info("13º - Nome do colaborador não veio na API -> lendo a tela")
        else:
            # o formulário do chamado traz um CPF que não passa na validação: não adianta ler a tela
            # (é o mesmo texto) -> parada clara, para o operador pedir a correção ao solicitante
            digitos = re.sub(r"\D", "", achados[-1]["cpf"])
            descricao = (f"{mascarar_cpf(digitos)} (dígitos verificadores não conferem)" if len(digitos) == 11
                         else f"valor digitado com {len(digitos)} dígitos")
            raise ParadaControlada(f"CPF inválido no chamado: {descricao} - peça a correção ao solicitante")
    else:
        log.info("13º - 'CPF do colaborador' não encontrado na timeline da API -> lendo a tela")
    return captar_dados_chamado(page), "tela"


CAMPOS_ENCERRADOS = [
    "data_encerramento", "chamado", "situacao", "cpf", "cpf_formatado", "colaborador", "cnpj_loja",
    "interacao_id", "id_tratamento", "origem", "mensagem",
]


def registrar_encerramento(chamado: str, dados: dict, situacao: str, interacao_id: str,
                           id_tratamento: str, origem: str) -> None:
    """
    Guarda o nº do chamado encerrado COM ÊXITO em historico/chamados_encerrados.csv
    (uma linha por chamado fechado), para o histórico e a rastreabilidade dos chamados fechados.
    """
    novo = not ARQUIVO_ENCERRADOS.exists()
    linha = {
        "data_encerramento": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "chamado": chamado,
        "situacao": situacao, "cpf": dados.get("cpf", ""), "cpf_formatado": dados.get("cpf_formatado", ""),
        "colaborador": dados.get("nome", ""), "cnpj_loja": dados.get("cnpj", ""),
        "interacao_id": interacao_id, "id_tratamento": id_tratamento, "origem": origem,
        "mensagem": MENSAGEM_ENCERRAMENTO,
    }
    try:
        with open(ARQUIVO_ENCERRADOS, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS_ENCERRADOS, delimiter=";", extrasaction="ignore")
            if novo:
                w.writeheader()
            w.writerow(linha)
    except PermissionError:  # arquivo aberto no Excel: guarda numa cópia para não perder o registro
        reserva = PASTA_HISTORICO / f"chamados_encerrados_pendente_{ID_EXECUCAO}.csv"
        with open(reserva, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS_ENCERRADOS, delimiter=";", extrasaction="ignore")
            if f.tell() == 0:
                w.writeheader()
            w.writerow(linha)
        log.warning("chamados_encerrados.csv está aberto (Excel?). Registro salvo em %s", reserva.name)
    log.info("Chamado #%s registrado em chamados_encerrados.csv (%s)", chamado, situacao)


def registrar_no_chamado_api(api, chamado: str, dados: dict, id_tratamento: str, origem: str = "robo") -> dict:
    """
    Passos 30 e 31 (só depois da garantia do 29.1): envia a mensagem de encerramento
    (MENSAGEM_ENCERRAMENTO) e, conforme FECHAR_CHAMADO, resolve e/ou conclui o chamado.
    Chamado fechado com êxito -> registrado em historico/chamados_encerrados.csv.
    A inativação NUNCA é desfeita.
    Devolve {"interacao_id", "chamado_fechado", "erro"} ('' em erro = deu tudo certo).
    """
    if MODO_TESTE:
        log.info("30º - MODO_TESTE: interação não enviada")
        return {"interacao_id": "", "chamado_fechado": "nao", "erro": ""}
    if FECHAR_CHAMADO == "nao":
        log.warning("30º - FECHAR_CHAMADO=nao: pessoa inativada (garantido no 29.1), mas o chamado #%s "
                    "NÃO recebeu interação nem foi encerrado", chamado)
        log.info("31º - Conclusão não executada (FECHAR_CHAMADO=nao)")
        return {"interacao_id": "", "chamado_fechado": "nao", "erro": ""}

    cpf_mascarado = mascarar_cpf(dados.get("cpf", ""))
    mensagem = f"<p>{html_lib.escape(MENSAGEM_ENCERRAMENTO)}</p>"
    tipo = "privada" if ENCERRAMENTO_PRIVADO else "visível ao solicitante"
    interacao_id, fechado, erro_txt = "", "nao", ""
    try:
        log.info("30º - Encerrando o chamado #%s: mensagem de encerramento (%s) + status RESOLVED | CPF %s",
                 chamado, tipo, cpf_mascarado)
        interacao_id = str(api.adicionar_interacao(chamado, mensagem, privada=ENCERRAMENTO_PRIVADO,
                                                   status="RESOLVED") or "")
        fechado = "resolvido"
        log.info("30º - Interação %s registrada; chamado #%s resolvido", interacao_id or "?", chamado)
        if FECHAR_CHAMADO == "concluir":
            log.info("31º - Concluindo o chamado #%s", chamado)
            api.concluir(chamado)
            fechado = "concluido"
            log.info("31º - Chamado #%s concluído", chamado)
        else:
            log.info("31º - Conclusão não solicitada (FECHAR_CHAMADO=resolver)")
    except sults_api.ApiErro as erro:
        passo = "31º" if fechado == "resolvido" else "30º"
        log.error("%s - Falha na API: %s (a inativação NÃO foi desfeita)", passo, erro)
        erro_txt = f"{passo}: {erro}"
    if fechado != "nao":  # resolvido (ou concluído): registra o chamado encerrado com êxito
        registrar_encerramento(chamado, dados, fechado, interacao_id, id_tratamento, origem)
    return {"interacao_id": interacao_id, "chamado_fechado": fechado, "erro": erro_txt}


def pedir_correcao_api(api, chamado: str, mensagem: str) -> str:
    """
    Devolve o chamado ao solicitante (situação 'Aguardando solicitante') com uma mensagem pedindo a
    correção dos dados (ex.: CPF inválido ou não cadastrado). Nada é alterado no cadastro da pessoa.
    O chamado sai da lista de pendentes do robô até o solicitante responder.
    Devolve o id da interação ('' em MODO_TESTE).
    """
    if MODO_TESTE:
        log.info("Correção - MODO_TESTE: mensagem ao solicitante do chamado #%s NÃO enviada", chamado)
        return ""
    corpo = "".join(f"<p>{html_lib.escape(p.strip())}</p>" for p in mensagem.splitlines() if p.strip())
    interacao_id = str(api.adicionar_interacao(chamado, corpo, privada=False, status="AWAITING_REQUESTER") or "")
    log.info("Correção - chamado #%s devolvido ao solicitante (interação %s)", chamado, interacao_id or "?")
    _TRATAMENTOS.pop(str(chamado), None)
    finalizar_rastreio(str(chamado), None, "devolvido_ao_solicitante", "Pedida a correção dos dados ao solicitante",
                       interacao_id=interacao_id, chamado_fechado="nao", modo="api")
    return interacao_id


def ciclo_api(contexto: BrowserContext, api, alvo: dict) -> str:
    """
    Modo API, para UM chamado já escolhido pela API.
    Retorna: 'ok', 'ok_sem_fechar', 'repetir', 'teste', 'parada' ou 'erro'.
    """
    page = contexto.new_page()
    page.set_default_timeout(TIMEOUT_MS)
    chamado, dados = str(alvo["id"]), None
    try:
        # 2º a 6º - Site e login (iguais ao modo navegador)
        log.info("2º - Acessando %s", URL)
        page.goto(URL, wait_until="domcontentloaded")
        login_se_preciso(page, ("3º", "4º", "6º"))
        if page.locator("input[type='password']").first.is_visible():
            print_tela(page, "falha_login")
            raise RuntimeError("Login não concluído - verifique usuário/senha")
        log.info("5º e 7º - Não necessários no modo API (o chamado é aberto direto pelo endereço)")

        # 12º - Assumir (navegador) + conferência pela API
        page = assumir_chamado_api(contexto, page, api, alvo)
        print_tela(page, "chamado_aberto")

        # 13º - CPF (API ou tela)
        dados, origem = captar_dados_api_ou_tela(api, page, chamado)
        log.info("13º - CPF captado (origem: %s): %s | Colaborador: %s | CNPJ loja: %s",
                 origem, mascarar_cpf(dados["cpf"]), dados["nome"] or "?", dados["cnpj"] or "?")

        # 14º - Rastreabilidade
        id_trat = armazenar_rastreio(chamado, dados, modo="api", origem_cpf=origem)

        # 15º a 29º - Inativação (sem alteração)
        resultado = inativar_pessoa(contexto, dados)
        # depois do 29.1 (antes de encerrar o chamado): e-mail do colaborador e planilha definitiva
        _pos_inativacao(contexto, api, chamado, dados, resultado, id_trat, "api")

        if resultado == "ok":  # 29.1: garantia de que a pessoa está inativa
            reg = registrar_no_chamado_api(api, chamado, dados, id_trat)
            if reg["erro"]:
                finalizar_rastreio(chamado, dados, "inativado_sem_fechar_chamado", reg["erro"],
                                   interacao_id=reg["interacao_id"], chamado_fechado=reg["chamado_fechado"],
                                   modo="api")
                return "ok_sem_fechar"
            finalizar_rastreio(chamado, dados, "inativado", interacao_id=reg["interacao_id"],
                               chamado_fechado=reg["chamado_fechado"], modo="api")
            return "ok"

        if resultado == "teste":
            log.info("30º - MODO_TESTE: interação não enviada")
        finalizar_rastreio(chamado, dados, {"teste": "modo_teste", "repetir": "nao_confirmado"}.get(resultado, resultado),
                           modo="api")
        return resultado

    except ParadaControlada as motivo:
        log.error("PARADA - %s", motivo)
        print_tela(contexto.pages[-1] if contexto.pages else page, "parada")
        finalizar_rastreio(chamado, dados, "parada", str(motivo), modo="api")
        return "parada"
    except Exception as erro:  # noqa: BLE001
        log.exception("Erro na automação: %s", erro)
        print_tela(contexto.pages[-1] if contexto.pages else page, "erro")
        finalizar_rastreio(chamado, dados, "erro", str(erro), modo="api")
        return "erro"


# ---------------------------------------------------------------------------
# Processo
# ---------------------------------------------------------------------------
def executar() -> int:
    log.info("===== %s iniciado =====", NOME_PROJETO)
    if not USUARIO or not SENHA:
        log.error("Preencha SULTS_USUARIO e SULTS_SENHA no arquivo .env")
        return 2

    # 0º - Qual modo vai rodar
    modo, motivo = modo_ativo()
    api, alvo = None, None
    if modo == "api":
        log.info("0º - Modo ativo: API + navegador (%s)", motivo)
        try:
            api = criar_api()
            alvo = buscar_chamado_api(api)  # 8º e 9º pela API, ANTES de abrir o navegador
        except sults_api.ApiTokenInvalido:
            log.error("FIM - a API recusou o token (401): confira SULTS_API_TOKEN (token v2) no .env")
            return 2
        except sults_api.ApiErro as erro:
            log.error("FIM - API do SULTS indisponível ao buscar chamados: %s", erro)
            return 1
        if alvo is None:
            log.info("FIM - nenhum chamado de inativação para processar (API)")
            return 0
    else:
        log.info("0º - Modo ativo: navegador (%s)", motivo)

    with sync_playwright() as pw:
        for tentativa in range(1, MAX_TENTATIVAS + 1):
            # 1º - Abrir o navegador Edge
            log.info("1º - Abrindo navegador (%s) - tentativa %d de %d",
                     CANAL_NAVEGADOR, tentativa, MAX_TENTATIVAS)
            navegador = pw.chromium.launch(
                channel=CANAL_NAVEGADOR or None,
                headless=HEADLESS,
                slow_mo=LENTIDAO_MS,
                args=["--start-maximized"],
            )
            contexto = navegador.new_context(no_viewport=True, locale="pt-BR")

            if modo == "api":
                if tentativa > 1:  # 29.2: a API lista de novo (o chamado já é do robô e vem primeiro)
                    try:
                        alvo = buscar_chamado_api(api)
                    except sults_api.ApiErro as erro:
                        log.error("API do SULTS indisponível ao buscar chamados: %s", erro)
                        alvo = None
                resultado = ciclo_api(contexto, api, alvo) if alvo else "fim"
            else:
                resultado = ciclo(contexto)

            if resultado == "repetir" and tentativa < MAX_TENTATIVAS:
                log.info("29.2 - Fechando o navegador e voltando ao passo 1")
                navegador.close()
                continue

            mensagens = {
                "ok": ("30º - FIM - processo finalizado: pessoa inativada", 0),
                "fim": ("FIM - nenhum chamado de inativação para processar", 0),
                "teste": ("FIM - MODO_TESTE: fluxo validado sem inativar", 0),
                "parada": ("FIM - parada de segurança: verifique o chamado manualmente", 3),
                "repetir": (f"FIM - inativação não confirmada após {MAX_TENTATIVAS} tentativas", 4),
                "erro": ("FIM - erro na automação (veja o log e a pasta prints)", 1),
                # v3.0 (modo API)
                "ok_sem_fechar": ("32º - FIM - pessoa inativada, mas a API falhou ao registrar/fechar o chamado "
                                  "(resultado 'inativado_sem_fechar_chamado' na rastreabilidade)", 5),
            }
            if modo == "api":
                mensagens["ok"] = ("32º - FIM - processo finalizado: pessoa inativada "
                                   f"(FECHAR_CHAMADO={FECHAR_CHAMADO})", 0)
            texto, codigo = mensagens[resultado]
            (log.info if codigo == 0 else log.error)(texto)

            if MANTER_ABERTO and not HEADLESS:
                aguardar_fechamento(navegador, contexto)
            try:
                navegador.close()
            except Exception:  # noqa: BLE001
                pass
            return codigo
    return 1


if __name__ == "__main__":
    try:
        sys.exit(executar())
    except KeyboardInterrupt:
        log.info("Encerrado pelo usuário (Ctrl+C)")
        sys.exit(130)
