# -*- coding: utf-8 -*-
"""Atende os chamados de "Solicitação de inativação de Usuário" (painel -> robô).

Roda com o Python do .venv do projeto:

    <Sentinela_Sults>\\.venv\\Scripts\\python.exe runner_assumidos.py <pasta_do_agente> [ler | processar] [limite] [fila]

COM a API do SULTS ligada no .env do robô (caminho principal: mais rápido e imune a mudanças de tela):
  1. Lista pela API os chamados de inativação abertos: primeiro os já assumidos (Recebido) e, com o
     argumento "fila", também os da Fila (o robô assume cada um). Os que já pararam antes vão para o fim,
     para não travar os demais.
  2. Login, abre cada chamado pelo endereço e capta o CPF (formulário pela API; a tela é o plano B).
  3. (processar) Rastreabilidade + inativação pelo MESMO processo do robô (passos 15 a 29, sem alteração).
  4. Com a garantia do 29.1, encerra o chamado pela API (FECHAR_CHAMADO).

SEM a API (plano B, pela tela, prints de 24/11/2026):
  Aplicativos -> Chamados -> Recebido; lê a lista CHAMADO A CHAMADO (inclusive dentro dos web components /
  shadow DOM da SULTS) até achar "Solicitação:Solicitação de inativação de Usuário", e segue os passos 2 a 4.

Modo "ler": nada é alterado na SULTS. Cada chamado tratado sai numa linha "@@RESULTADO {json}".
"""
import json
import os
import re
import sys

MARCA = "@@RESULTADO "

# Todas as linhas da lista exibida, NA ORDEM DA TELA: nº do chamado + texto da linha
JS_LISTAR_LINHAS = r"""
() => {
  // A lista da SULTS é desenhada em web components (shadow DOM, ex.: swc-os-cardmode-ticketlist-list):
  // percorre o documento E os shadowRoot. Cada linha é identificada pelo texto "#NNNN" (nº do chamado).
  const textos = [];
  const coletar = raiz => {
    const w = document.createTreeWalker(raiz, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (n.nodeType === 3) textos.push(n);
      else if (n.shadowRoot) coletar(n.shadowRoot);
    }
  };
  coletar(document);
  const ignorar = el => !el || ['STYLE', 'SCRIPT', 'NOSCRIPT', 'TEMPLATE'].includes(el.nodeName);
  const textoProfundo = no => {
    const partes = [];
    const w = n => {
      if (n.nodeType === 3) { partes.push(n.nodeValue); return; }
      if (n.nodeType === 1 && ignorar(n)) return;
      if (n.shadowRoot) w(n.shadowRoot);
      for (const c of n.childNodes) w(c);
    };
    w(no);
    return partes.join(' ').replace(/\s+/g, ' ').trim();
  };
  const pai = el => el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
  const naLista = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.left > 60; };
  const numeros = t => new Set([...(t.match(/#\s*\d{3,}/g) || [])].map(x => x.replace(/\D/g, '')));
  const linhas = new Map();
  for (const t of textos) {
    const m = (t.nodeValue || '').match(/^\s*#\s*(\d{3,})\s*$/);
    const el = t.parentElement;
    if (!m || linhas.has(m[1]) || ignorar(el) || !naLista(el)) continue;
    let linha = el;
    for (let p = pai(linha); p && p !== document.body && p !== document.documentElement; p = pai(linha)) {
      if (numeros(textoProfundo(p)).size > 1) break;
      linha = p;
    }
    linhas.set(m[1], textoProfundo(linha).slice(0, 400));
  }
  return [...linhas].map(([numero, texto]) => ({ numero, texto }));
}
"""


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def enunciado(texto: str) -> str:
    """Trecho do assunto para o log (a partir de 'Solicitação:' ou o início da linha)."""
    m = re.search(r"(Solicita[cç][aã]o\s*:.*?)(?:Criado em|$)", texto or "", re.I)
    return (m.group(1) if m else (texto or ""))[:80].strip()


def esperar_lista(page, js, timeout_ms: int) -> bool:
    """A SULTS (Angular) monta a lista alguns segundos DEPOIS do clique em 'Recebido': espera a 1ª linha aparecer."""
    restante = timeout_ms
    while restante > 0:
        if page.evaluate(js):
            page.wait_for_timeout(800)  # deixa terminar de desenhar as demais linhas
            return True
        page.wait_for_timeout(1000)
        restante -= 1000
    return False


def carregar_lista_completa(page, js, timeout_ms: int = 30000):
    """Espera a lista carregar e rola até não aparecerem chamados novos. Mantém a ordem da tela."""
    if not esperar_lista(page, js, timeout_ms):
        return {}
    vistos, estavel = {}, 0
    tamanho = page.viewport_size or {"width": 1600, "height": 900}
    page.mouse.move(tamanho["width"] * 0.6, tamanho["height"] * 0.6)  # roda do mouse sobre a lista
    for _ in range(25):
        for linha in page.evaluate(js):
            vistos.setdefault(linha["numero"], linha["texto"])
        antes = len(vistos)
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(700)
        for linha in page.evaluate(js):
            vistos.setdefault(linha["numero"], linha["texto"])
        estavel = estavel + 1 if len(vistos) == antes else 0
        if estavel >= 2:
            break
    return vistos


def abrir_chamado(ag, page, numero, url_lista):
    page.goto(f"{ag.BASE_URL}/chamados/interacoes/{numero}", wait_until="domcontentloaded")
    ag.esperar(page)
    if ag.chamado_esta_aberto(page):
        return
    # plano B: voltar à lista "Recebido" e clicar na linha do chamado
    page.goto(url_lista, wait_until="domcontentloaded")
    ag.esperar(page)
    linha = page.get_by_text(re.compile(rf"#\s*{numero}\b")).filter(visible=True)
    if ag.aparece(linha, 5000):
        linha.first.click()
        ag.esperar(page)
    if not ag.chamado_esta_aberto(page):
        raise ag.ParadaControlada(f"Não foi possível abrir o chamado #{numero}")


def ja_inativados(ag) -> set[tuple[str, str]]:
    """(chamado, cpf) que a rastreabilidade do robô já registra como inativados."""
    return {(l.get("chamado", ""), l.get("cpf", "")) for l in ag._ler_rastreio() if l.get("resultado") == "inativado"}


def abrir_recebido(ag, contexto, log):
    """Passos 1 a 4. Devolve (página, url da lista, quantidade em Recebido)."""
    page = contexto.new_page()
    page.set_default_timeout(ag.TIMEOUT_MS)
    log.info("1 - Acessando %s", ag.URL)
    page.goto(ag.URL, wait_until="domcontentloaded")
    ag.login_se_preciso(page, ("1", "1", "1"))

    icone = ag.abrir_aplicativos_ate(page, "chamados", "2")
    if icone is not None:
        log.info("3 - Abrindo 'Chamados'")
        page = ag.clicar_e_seguir(contexto, page, icone)
    else:
        log.warning("3 - Ícone 'Chamados' não encontrado; abrindo pelo endereço direto")
        page.goto(ag.URL_CHAMADOS, wait_until="domcontentloaded")
        ag.esperar(page)

    qtd, opcao = ag.ler_contador(page, "Recebido")
    log.info("4 - 'Recebido' = %s", qtd)
    if qtd:
        log.info("4 - Clicando em 'Recebido'")
        opcao.click()
        ag.esperar(page)
        page.wait_for_timeout(1500)
    return page, page.url, qtd


def ler_chamado(ag, page, numero, url_lista, log) -> dict:
    """Passo 6: abre o chamado e capta CPF / nome / CNPJ."""
    abrir_chamado(ag, page, numero, url_lista)
    dados = ag.captar_dados_chamado(page)
    log.info("6 - #%s CPF %s | Colaborador: %s | CNPJ loja: %s",
             numero, ag.mascarar_cpf(dados["cpf"]), dados["nome"] or "?", dados["cnpj"] or "?")
    return dados


def inativar(ag, contexto, page, numero, dados, log, api=None, modo="navegador", origem_cpf="tela"):
    """Passo 7: rastreabilidade + inativação pelo mesmo processo do robô (passos 15 a 29).
    Passo 8: com a garantia do 29.1, encerra o chamado pela API (se ligada).
    Devolve (estado, detalhe, chamado_fechado)."""
    import encerramento_api as enc  # mesma pasta deste arquivo

    ag._TRATAMENTOS.clear()
    extras_ini = {"modo": modo, "origem_cpf": origem_cpf} if hasattr(ag, "modo_ativo") else {}
    id_trat = ag.armazenar_rastreio(numero, dados, **extras_ini)
    import inativacao_email as pos  # pasta do robô
    estado, detalhe, pessoa = "erro", "", None
    for tentativa in range(1, ag.MAX_TENTATIVAS + 1):
        try:
            estado, detalhe = ag.inativar_pessoa(contexto, dados), ""
            if estado in ("ok", "teste"):  # lê a página da pessoa antes de as guias serem fechadas
                pessoa = pos.ler_pessoa_na_tela(contexto, log)
        except ag.ParadaControlada as motivo:
            estado, detalhe = "parada", str(motivo)
            log.error("PARADA - %s", motivo)
        except Exception as erro:  # noqa: BLE001
            estado, detalhe = "erro", str(erro)
            log.exception("Erro na inativação: %s", erro)
        finally:
            for extra in contexto.pages:
                if extra is not page:
                    try:
                        extra.close()
                    except Exception:  # noqa: BLE001
                        pass
        if estado != "repetir":
            break
        log.warning("29.2 - nova tentativa %d de %d", tentativa + 1, ag.MAX_TENTATIVAS)
    resultado = {"ok": "inativado", "teste": "modo_teste", "repetir": "nao_confirmado"}.get(estado, estado)
    # depois do 29.1 (antes de encerrar): e-mail do colaborador no cPanel e planilha definitiva
    email = pos.apos_inativar(ag, api, numero, dados, pessoa, estado, id_trat, modo, log)
    reg = dict(enc.SEM_ENCERRAMENTO)
    if estado == "ok":  # 8 - garantia do 29.1: encerra o chamado com a mensagem de encerramento
        reg = enc.encerrar(ag, api, numero, dados, id_trat, log)
        if reg["erro"]:
            resultado, detalhe = "inativado_sem_fechar_chamado", reg["erro"]
    extras = ({"interacao_id": reg["interacao_id"], "chamado_fechado": reg["chamado_fechado"], "modo": modo}
              if hasattr(ag, "modo_ativo") else {})
    ag.finalizar_rastreio(numero, dados, resultado, detalhe, **extras)
    mensagens = {
        "ok": "Pessoa inativada e conferida (botão verde 'Ativar Pessoa')",
        "teste": "MODO_TESTE: fluxo validado até a confirmação, ninguém foi inativado",
        "repetir": f"Inativação não confirmada após {ag.MAX_TENTATIVAS} tentativas",
    }
    texto = detalhe or mensagens.get(estado, estado)
    if email.get("texto"):
        texto += f" · {email['texto']}"
    if reg["chamado_fechado"] != "nao":
        texto += f" · chamado encerrado ({reg['chamado_fechado']})"
    return estado, texto, reg["chamado_fechado"]


def api_disponivel(ag, log):
    """Cliente da API se o .env do robô estiver completo (USAR_API, token, ids); senão None."""
    if not hasattr(ag, "modo_ativo"):
        return None
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        log.info("PAINEL - API desligada (%s): lista lida pela tela", motivo)
        return None
    try:
        return ag.criar_api()
    except Exception as erro:  # noqa: BLE001
        log.warning("PAINEL - API indisponível (%s): lista lida pela tela", type(erro).__name__)
        return None


def listar_pela_api(ag, api, incluir_fila, log) -> list[dict]:
    """Chamados de inativação abertos: os do robô (Recebido) e, se pedido, os da Fila.
    Do mais antigo para o mais novo; os que pararam na última tentativa vão para o fim (não travam a fila)."""
    lista = api.listar_chamados(categoryId=int(ag.SULTS_CATEGORIA_INATIVACAO_ID), status=ag.STATUS_BUSCA_API)
    robo = str(ag.SULTS_API_USUARIO_ID)
    ultimo = {l.get("chamado"): l.get("resultado") for l in ag._ler_rastreio()}
    meus, fila = [], []
    for c in sorted(lista, key=lambda c: c.get("openedAt") or ""):
        resp = ag._responsavel_id(c)
        if resp == robo:
            meus.append(c)
        elif not resp:
            fila.append(c)
    log.info("2 (API) - %d chamado(s) de inativação com o robô (Recebido) e %d na Fila%s",
             len(meus), len(fila), "" if incluir_fila or not fila else " (a Fila não foi incluída)")
    candidatos = meus + (fila if incluir_fila else [])
    candidatos.sort(key=lambda c: ultimo.get(str(c.get("id"))) in ("parada", "erro", "nao_confirmado"))
    return candidatos


def login(ag, contexto, log):
    page = contexto.new_page()
    page.set_default_timeout(ag.TIMEOUT_MS)
    log.info("1 - Acessando %s", ag.URL)
    page.goto(ag.URL, wait_until="domcontentloaded")
    ag.login_se_preciso(page, ("1", "1", "1"))
    if page.locator("input[type='password']").first.is_visible():
        ag.print_tela(page, "falha_login")
        raise RuntimeError("Login não concluído - confira SULTS_USUARIO e SULTS_SENHA no .env do robô")
    return page


def _emitir_falha(numero, estado, dados, detalhe):
    d = dados or {}
    emitir(chamado=numero, estado=estado, cpf=d.get("cpf", ""), nome=d.get("nome", ""), cnpj=d.get("cnpj", ""),
           detalhe=detalhe)


def atender_pela_api(ag, contexto, api, processar, limite, incluir_fila, log, api_enc) -> int:
    """Caminho principal (API ligada). Devolve o código de saída."""
    candidatos = listar_pela_api(ag, api, incluir_fila, log)
    if not candidatos:
        log.info("FIM - nenhum chamado de inativação pendente: todos já foram atendidos")
        emitir(estado="nenhum", detalhe="Nenhuma solicitação de inativação pendente")
        return 0
    page = login(ag, contexto, log)
    reencerrar = api_enc is not None and not ag.MODO_TESTE and ag.FECHAR_CHAMADO != "nao"
    pular = ja_inativados(ag) if processar and not reencerrar else set()
    base_execucao, tratados = ag.ID_EXECUCAO, 0
    for pos, alvo in enumerate(candidatos, start=1):
        numero = str(alvo.get("id"))
        na_fila = not ag._responsavel_id(alvo)
        if limite and tratados >= limite:
            log.info("3 - limite de %d chamado(s) atingido; #%s fica para a próxima execução", limite, numero)
            continue
        ag.ID_EXECUCAO = f"{base_execucao}-{pos:02d}"
        log.info("3 - [%d/%d] Abrindo o chamado #%s (%s)", pos, len(candidatos), numero,
                 "na Fila: o robô vai assumir" if na_fila else "já assumido")
        dados = None
        try:
            if na_fila:
                if not processar:
                    _emitir_falha(numero, "na_fila", None, "Na Fila (ainda não assumido)")
                    continue
                page = ag.assumir_chamado_api(contexto, page, api, alvo)
            else:
                abrir_chamado(ag, page, numero, f"{ag.BASE_URL}/chamados/recebido")
            dados, origem = ag.captar_dados_api_ou_tela(api, page, numero)
            log.info("6 - #%s CPF %s (origem: %s) | Colaborador: %s | CNPJ loja: %s", numero,
                     ag.mascarar_cpf(dados["cpf"]), origem, dados["nome"] or "?", dados["cnpj"] or "?")
            comum = dict(chamado=numero, cpf=dados["cpf"], nome=dados["nome"], cnpj=dados["cnpj"],
                         origem="fila" if na_fila else "recebido")
            if not processar:
                emitir(**comum, estado="lido", detalhe="")
            elif (numero, dados["cpf"]) in pular:
                log.info("6 - #%s: CPF já inativado anteriormente -> falta só encerrar o chamado", numero)
                emitir(**comum, estado="ja_inativado", detalhe="Já inativado anteriormente; falta encerrar o chamado")
                continue
            else:
                estado, detalhe, fechado = inativar(ag, contexto, page, numero, dados, log, api_enc,
                                                    modo="api", origem_cpf=origem)
                emitir(**comum, estado=estado, detalhe=detalhe, chamado_fechado=fechado)
            tratados += 1
        except ag.ParadaControlada as motivo:
            log.warning("PARADA - #%s: %s", numero, motivo)
            if processar:
                ag._TRATAMENTOS.clear()
                ag.finalizar_rastreio(numero, dados, "parada", str(motivo), modo="api")
            _emitir_falha(numero, "parada", dados, str(motivo))
            tratados += 1
        except Exception as erro:  # noqa: BLE001
            log.exception("#%s: erro", numero)
            if processar:
                ag._TRATAMENTOS.clear()
                ag.finalizar_rastreio(numero, dados, "erro", str(erro), modo="api")
            _emitir_falha(numero, "erro", dados, str(erro))
            tratados += 1
    log.info("FIM - %d chamado(s) de inativação encontrados; %d tratados", len(candidatos), tratados)
    return 0


def atender_pela_tela(ag, contexto, processar, limite, log, api_enc) -> int:
    """Plano B (sem API): lê a lista 'Recebido' na tela, chamado a chamado."""
    page, url_lista, qtd = abrir_recebido(ag, contexto, log)
    if not qtd:
        log.info("FIM - 'Recebido' vazio: todos os chamados de inativação de usuário já foram atendidos")
        emitir(estado="nenhum", detalhe="Recebido vazio")
        return 0

    log.info("5 - Aguardando a lista 'Recebido' carregar…")
    linhas = carregar_lista_completa(page, JS_LISTAR_LINHAS, max(ag.TIMEOUT_MS, 30000))
    if not linhas:
        ag.salvar_diagnostico(page, "recebido_assumidos")
        ag.print_tela(page, "recebido_nao_reconhecido")
        log.error("Lista 'Recebido' não reconhecida (diagnóstico salvo em logs/)")
        return 1
    log.info("5 - %d chamado(s) na tela. Lendo chamado a chamado…", len(linhas))

    reencerrar = api_enc is not None and not ag.MODO_TESTE and ag.FECHAR_CHAMADO != "nao"
    pular = ja_inativados(ag) if processar and not reencerrar else set()
    base_execucao = ag.ID_EXECUCAO
    encontrados = tratados = 0
    for pos, (numero, texto) in enumerate(linhas.items(), start=1):
        if not ag.eh_inativacao(texto):
            log.info("5 - [%d/%d] #%s: %s -> não é inativação, próximo",
                     pos, len(linhas), numero, enunciado(texto) or "?")
            continue
        encontrados += 1
        log.info("5 - [%d/%d] #%s: Solicitação de inativação de Usuário -> continuar o procedimento",
                 pos, len(linhas), numero)
        if limite and tratados >= limite:
            log.info("5 - limite de %d chamado(s) atingido; #%s fica para a próxima execução", limite, numero)
            continue
        ag.ID_EXECUCAO = f"{base_execucao}-{pos:02d}"
        dados = None
        try:
            dados = ler_chamado(ag, page, numero, url_lista, log)
            comum = dict(chamado=numero, cpf=dados["cpf"], nome=dados["nome"], cnpj=dados["cnpj"], texto=texto,
                         origem="recebido")
            if not processar:
                emitir(**comum, estado="lido", detalhe="")
            elif (numero, dados["cpf"]) in pular:
                log.info("6 - #%s: CPF já inativado anteriormente (rastreabilidade) -> falta só encerrar o chamado",
                         numero)
                emitir(**comum, estado="ja_inativado", detalhe="Já inativado anteriormente; falta encerrar o chamado")
                continue
            else:
                estado, detalhe, fechado = inativar(ag, contexto, page, numero, dados, log, api_enc)
                emitir(**comum, estado=estado, detalhe=detalhe, chamado_fechado=fechado)
            tratados += 1
        except ag.ParadaControlada as motivo:
            log.warning("6 - #%s: %s", numero, motivo)
            if processar:
                ag._TRATAMENTOS.clear()
                ag.finalizar_rastreio(numero, dados, "parada", str(motivo))
            _emitir_falha(numero, "parada", dados, str(motivo))
            tratados += 1
        except Exception as erro:  # noqa: BLE001
            log.exception("6 - #%s: erro", numero)
            _emitir_falha(numero, "erro", dados, str(erro))
            tratados += 1

    if not encontrados:
        log.info("FIM - nenhum chamado 'Solicitação de inativação de Usuário' em Recebido: todos já foram atendidos")
        emitir(estado="nenhum", detalhe="Nenhuma solicitação de inativação pendente em Recebido")
    else:
        log.info("FIM - %d chamado(s) de inativação encontrados; %d tratados", encontrados, tratados)
    return 0


def main() -> int:
    pasta_agente = sys.argv[1]
    modo = (sys.argv[2] if len(sys.argv) > 2 else "ler").lower()
    limite = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 0  # 0 = todos
    incluir_fila = len(sys.argv) > 4 and sys.argv[4].lower() == "fila"
    processar = modo == "processar"

    os.chdir(pasta_agente)
    sys.path.insert(0, pasta_agente)
    import agente_inativacao_sults as ag  # noqa: E402
    import encerramento_api as enc  # noqa: E402  (mesma pasta deste arquivo)

    log = ag.log
    if not ag.USUARIO or not ag.SENHA:
        log.error("Preencha SULTS_USUARIO e SULTS_SENHA no .env do robô")
        return 2

    log.info("PAINEL - Atender chamados de inativação · modo %s%s%s%s", modo.upper(),
             f" · até {limite} chamado(s)" if limite else "", " · inclui a Fila" if incluir_fila else "",
             " · MODO_TESTE" if processar and ag.MODO_TESTE else "")
    api = api_disponivel(ag, log)
    api_enc = enc.preparar_api(ag, log) if processar and api is not None else None
    with ag.sync_playwright() as pw:
        navegador = pw.chromium.launch(
            channel=ag.CANAL_NAVEGADOR or None, headless=ag.HEADLESS, slow_mo=ag.LENTIDAO_MS,
            args=["--start-maximized"],
        )
        contexto = navegador.new_context(no_viewport=True, locale="pt-BR")
        try:
            if api is not None:
                try:
                    return atender_pela_api(ag, contexto, api, processar, limite, incluir_fila, log, api_enc)
                except ag.sults_api.ApiTokenInvalido:
                    log.error("FIM - a API recusou o token (401): confira SULTS_API_TOKEN no .env do robô")
                    return 2
                except ag.sults_api.ApiErro as erro:
                    log.warning("PAINEL - API indisponível ao listar (%s): seguindo pela tela", erro)
                    contexto.close()
                    contexto = navegador.new_context(no_viewport=True, locale="pt-BR")
            return atender_pela_tela(ag, contexto, processar, limite, log, api_enc)
        except Exception as erro:  # noqa: BLE001
            log.exception("Falha: %s", erro)
            return 1
        finally:
            try:
                navegador.close()
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    sys.exit(main())
