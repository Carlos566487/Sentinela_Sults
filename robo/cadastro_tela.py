# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Cadastro de colaboradores PELA TELA da SULTS (navegador Edge, Playwright).

Alternativa ao cadastro pela API (cadastro_colaboradores.py, módulo Empresas), que cria só a PESSOA. Pela tela, o
robô faz o que a equipe faz à mão: cria a pessoa, o vínculo com a loja e o cargo, o login, a senha provisória e a
visão de acesso.

MAPEADO em 29/11/2026 a partir da gravação (ferramentas/gravar_tela_cadastro.bat) e dos 19 prints de
docs/telas/Cadastro_Colaboradores. Caminho: + Nova Pessoa (endereço direto /pessoa/i/novo/2, ou Aplicativos >
Unidades > Colaboradores) > CPF > Verificar CPF > Nome, Email, Celular > Empresa (busca pelo CNPJ) > Qualificação >
Cargo > Visão > Usuário do Login > Senha manual > Salvar. A SULTS envia ao e-mail da pessoa o login e a senha.

    ..\\.venv\\Scripts\\python cadastro_tela.py cadastrar colaboradores.csv   (respeita MODO_TESTE do .env)
    ..\\.venv\\Scripts\\python cadastro_tela.py verificar-login               (abre o Edge, entra na SULTS e fecha)

CSV de entrada (";", UTF-8): id_pedido;nome;cpf;celular;email;cnpj;unidade;cargo;visao;login;senha[;qualificacao]
(visão vazia = CADASTRO_VISAO_PADRAO, "Colaborador - Universidade Diniz"; qualificação vazia = Funcionário)

Garantias:
  - MODO_TESTE=true: percorre os passos e preenche a tela, mas NÃO clica em salvar.
  - Sem duplicar: antes de criar, confere o registro local (historico/colaboradores_tela.csv, por CPF) e o
    "Verificar CPF" da SULTS. CPF já existente na SULTS: nada é alterado (volta "ja_existe" com nome e código).
  - Dado que não serve na tela (loja do CNPJ, cargo ou visão inexistente, campo recusado): "invalido", sem salvar.
  - Senha provisória nunca em log, print, registro ou mensagem de erro. CPF mascarado no log.

Saída para o painel: linhas "@@RESULTADO {json}". situacao: criado | ja_existe | teste | invalido | nao_mapeado |
erro. Códigos: 0 ok, 1 erro, 2 configuração (SULTS_USUARIO/SULTS_SENHA), 6 passos ainda não mapeados.
"""
import csv
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))

import agente_inativacao_sults as ag  # noqa: E402  (.env, log diário, login da SULTS no navegador)

log = ag.log
MARCA = "@@RESULTADO "
ARQ_CRIADOS = ag.PASTA_HISTORICO / "colaboradores_tela.csv"   # sem senha
CAMPOS_CRIADOS = ["data", "id_pedido", "situacao", "cpf", "cpf_formatado", "nome", "cnpj_loja", "login",
                  "pessoa_id", "id_execucao", "detalhe"]
CAMPOS_ENTRADA = ["id_pedido", "nome", "cpf", "celular", "email", "cnpj", "unidade", "cargo", "visao", "login",
                  "senha", "qualificacao"]


class PassoNaoMapeado(Exception):
    """O passo ainda não tem os cliques da SULTS (vale se um passo novo for acrescentado sem mapeamento)."""


class DadoInvalido(Exception):
    """O dado da planilha não serve na tela da SULTS (loja/cargo/visão inexistente, campo recusado)."""


# ---------------------------------------------------------------------------- passos (mapeados em 29/11/2026)
# Fonte: gravação robo/mapeamento/cadastro_*.py + prints docs/telas/Cadastro_Colaboradores (19 telas).
# Os ids "j_idt..." da gravação mudam a cada versão da SULTS: aqui usamos rótulos, textos e ids nomeados.
VISAO_PADRAO = os.getenv("CADASTRO_VISAO_PADRAO", "Colaborador - Universidade Diniz")
QUALIFICACAO_PADRAO = "Funcionário"
ID_QUALIFICACAO = "pessoa-form:pessoa-relacao-empresa-qualificacao-selectOneMenu"
ID_CARGO = "pessoa-form:pessoa-relacao-empresa-empresa-cargo-selectOneMenu"
URL_SALVO = re.compile(r"/pessoa/i/editar/")
MENSAGENS = (".ui-growl-message, .ui-messages-error, .ui-messages-warn, .ui-message-error-detail, "
             ".ui-messages-error-detail")
ASPAS = "'\"‘’"
# Busca de Empresa (prints 11_A a 11_E): diálogo com caixa "Pesquisar...", lupa ao lado e tabela de lojas
BUSCA_EMPRESA = "[id$='empresa-global-filter-input']"
LINHAS_EMPRESA = ".select-dialog_datatable tbody[id$='_data'] tr[data-ri]"
FECHAR_EMPRESA = "[id$='empresa-fechar-btn']"


def chaves_linhas(linhas) -> list[str]:
    try:
        return [linhas.nth(i).get_attribute("data-rk") or "" for i in range(linhas.count())]
    except Exception:  # noqa: BLE001
        return []


def fechar_busca_empresa(page) -> None:
    botao = page.locator(FECHAR_EMPRESA).filter(visible=True)
    if botao.count():
        botao.first.click()
    else:
        page.keyboard.press("Escape")


def campo_cpf(page):
    return page.get_by_role("textbox", name=re.compile(r"^\s*CPF")).filter(visible=True).first


def campo_nome(page):
    return page.get_by_role("textbox", name=re.compile(r"^\s*Nome\s*\*?\s*$")).filter(visible=True).first


def algum_visivel(page, seletores: list[str]) -> bool:
    for sel in seletores:
        loc = page.locator(sel)
        try:
            if any(loc.nth(i).is_visible() for i in range(loc.count())):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def mensagens_da_tela(page) -> str:
    try:
        textos = [t.strip() for t in page.locator(MENSAGENS).filter(visible=True).all_inner_texts() if t.strip()]
    except Exception:  # noqa: BLE001
        textos = []
    return "; ".join(dict.fromkeys(" ".join(t.split()) for t in textos))[:300]


def digitar(campo, valor: str, descricao: str, so_numeros=False) -> None:
    """Digita como uma pessoa (campos com máscara de CPF/celular) e confere o que ficou no campo."""
    campo.click()
    campo.fill("")
    if so_numeros:
        campo.press_sequentially(valor, delay=40)
    else:
        campo.fill(valor)
    atual = campo.input_value()
    if (so_digitos(atual) if so_numeros else atual.strip()) != valor:
        raise DadoInvalido(f"a SULTS não aceitou o {descricao} informado na planilha")


def formatar_cnpj(c: str) -> str:
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else c


def _norm_cargo(texto: str) -> str:
    t = ag.normalizar_nome(texto)
    t = re.sub(r"\((?:a|o|as|os|es)\)", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _raizes(texto: str) -> set[str]:
    return {p[:5] for p in _norm_cargo(texto).split() if p not in ("de", "da", "do", "das", "dos", "e", "a", "o")}


def escolher_cargo(cargo: str, opcoes: list[str]) -> str:
    """Cargo da planilha -> cargo da SULTS. Aceita 'Vendedora' x 'Vendedor (a)' e 'Gerente / Gerente de Loja'.
    Só devolve quando a escolha é única; senão levanta DadoInvalido com os cargos parecidos."""
    validas = [o for o in dict.fromkeys(o.strip() for o in opcoes)
               if _norm_cargo(o) and not _norm_cargo(o).startswith("selecione")]
    alternativas = [a for a in re.split(r"/", cargo or "") if _norm_cargo(a)]
    for alt in alternativas:  # 1) igual (sem acento, sem "(a)")
        iguais = [o for o in validas if _norm_cargo(o) == _norm_cargo(alt)]
        if len(iguais) == 1:
            return iguais[0]
    for alt in alternativas:  # 2) todas as palavras do cargo da planilha no cargo da SULTS (o mais curto)
        r = _raizes(alt)
        cand = [o for o in validas if r and r <= _raizes(o)]
        if cand:
            menor = min(len(_raizes(o)) for o in cand)
            cand = [o for o in cand if len(_raizes(o)) == menor]
            if len(cand) == 1:
                return cand[0]
    todas = set().union(*(_raizes(a) for a in alternativas)) if alternativas else set()
    parecidos = [o for o in validas if _raizes(o) & todas][:6]
    raise DadoInvalido(f"cargo '{cargo}' não encontrado (ou ambíguo) na SULTS"
                       + (f"; parecidos: {', '.join(parecidos)}" if parecidos else "")
                       + ". Ajuste o cargo na planilha ou nas regras de cargo")


def opcoes_do_menu(page, id_base: str) -> list[str]:
    textos = page.locator(f"[id='{id_base}_input'] option").all_text_contents()
    if not textos:
        textos = page.locator(f"[id='{id_base}_items'] li").all_text_contents()
    return [t.strip() for t in textos if t.strip()]


def escolher_no_menu(page, id_base: str, opcao: str, descricao: str, filtrar=False) -> None:
    """Lista de seleção da SULTS (PrimeFaces selectOneMenu): abre, (filtra), clica e confere o escolhido."""
    rotulo = page.locator(f"[id='{id_base}_label']")
    rotulo.click()
    if filtrar:
        filtro = page.locator(f"[id='{id_base}_filter']")
        if ag.aparece(filtro, 3000):
            filtro.fill(opcao)
    alvo = page.get_by_role("option", name=opcao, exact=True).filter(visible=True).first
    if not ag.aparece(alvo, 8000):
        page.keyboard.press("Escape")
        raise DadoInvalido(f"{descricao} '{opcao}' não aparece na lista da SULTS")
    alvo.click()
    page.wait_for_timeout(500)
    if rotulo.inner_text().strip() != opcao:
        raise RuntimeError(f"a SULTS não marcou o {descricao} '{opcao}'")


def abrir_cadastro(page, item: dict) -> None:
    """Formulário 'Cadastro rápido de pessoa' (Aplicativos > Unidades > Colaboradores > + Nova Pessoa)."""
    page.goto(ag.URL_NOVA_PESSOA, wait_until="domcontentloaded")
    ag.login_se_preciso(page, ("T1", "T2", "T3"))
    ag.esperar(page)
    if ag.aparece(campo_cpf(page), 10000):
        return
    log.info("Tela - endereço direto não abriu o cadastro; indo pelo menu")
    el = ag.abrir_aplicativos_ate(page, "unidades", "Tela")
    if el is None:
        page.goto(ag.URL_UNIDADES, wait_until="domcontentloaded")
    else:
        el.click()
    ag.esperar(page)
    ag.primeiro_visivel(page, ag.SELETORES["colaboradores"], "opção Colaboradores").click()
    ag.esperar(page)
    ag.primeiro_visivel(page, ag.SELETORES["nova_pessoa"], "botão Nova Pessoa").click()
    ag.esperar(page)
    if not ag.aparece(campo_cpf(page), ag.TIMEOUT_MS):
        raise RuntimeError("o formulário de nova pessoa não abriu")


def buscar_cpf(page, item: dict) -> dict | None:
    """CPF + 'Verificar CPF'. Pessoa nova: o formulário abre (devolve None). Já existe: a SULTS mostra 'Editar
    pessoa já existente' com nome e código (devolve {'nome', 'codigo'})."""
    cpf = so_digitos(item.get("cpf"))
    digitar(campo_cpf(page), cpf, "CPF", so_numeros=True)
    ag.primeiro_visivel(page, ag.SELETORES["verificar_cpf"], "botão Verificar CPF").click()
    tempo = 0
    while tempo <= ag.TIMEOUT_MS:
        if campo_nome(page).is_visible():
            return None
        if algum_visivel(page, ag.SELETORES["editar_existente"]):
            aviso = page.locator("body").inner_text()
            m_nome = re.search(rf"pessoa com nome\s*[{ASPAS}]([^{ASPAS}]+)[{ASPAS}]", aviso, re.I)
            m_cod = re.search(rf"c[oó]digo igual a\s*[{ASPAS}]?(\d+)", aviso, re.I)
            return {"nome": m_nome.group(1).strip() if m_nome else "", "codigo": m_cod.group(1) if m_cod else ""}
        page.wait_for_timeout(500)
        tempo += 500
    msg = mensagens_da_tela(page)
    raise RuntimeError("a SULTS não respondeu ao Verificar CPF" + (f": {msg}" if msg else ""))


def preencher_pessoa(page, item: dict) -> None:
    """Dados pessoais: Nome, Email e Celular (o CPF já foi digitado no passo anterior)."""
    digitar(campo_nome(page), item["nome"].strip(), "nome")
    email = page.locator("[id^='pessoa-form:multiplus-pessoa-email'] input").filter(visible=True).first
    digitar(email, item["email"].strip().lower(), "e-mail")
    celular = page.locator("[id^='pessoa-form:multiplus-pessoa-celular'] input").filter(visible=True).first
    digitar(celular, so_digitos(item.get("celular")), "celular", so_numeros=True)


def vincular_unidade(page, item: dict) -> None:
    """Empresa (procura pelo CNPJ da loja), Qualificação (Funcionário) e Cargo."""
    cnpj = so_digitos(item.get("cnpj"))
    # 1) abre a busca de empresas (texto "Selecione uma empresa." ou a lupa à direita do campo)
    page.get_by_text("Selecione uma empresa.").filter(visible=True).first.click()
    busca = page.locator(BUSCA_EMPRESA).filter(visible=True).first
    if not ag.aparece(busca, 8000):
        busca = page.get_by_role("textbox", name="Pesquisar...").filter(visible=True).first
        busca.wait_for(state="visible", timeout=ag.TIMEOUT_MS)
    # o diálogo abre com uma lista inicial de lojas: guarda as chaves para saber quando a pesquisa respondeu
    linhas = page.locator(LINHAS_EMPRESA).filter(visible=True)
    ag.aparece(linhas, 5000)
    antes = chaves_linhas(linhas)
    # 2-3) clica em "Pesquisar..." e digita o CNPJ
    busca.click()
    busca.fill(cnpj)
    # 4) lupa ao lado da caixa (o 1º botão do diálogo é o X de fechar: nunca procurar "qualquer botão")
    lupa = busca.locator("xpath=following-sibling::button[1]")
    if lupa.count():
        lupa.click()
    else:
        busca.press("Enter")
    # 5) espera a lista trocar pelo resultado da pesquisa
    tempo = 0
    while tempo <= ag.TIMEOUT_MS:
        page.wait_for_timeout(500)
        tempo += 500
        textos = linhas.all_inner_texts()
        if any(cnpj in so_digitos(t) for t in textos) or (chaves_linhas(linhas) != antes and tempo >= 1500):
            break
    ag.esperar(page)
    textos = linhas.all_inner_texts()
    com_cnpj = [i for i, t in enumerate(textos) if cnpj in so_digitos(t)]
    if len(com_cnpj) == 1:
        escolhida = com_cnpj[0]
    elif not com_cnpj and len(textos) == 1 and chaves_linhas(linhas) != antes:
        escolhida = 0  # a pesquisa foi pelo CNPJ e só voltou esta loja
    elif not com_cnpj and (not textos or chaves_linhas(linhas) == antes):
        fechar_busca_empresa(page)
        raise DadoInvalido(f"loja com CNPJ {formatar_cnpj(cnpj)} não encontrada na SULTS")
    else:
        nomes = [" ".join(t.split()) for t in textos][:5]
        fechar_busca_empresa(page)
        raise DadoInvalido(f"a busca pelo CNPJ {formatar_cnpj(cnpj)} trouxe {len(textos)} lojas "
                           f"({'; '.join(nomes)}); escolha à mão")
    # 6) confirma clicando na opção (o círculo à direita da loja)
    linha = linhas.nth(escolhida)
    caixa = linha.bounding_box()
    if caixa:
        linha.click(position={"x": max(caixa["width"] - 30, 1), "y": caixa["height"] / 2})
    else:
        linha.click()
    tempo = 0
    while page.get_by_text("Selecione uma empresa.").filter(visible=True).count() and tempo <= 8000:
        page.wait_for_timeout(500)
        tempo += 500
    ag.esperar(page)
    if page.get_by_text("Selecione uma empresa.").filter(visible=True).count():
        fechar_busca_empresa(page)
        raise RuntimeError(f"a loja do CNPJ {formatar_cnpj(cnpj)} não ficou marcada no campo Empresa")
    # 7) segue para a qualificação
    escolher_no_menu(page, ID_QUALIFICACAO, (item.get("qualificacao") or QUALIFICACAO_PADRAO).strip(),
                     "qualificação")
    ag.esperar(page)
    cargo = escolher_cargo(item.get("cargo", ""), opcoes_do_menu(page, ID_CARGO))
    escolher_no_menu(page, ID_CARGO, cargo, "cargo", filtrar=True)
    log.info("Tela - loja %s, cargo SULTS '%s'", formatar_cnpj(cnpj), cargo)


def escolher_visao(page, visao: str) -> None:
    page.get_by_role("button", name=re.compile(r"Selecionar\s*$")).filter(visible=True).first.click()
    moldura = page.locator("[id$='_dlg'] iframe").filter(visible=True).first
    moldura.wait_for(state="visible", timeout=ag.TIMEOUT_MS)
    janela = moldura.content_frame
    nome = re.compile(rf"^\W*{re.escape(visao)}\s*$", re.I)
    for _pagina in range(6):  # a lista de visões tem paginação
        link = janela.get_by_role("link", name=nome)
        if ag.aparece(link, 4000):
            link.first.click()
            break
        proxima = janela.locator(".ui-paginator-next").first
        if not proxima.count() or "ui-state-disabled" in (proxima.get_attribute("class") or ""):
            page.keyboard.press("Escape")
            raise DadoInvalido(f"visão '{visao}' não existe na SULTS")
        proxima.click()
        page.wait_for_timeout(800)
    else:
        raise DadoInvalido(f"visão '{visao}' não encontrada na SULTS")
    janela.get_by_role("button", name=re.compile(r"Selecionar\s*$")).click()
    moldura.wait_for(state="hidden", timeout=ag.TIMEOUT_MS)


def criar_login(page, item: dict) -> None:
    """Visão (Módulos que terá acesso), Usuário do Login e senha definida manualmente (nunca em log)."""
    escolher_visao(page, (item.get("visao") or VISAO_PADRAO).strip())
    digitar(page.get_by_role("textbox", name="Nome do usuário"), item["login"].strip().lower(), "login")
    senha = item["senha"]
    page.get_by_role("textbox", name="Nova Senha...", exact=True).fill(senha)
    confirma = page.get_by_role("textbox", name="Confirmar nova senha...")
    confirma.fill(senha)
    confirma.press("Tab")


def salvar(page, item: dict) -> None:
    """Botão Salvar. NÃO roda em MODO_TESTE."""
    page.get_by_role("button", name=re.compile(r"Salvar\s*$")).filter(visible=True).first.click()


def confirmar(page, item: dict) -> str:
    """Depois de salvar, a SULTS abre /pessoa/i/editar/rapido/2/<id>/1. Devolve o id da pessoa."""
    try:
        page.wait_for_url(URL_SALVO, timeout=ag.TIMEOUT_MS)
    except ag.PWTimeout:
        msg = mensagens_da_tela(page)
        raise RuntimeError("a SULTS não confirmou o cadastro" + (f": {msg}" if msg else " (sem mensagem na tela)"))
    m = re.search(r"/editar/rapido/\d+/(\d+)", page.url) or re.search(r"/editar/\D*(\d+)", page.url)
    return m.group(1) if m else ""


PASSOS = [
    ("abrir_cadastro", "Abrir a tela de cadastro de pessoas", abrir_cadastro),
    ("buscar_cpf", "Procurar a pessoa pelo CPF", buscar_cpf),
    ("preencher_pessoa", "Preencher nome, e-mail e celular", preencher_pessoa),
    ("vincular_unidade", "Vincular loja (CNPJ), qualificação e cargo", vincular_unidade),
    ("criar_login", "Visão, login e senha provisória", criar_login),
    ("salvar", "Salvar o cadastro", salvar),
    ("confirmar", "Conferir o cadastro salvo", confirmar),
]
DESCRICAO = {nome: desc for nome, desc, _f in PASSOS}


# ---------------------------------------------------------------------------- apoio
def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def sem_senha(texto, senha: str) -> str:
    return str(texto).replace(senha, "••••••••") if senha else str(texto)


def ler_criados() -> list[dict]:
    if not ARQ_CRIADOS.exists():
        return []
    with open(ARQ_CRIADOS, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ja_criado(cpf: str) -> dict | None:
    return next((l for l in reversed(ler_criados()) if l.get("cpf") == cpf and l.get("situacao") == "criado"), None)


def registrar(item: dict, situacao: str, pessoa_id="", detalhe="") -> None:
    novo = not ARQ_CRIADOS.exists()
    ARQ_CRIADOS.parent.mkdir(parents=True, exist_ok=True)
    cpf = so_digitos(item.get("cpf"))
    with open(ARQ_CRIADOS, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_CRIADOS, delimiter=";", extrasaction="ignore")
        if novo:
            w.writeheader()
        w.writerow({"data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "id_pedido": item.get("id_pedido", ""),
                    "situacao": situacao, "cpf": cpf, "cpf_formatado": ag.formatar_cpf(cpf),
                    "nome": item.get("nome", ""), "cnpj_loja": so_digitos(item.get("cnpj")),
                    "login": item.get("login", ""), "pessoa_id": pessoa_id, "id_execucao": ag.ID_EXECUCAO,
                    "detalhe": sem_senha(detalhe, item.get("senha", ""))[:300]})


def problemas(item: dict) -> list[str]:
    erros = []
    if len((item.get("nome") or "").split()) < 2:
        erros.append("nome completo ausente")
    if not ag.cpf_valido(so_digitos(item.get("cpf"))):
        erros.append("CPF inválido")
    if len(so_digitos(item.get("cnpj"))) != 14:
        erros.append("CNPJ da loja inválido")
    if len(so_digitos(item.get("celular"))) not in (10, 11):
        erros.append("celular inválido (DDD + número)")
    if "@" not in (item.get("email") or ""):
        erros.append("e-mail vazio")
    if not (item.get("login") or "").strip():
        erros.append("login vazio")
    if len((item.get("senha") or "").strip()) < 8:
        erros.append("senha provisória vazia ou curta")
    return erros


def entrar_na_sults(page) -> None:
    """Abre a SULTS e faz login. Só segue se a tela inicial (Aplicativos) aparecer: nada de 'login OK' às cegas."""
    log.info("Cadastro pela tela - abrindo %s", ag.URL)
    page.goto(ag.URL)
    ag.login_se_preciso(page, ("L1", "L2", "L3"))
    texto = (page.inner_text("body") or "")[:300]
    if "Requisição inválida" in texto:
        ag.print_tela(page, "cadastro_tela_requisicao_invalida")
        raise RuntimeError("a SULTS recusou o navegador (Requisição inválida). Ela não aceita navegador sem janela: "
                           "use HEADLESS=false no .env do robô")
    senha = page.locator("input[type='password']")
    if senha.count() and senha.first.is_visible():
        ag.print_tela(page, "cadastro_tela_login")
        raise RuntimeError("a tela de login da SULTS não saiu: confira SULTS_USUARIO/SULTS_SENHA")
    try:
        ag.primeiro_visivel(page, ag.SELETORES["aplicativos"], "opção Aplicativos", timeout=ag.TIMEOUT_MS)
    except RuntimeError:
        ag.print_tela(page, "cadastro_tela_sem_inicio")
        raise RuntimeError("a tela inicial da SULTS (Aplicativos) não apareceu depois do login")
    log.info("Cadastro pela tela - login na SULTS confirmado")


@contextmanager
def sessao_navegador(headless: bool | None = None):
    """Abre o Edge (com janela, como o robô de inativação), entra na SULTS e entrega a página. Fecha no fim."""
    from playwright.sync_api import sync_playwright
    headless = ag.HEADLESS if headless is None else headless
    with sync_playwright() as pw:
        navegador = pw.chromium.launch(channel=ag.CANAL_NAVEGADOR or None, headless=headless,
                                       slow_mo=ag.LENTIDAO_MS, args=["--start-maximized"])
        try:
            page = navegador.new_context(no_viewport=True, locale="pt-BR").new_page()
            page.set_default_timeout(ag.TIMEOUT_MS)
            page.on("dialog", lambda d: d.accept())  # "sair da página?" ao trocar de pessoa no Teste
            entrar_na_sults(page)
            yield page
        finally:
            navegador.close()


# ---------------------------------------------------------------------------- processo
def cadastrar(itens: list[dict], modo_teste: bool, abrir_sessao=sessao_navegador) -> list[dict]:
    """Cadastra cada item pela tela. Para no primeiro passo não mapeado (os demais itens recebem o mesmo aviso)."""
    resultados = []
    log.info("Cadastro pela tela: %d colaborador(es) · %s", len(itens), "MODO_TESTE" if modo_teste else "produção")

    def fim(item, situacao, detalhe="", **extra):
        cpf = so_digitos(item.get("cpf"))
        r = {"id_pedido": item.get("id_pedido", ""), "cpf": cpf, "nome": item.get("nome", ""),
             "login": item.get("login", ""), "situacao": situacao,
             "detalhe": sem_senha(detalhe, item.get("senha", ""))} | extra
        resultados.append(r)
        emitir(**r)
        log.info("Tela %s (%s): %s %s", r["id_pedido"], ag.mascarar_cpf(cpf), situacao, r["detalhe"])
        return r

    fila = []
    for item in itens:
        erros = problemas(item)
        anterior = ja_criado(so_digitos(item.get("cpf")))
        if erros:
            fim(item, "invalido", "; ".join(erros))
        elif anterior:
            fim(item, "ja_existe", f"já cadastrado pela tela em {anterior['data']} (login {anterior['login']})",
                pessoa_id=anterior.get("pessoa_id", ""), origem="registro")
        else:
            fila.append(item)
    if not fila:
        return resultados

    with abrir_sessao() as page:
        for n, item in enumerate(fila):
            try:
                situacao, pessoa_id, existente = "criado", "", None
                for nome, _desc, funcao in PASSOS:
                    if modo_teste and nome in ("salvar", "confirmar"):
                        situacao = "teste"
                        break
                    retorno = funcao(page, item)
                    if nome == "buscar_cpf" and retorno:
                        situacao, existente = "ja_existe", retorno
                        break
                    if nome == "confirmar":
                        pessoa_id = str(retorno or "")
                if situacao == "ja_existe":
                    if isinstance(existente, dict):
                        quem = " ".join(x for x in (f"'{existente.get('nome')}'" if existente.get("nome") else "",
                                                    f"(código {existente['codigo']})" if existente.get("codigo")
                                                    else "") if x)
                    else:
                        quem = f"com o login {existente}"
                    fim(item, "ja_existe", f"o CPF já existe na SULTS {quem}".rstrip() + ": nada foi alterado; "
                        "confira a pessoa (pode estar inativa) e faça o vínculo/login à mão",
                        pessoa_id=existente.get("codigo", "") if isinstance(existente, dict) else "",
                        origem="sults")
                elif situacao == "teste":
                    fim(item, "teste", "tela preenchida até antes de salvar; nada foi salvo (MODO_TESTE)")
                else:
                    registrar(item, "criado", pessoa_id, "pessoa e login criados pela tela")
                    fim(item, "criado", "pessoa e login criados pela tela", pessoa_id=pessoa_id)
            except DadoInvalido as erro:
                ag.print_tela(page, f"cadastro_tela_dado_{item.get('id_pedido', '')}")
                fim(item, "invalido", f"{erro} (nada foi salvo)")
            except PassoNaoMapeado as passo:
                aviso = (f"passo '{DESCRICAO.get(str(passo), passo)}' ainda não mapeado: o cadastro pela tela "
                         "está em mapeamento (nada foi criado)")
                for resto in fila[n:]:
                    fim(resto, "nao_mapeado", aviso, passo=str(passo))
                break
            except Exception as erro:  # noqa: BLE001  (um item com problema não derruba os demais)
                ag.print_tela(page, f"cadastro_tela_{item.get('id_pedido', '')}")
                registrar(item, "erro", detalhe=str(erro))
                fim(item, "erro", str(erro))
    return resultados


def ler_linhas_csv(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    faltam = [c for c in ("id_pedido", "nome", "cpf", "login", "senha") if linhas and c not in linhas[0]]
    if faltam:
        raise ValueError(f"CSV sem as colunas: {', '.join(faltam)}")
    return linhas


def main(argv: list[str]) -> int:
    acao = argv[1] if len(argv) > 1 else ""
    if not (ag.USUARIO and ag.SENHA):
        emitir(ok=False, motivo="preencha SULTS_USUARIO e SULTS_SENHA no .env do robô (login da SULTS no navegador)")
        return 2
    try:
        if acao == "verificar-login":
            with sessao_navegador():
                pass
            emitir(ok=True, fim=True, mensagem="login na SULTS pelo navegador OK")
            return 0
        if acao == "cadastrar" and len(argv) > 2:
            res = cadastrar(ler_linhas_csv(argv[2]), ag.MODO_TESTE)
            por = {s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}}
            emitir(ok=not any(r["situacao"] == "erro" for r in res), fim=True, total=len(res), por_situacao=por)
            if por.get("nao_mapeado"):
                return 6
            return 1 if por.get("erro") else 0
    except (RuntimeError, ValueError, OSError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=False, motivo="uso: cadastro_tela.py cadastrar <colaboradores.csv> | verificar-login")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
