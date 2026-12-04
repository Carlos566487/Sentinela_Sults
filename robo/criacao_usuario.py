# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Atendimento dos chamados "Solicitação de Criação de Usuário" (assunto 9 na SULTS).

    ..\\.venv\\Scripts\\python criacao_usuario.py listar
    ..\\.venv\\Scripts\\python criacao_usuario.py atender <itens.csv>      (respeita MODO_TESTE)

    ..\\.venv\\Scripts\\python criacao_usuario.py devolver <chamado> <mensagem.txt>   (respeita MODO_TESTE)

devolver -> CPF (ou outro dado do formulário) inválido: resposta pública pedindo a correção e situação
           "Aguardando solicitante", como na inativação. Quando o solicitante responder com o CPF, vale o da resposta.
listar  -> chamados abertos do assunto (na Fila, recebidos pelo robô ou aguardando o solicitante) com os dados:
           nome completo, CPF, telefone, cargo/função, diretor responsável, CNPJ da loja e a visão pedida.
           Se o solicitante corrigiu o CPF numa resposta, vale o CPF da resposta mais recente.
atender -> caminho "NOVO" (CPF fora da Base SULTS), um chamado por vez, na mesma janela do Edge:
             1. assume o chamado, se estiver na Fila (Produção);
             2. cadastra a pessoa e o login pela tela (cadastro_tela.py, já validado);
             3. cria o e-mail corporativo no cPanel com a MESMA senha da SULTS;
             4. responde no chamado (resposta pública: usuário, e-mail e senha provisória) e encerra
                conforme FECHAR_CHAMADO.
           Teste: não assume, preenche a tela sem salvar, não cria caixa e não responde (mostra a prévia).
           CPF que já existe na SULTS ("Verificar CPF") volta "ja_existe" e nada é alterado.
           Caminho "JÁ CADASTRADO" (coluna caminho=existente, prints 7_A a 7_F): assume, abre a pessoa (Verificar CPF >
           Editar pessoa já existente), Alterar Senha > Definir Senha Manualmente > Nova/Confirmar > Salvar, troca a
           senha do e-mail no cPanel (ou cria a caixa) com a MESMA senha, responde e encerra. Pessoa INATIVA:
           antes, 'Ativar Pessoa' (print 7_G, confirmado pelo botão 'Inativar Pessoa'). Em outra loja, sem login
           ou com CPF diferente na página: "conferir", sem alterar nada (troca de vínculo aguarda prints).

O CSV de "atender" vem do painel (colunas de CAMPOS_ATENDER) e tem a senha provisória: o painel o apaga em seguida.
A senha nunca vai para log, histórico ou resultado; só para a resposta pública do chamado (decisão de 04/12/2026).
Saída para o painel: "@@RESULTADO {json}". Códigos: 0 ok, 1 erro, 2 configuração, 6 tela não mapeada.
"""
import contextlib
import csv
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))

import agente_inativacao_sults as ag  # noqa: E402  (.env, log diário, API e navegador)
import sults_api  # noqa: E402

log = ag.log
MARCA = "@@RESULTADO "
CATEGORIA_CRIACAO_ID = int(os.getenv("CRIACAO_CATEGORIA_ID", "9").strip() or 9)
STATUS_CRIACAO = "NEW,IN_PROGRESS,AWAITING_ASSIGNEE,AWAITING_REQUESTER"
ARQ_ATENDIDOS = ag.PASTA_HISTORICO / "criacao_atendidos.csv"  # sem senha
CAMPOS_ATENDIDOS = ["data", "chamado", "situacao", "cpf", "nome", "login", "email", "detalhe"]
CAMPOS_ATENDER = ["chamado", "onde", "nome", "cpf", "celular", "cnpj", "unidade", "cargo", "visao", "qualificacao",
                  "login", "senha", "diretor", "caminho", "mesma_loja", "mensagem"]
ROTULOS = {"nome": "Nome completo do colaborador", "cpf": "CPF do colaborador", "telefone": "Telefone de contato",
           "cargo": "Cargo / Função", "diretor": "Nome do Diretor Responsável", "cnpj": "CNPJ da loja"}
_VISAO = re.compile(r"visualiza\w*\s+o\s+colaborador.*?acesso\?\s*\n?\s*(.+)", re.I)


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False, default=str), flush=True)


def so_digitos(t) -> str:
    return re.sub(r"\D", "", str(t or ""))


def sem_senha(texto, senha: str) -> str:
    texto = str(texto or "")
    return texto.replace(senha, "••••••••") if senha else texto


# ---------------------------------------------------------------------------- leitura do chamado
def ler_formulario(eventos: list[dict]) -> dict | None:
    """Primeiro formulário da timeline -> {nome, cpf, telefone, cargo, diretor, cnpj, visao} (valores brutos)."""
    for ev in sorted(eventos or [], key=lambda e: e.get("createdAt") or ""):
        html = ((ev.get("comment") or {}).get("messageHtml")) or ""
        if not sults_api.extrair_campo(html, ROTULOS["cpf"]):
            continue
        dados = {k: sults_api.extrair_campo(html, rotulo).strip() for k, rotulo in ROTULOS.items()}
        m = _VISAO.search(sults_api.html_para_texto(html))
        dados["visao"] = m[1].strip() if m else ""
        return dados
    return None


def cpf_corrigido(eventos: list[dict]) -> str:
    """CPF válido da resposta mais recente do solicitante (como na inativação); '' se não houver ou se ambíguo."""
    for resposta in reversed(sults_api.respostas_com_cpf(eventos, ignorar_usuario=ag.SULTS_API_USUARIO_ID)):
        validos = {c for c in resposta["cpfs"] if ag.cpf_valido(c)}
        if len(validos) == 1:
            return validos.pop()
        if len(validos) > 1:
            return ""
    return ""


def listar(api) -> list[dict]:
    robo = str(ag.SULTS_API_USUARIO_ID)
    saida = []
    for c in sorted(api.listar_chamados(categoryId=CATEGORIA_CRIACAO_ID, status=STATUS_CRIACAO),
                    key=lambda c: c.get("openedAt") or ""):
        resp = ag._responsavel_id(c)
        onde = "robo" if resp == robo else ("fila" if not resp else "outro")
        item = {"chamado": str(c.get("id")), "status": c.get("status", ""), "onde": onde,
                "responsavel": (c.get("assigneeUser") or {}).get("name", "") if onde == "outro" else "",
                "aberto_em": c.get("openedAt") or "", "solicitante": (c.get("requesterUser") or {}).get("name", ""),
                "unidade_solicitante": (c.get("company") or {}).get("name", ""), "leitura": "ok"}
        try:
            eventos = api.timeline(c["id"])
        except sults_api.ApiErro as erro:
            saida.append(item | {"leitura": f"timeline não lida: {erro}"})
            continue
        form = ler_formulario(eventos)
        if not form:
            saida.append(item | {"leitura": "formulário não encontrado no chamado"})
            continue
        corrigido = cpf_corrigido(eventos)
        saida.append(item | form | {"cpf_formulario": so_digitos(form["cpf"]),
                                    "cpf": corrigido or so_digitos(form["cpf"]),
                                    "cpf_da_resposta": bool(corrigido)})
    return saida


# ---------------------------------------------------------------------------- registro local (sem senha)
def ler_atendidos() -> list[dict]:
    if not ARQ_ATENDIDOS.exists():
        return []
    with open(ARQ_ATENDIDOS, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ultimo_atendimento(chamado: str) -> dict | None:
    return next((l for l in reversed(ler_atendidos()) if l.get("chamado") == str(chamado)), None)


def registrar(item: dict, situacao: str, detalhe: str = "", email: str = "") -> None:
    novo = not ARQ_ATENDIDOS.exists()
    with open(ARQ_ATENDIDOS, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_ATENDIDOS, delimiter=";")
        if novo:
            w.writeheader()
        w.writerow({"data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "chamado": item.get("chamado", ""),
                    "situacao": situacao, "cpf": ag.mascarar_cpf(so_digitos(item.get("cpf"))),
                    "nome": item.get("nome", ""), "login": item.get("login", ""), "email": email,
                    "detalhe": sem_senha(detalhe, item.get("senha", ""))[:300]})


# ---------------------------------------------------------------------------- resposta ao solicitante
def mensagem_criado(item: dict, email: str, mascarar: bool = False) -> str:
    """Resposta PÚBLICA no chamado (decisão de 04/12/2026): usuário, e-mail e senha provisória. Sem CPF.
    mensagem=whatsapp: padrão "mensagem-de-fechamento-de-chamado" (mensagem_acesso.py), com a mesma senha no e-mail e
    na SULTS; se faltar um campo ou a configuração, volta à mensagem padrão (o aviso vai para o log)."""
    if item.get("mensagem") == "whatsapp":
        import mensagem_acesso
        senha = "••••••••" if mascarar else item.get("senha")
        texto, aviso = mensagem_acesso.gerar(item.get("nome"), email, senha, item.get("login"), senha)
        if texto:
            return mensagem_acesso.para_html(texto)
        log.warning("Criação #%s - %s Usando a mensagem padrão.", item.get("chamado", ""), aviso)
    primeiro = (str(item.get("nome") or "").split() or [""])[0].capitalize()
    if item.get("caminho") == "existente":
        acesso = (f"Olá! {primeiro} já tinha acesso ao SULTS: definimos uma nova senha provisória, a mesma para o "
                  "SULTS e para o e-mail corporativo, e ela deve ser trocada no primeiro acesso. ")
    else:
        acesso = (f"Olá! O acesso de {primeiro} ao SULTS, à Universidade Diniz e ao e-mail corporativo foi criado. "
                  "A senha provisória é a mesma para o SULTS e para o e-mail e deve ser trocada no primeiro acesso. ")
    return sults_api.montar_mensagem_formulario(
        [("Colaborador", str(item.get("nome") or "").upper()), ("Usuário SULTS", item.get("login")),
         ("E-mail corporativo", email), ("Senha provisória", "••••••••" if mascarar else item.get("senha"))],
        observacao=acesso + f"Atendimento automático do {ag.NOME_PROJETO}.")


def responder_e_encerrar(api, item: dict, email: str) -> str:
    """Resposta pública + encerramento conforme FECHAR_CHAMADO. Devolve o que foi feito (texto)."""
    chamado = item["chamado"]
    status = None if ag.FECHAR_CHAMADO == "nao" else "RESOLVED"
    api.adicionar_interacao(chamado, mensagem_criado(item, email), privada=False, status=status or "IN_PROGRESS")
    if ag.FECHAR_CHAMADO == "concluir":
        api.concluir(chamado)
        return f"resposta enviada e chamado #{chamado} concluído"
    if status:
        return f"resposta enviada e chamado #{chamado} resolvido"
    return f"resposta enviada no chamado #{chamado} (FECHAR_CHAMADO=nao: continua aberto)"


def devolver(api, chamado: str, mensagem: str, modo_teste: bool) -> dict:
    """Pede a correção ao solicitante (Aguardando solicitante). Nada muda no cadastro. {ok, interacao_id, teste}."""
    import html as html_lib
    if modo_teste:
        log.info("Criação #%s - MODO_TESTE: pedido de correção NÃO enviado", chamado)
        return {"ok": True, "chamado": chamado, "interacao_id": "", "teste": True}
    corpo = "".join(f"<p>{html_lib.escape(l.strip())}</p>" for l in mensagem.splitlines() if l.strip())
    interacao = str(api.adicionar_interacao(chamado, corpo, privada=False, status="AWAITING_REQUESTER") or "")
    registrar({"chamado": chamado}, "devolvido", "pedida a correção dos dados ao solicitante")
    log.info("Criação #%s - devolvido ao solicitante (interação %s)", chamado, interacao or "?")
    return {"ok": True, "chamado": chamado, "interacao_id": interacao, "teste": False}


# ---------------------------------------------------------------------------- atendimento (caminho NOVO)
def problemas(item: dict) -> list[str]:
    import cadastro_tela as ct
    if item.get("caminho") == "existente":
        erros = [] if ag.cpf_valido(so_digitos(item.get("cpf"))) else ["CPF inválido"]
        if len((item.get("senha") or "").strip()) < 8:
            erros.append("senha provisória vazia ou curta")
        return erros + ([] if so_digitos(item.get("chamado")) else ["sem número de chamado"])
    erros = ct.problemas(item | {"email": "x@" + os.getenv("CPANEL_FRANQUIAS_DOMINIO", "dominio")})
    if not so_digitos(item.get("chamado")):
        erros.append("sem número de chamado")
    if not (item.get("visao") or "").strip():
        erros.append("visão de acesso não definida")
    return erros


def atender(itens: list[dict], api, cpanel, modo_teste: bool, abrir_sessao=None) -> list[dict]:
    import abertura_chamados as ab
    import cadastro_tela as ct
    abrir_sessao = abrir_sessao or ct.sessao_navegador
    resultados = []
    log.info("Criação de usuário: %d chamado(s) · %s", len(itens), "MODO_TESTE" if modo_teste else "produção")

    def fim(item, situacao, detalhe="", **extra):
        r = {"chamado": item.get("chamado", ""), "nome": item.get("nome", ""), "login": item.get("login", ""),
             "situacao": situacao, "detalhe": sem_senha(detalhe, item.get("senha", ""))} | extra
        resultados.append(r)
        emitir(**r)
        log.info("Criação #%s (%s): %s %s", r["chamado"], ag.mascarar_cpf(so_digitos(item.get("cpf"))), situacao,
                 r["detalhe"])
        if not modo_teste and situacao not in ("teste",):
            registrar(item, situacao, r["detalhe"], extra.get("email", ""))
        return r

    fila = []
    for item in itens:
        item = {k: str(v or "").strip() for k, v in item.items()}
        item["login"] = item.get("login", "").lower()
        item["id_pedido"] = f"SC{item.get('chamado', '')}"
        item["email"] = f"{item['login']}@{cpanel.dominio}" if cpanel else ""
        erros = problemas(item)
        anterior = ultimo_atendimento(item.get("chamado", ""))
        if erros:
            fim(item, "invalido", "; ".join(erros))
        elif anterior and anterior.get("situacao") == "concluido":
            fim(item, "concluido", f"já atendido em {anterior['data']} (login {anterior['login']})",
                email=anterior.get("email", ""))
        elif cpanel is None:
            fim(item, "erro", "cPanel não configurado (CPANEL_FRANQUIAS_* no .env): o e-mail é obrigatório")
        else:
            fila.append(item)
    if not fila:
        return resultados

    try:
        logins_email = cpanel.listar_logins()
    except Exception as erro:  # noqa: BLE001
        for item in fila:
            fim(item, "erro", f"cPanel indisponível: {erro}")
        return resultados

    with abrir_sessao() as page:
        for n, item in enumerate(fila):
            email = item["email"]
            try:
                # 1. assumir (só Produção; no Teste nada muda na SULTS). Outra loja: nem assume (aguarda prints)
                if item.get("caminho") == "existente" and item.get("mesma_loja") not in ("1", "true", "True"):
                    raise Conferir("a pessoa está em outra loja: a troca do vínculo aguarda o mapeamento da tela "
                                   "(prints)")
                if not modo_teste and item.get("onde") == "fila":
                    ag.assumir_chamado_api(page.context, page, api, {"id": item["chamado"], "assigneeUser": None})

                if item.get("caminho") == "existente":
                    situacao, detalhe, extra = atender_existente(page, api, cpanel, item, modo_teste, logins_email)
                    fim(item | {"login": extra.get("login", item["login"])}, situacao, detalhe, **extra)
                    continue

                # 2. pessoa e login pela tela (sem repetir quem o robô já criou numa execução interrompida)
                criado_antes = ct.ja_criado(so_digitos(item["cpf"]))
                if criado_antes and criado_antes.get("situacao") == "criado":
                    if criado_antes.get("login") and criado_antes["login"].lower() != item["login"]:
                        fim(item, "invalido", f"a pessoa já foi criada pelo robô com o login {criado_antes['login']}: "
                            "use esse login")
                        continue
                    situacao_tela = "criado"
                else:
                    situacao_tela = ct.cadastrar([item], modo_teste, lambda: contextlib.nullcontext(page))[-1]
                    if situacao_tela["situacao"] == "nao_mapeado":
                        for resto in fila[n:]:
                            fim(resto, "nao_mapeado", situacao_tela["detalhe"])
                        break
                    if situacao_tela["situacao"] == "ja_existe":
                        fim(item, "ja_existe", "o CPF já existe na SULTS (pode estar inativo ou em outra loja): é o "
                            "caminho 'já cadastrado', que aguarda o mapeamento da troca de senha. Nada foi alterado",
                            pessoa_id=situacao_tela.get("pessoa_id", ""))
                        continue
                    if situacao_tela["situacao"] != ("teste" if modo_teste else "criado"):
                        fim(item, situacao_tela["situacao"], situacao_tela["detalhe"])
                        continue
                    situacao_tela = situacao_tela["situacao"]

                # 3. e-mail com a mesma senha
                if modo_teste:
                    caixa = "já existe (será usada?)" if item["login"] in logins_email else "seria criada"
                    fim(item, "teste", f"tela preenchida sem salvar; caixa {email} {caixa}; nada foi enviado",
                        previa=mensagem_criado(item, email, mascarar=True), email=email)
                    continue
                if ab.caixa_criada_pelo_robo(item["id_pedido"]):
                    feito_email = f"e-mail {email} já criado"
                else:
                    sit, feito_email = ab.criar_caixa(cpanel, item["id_pedido"], item["login"], item["senha"],
                                                      logins_email)
                    if sit != "criada":
                        fim(item, "erro", f"pessoa e login criados na SULTS, mas {feito_email}. O chamado NÃO foi "
                            "respondido: crie o e-mail e responda à mão", email=email)
                        continue

                # 4. resposta pública e encerramento
                feito = responder_e_encerrar(api, item, email)
                fim(item, "concluido", f"pessoa e login criados pela tela; {feito_email}; {feito}", email=email,
                    pessoa_id=str(criado_antes.get("pessoa_id", "")) if criado_antes else "")
            except Conferir as erro:
                fim(item, "conferir", f"{erro}. Nada foi alterado na SULTS nem no e-mail")
            except ag.ParadaControlada as erro:
                fim(item, "erro", f"{erro} (nada foi cadastrado neste chamado)")
            except sults_api.ApiErro as erro:
                fim(item, "erro", f"API da SULTS: {erro}. Confira o chamado antes de repetir", email=email)
            except Exception as erro:  # noqa: BLE001  (um chamado com problema não derruba os demais)
                ag.print_tela(page, f"criacao_{item.get('chamado', '')}")
                fim(item, "erro", str(erro))
    return resultados


# ---------------------------------------------------------------------------- caminho JÁ CADASTRADO (prints 7_A a 7_F)
class Conferir(Exception):
    """Situação que o robô não resolve sozinho: nada foi alterado na SULTS."""


def abrir_pessoa_existente(page, item: dict):
    """7 e 7_A: + Nova Pessoa > CPF > Verificar CPF > 'Editar pessoa já existente'. Devolve a guia da pessoa."""
    import cadastro_tela as ct
    ct.abrir_cadastro(page, item)
    existente = ct.buscar_cpf(page, item)
    if not existente:
        raise Conferir("o CPF não existe na SULTS (a Base está desatualizada?): use o caminho Novo")
    editar = ag.primeiro_visivel(page, ag.SELETORES["editar_existente"], "Editar pessoa já existente")
    aba = ag.clicar_e_seguir(page.context, page, editar)
    ag.esperar(aba)
    ag.aparece(ag.botao_exato(aba, "Alterar Senha").or_(ag.botao_exato(aba, "Ativar Pessoa")), ag.TIMEOUT_MS)
    return aba


def reativar_pessoa(aba, salvar: bool) -> bool:
    """7_G: 'Mais ações' > Ativar Pessoa (botão verde) e, se a SULTS pedir, 'Sim'. Confere que o botão vermelho
    'Inativar Pessoa' apareceu. Teste (salvar=False): não clica. Devolve True se reativou."""
    ativar = ag.botao_exato(aba, "Ativar Pessoa")
    if not ag.aparece(ativar, 5000):
        raise RuntimeError("botão 'Ativar Pessoa' não encontrado na página da pessoa")
    if not salvar:
        log.info("Criação - MODO_TESTE: a pessoa está inativa e seria reativada (nada foi clicado)")
        return False
    log.info("Criação - Reativando a pessoa (Ativar Pessoa)")
    ativar.first.scroll_into_view_if_needed()
    ativar.first.click()
    sim = ag.botao_exato(aba, "Sim")
    if ag.aparece(sim, 5000):
        log.info("Criação - Confirmando a reativação ('Sim')")
        sim.first.click()
    ag.esperar(aba)
    if not ag.aparece(ag.botao_exato(aba, "Inativar Pessoa"), ag.TIMEOUT_MS):
        ag.print_tela(aba, "reativacao_nao_confirmada")
        raise RuntimeError("a SULTS não confirmou a reativação (o botão 'Inativar Pessoa' não apareceu)")
    ag.print_tela(aba, "pessoa_reativada")
    log.info("Criação - Pessoa reativada (botão 'Inativar Pessoa' presente)")
    return True


def definir_senha(aba, senha: str, salvar: bool) -> None:
    """7_B a 7_F: Alterar Senha > Definir Senha Manualmente > Nova Senha e Confirmar > Salvar (só em Produção)."""
    aba.get_by_role("button", name=re.compile(r"Alterar Senha\s*$")).filter(visible=True).first.click()
    aba.get_by_text("Definir Senha Manualmente", exact=True).filter(visible=True).first.click()
    nova = aba.get_by_role("textbox", name="Nova Senha...", exact=True)
    nova.wait_for(state="visible", timeout=ag.TIMEOUT_MS)
    nova.fill(senha)
    confirma = aba.get_by_role("textbox", name="Confirmar nova senha...")
    confirma.fill(senha)
    confirma.press("Tab")
    if not salvar:
        return
    aba.get_by_role("button", name=re.compile(r"Salvar\s*$")).filter(visible=True).first.click()
    # salvo: o quadro "Criar nova senha" fecha; erro: a SULTS mostra a mensagem e o quadro continua
    for _ in range(int(ag.TIMEOUT_MS / 500)):
        import cadastro_tela as ct
        erro = ct.mensagens_da_tela(aba)
        if erro and re.search(r"erro|inv[aá]lid|obrigat|n[aã]o confere|diferente", erro, re.I):
            raise RuntimeError(f"a SULTS recusou a nova senha: {sem_senha(erro, senha)}")
        if not nova.is_visible():
            return
        aba.wait_for_timeout(500)
    raise RuntimeError("a SULTS não confirmou a nova senha (o quadro 'Criar nova senha' continuou aberto)")


def atender_existente(page, api, cpanel, item: dict, modo_teste: bool, logins_email: set) -> tuple[str, str, dict]:
    """Nova senha (a mesma) na SULTS e no e-mail; cria a caixa se não houver; responde e encerra.
    Devolve (situacao, detalhe, extra). Pessoa inativa ou em outra loja: Conferir (aguarda prints)."""
    import inativacao_email as pos
    if item.get("mesma_loja") not in ("1", "true", "True"):
        raise Conferir("a pessoa está em outra loja: a troca do vínculo aguarda o mapeamento da tela (prints)")
    aba = abrir_pessoa_existente(page, item)
    try:
        pessoa = pos.ler_pessoa_na_tela(aba.context) or {}
        if so_digitos(pessoa.get("cpf")) != so_digitos(item["cpf"]):
            raise Conferir("o CPF da página da pessoa não é o do chamado")
        login = (pessoa.get("login") or "").strip().lower()
        if not login:
            raise Conferir("a pessoa não tem Usuário do Login na SULTS")
        item = item | {"login": login}
        email = f"{login}@{cpanel.dominio}"
        inativa = bool(pessoa.get("ativar_pessoa"))
        reativada = False
        if inativa:  # 7_G, antes dos passos 7_B a 7_F (decisão de 04/12/2026: recontratação = reativar)
            reativada = reativar_pessoa(aba, salvar=not modo_teste)
        try:
            definir_senha(aba, item["senha"], salvar=not modo_teste)
        except Exception as erro:  # noqa: BLE001
            if modo_teste and inativa:
                log.info("Criação - MODO_TESTE: 'Alterar Senha' só aparece depois de reativar (%s)",
                         type(erro).__name__)
            elif reativada:
                raise RuntimeError(f"pessoa REATIVADA, mas a nova senha não foi salva: {erro}. O chamado NÃO foi "
                                   "respondido") from erro
            else:
                raise
    finally:
        if aba is not page:
            aba.close()
    tem_caixa = login in logins_email
    reativou = "pessoa reativada; " if reativada else ""
    if modo_teste:
        acao = "a senha seria trocada" if tem_caixa else "a caixa seria criada"
        antes = "pessoa INATIVA: seria reativada (Ativar Pessoa); " if inativa else ""
        return "teste", (f"{antes}página da pessoa aberta e nova senha preenchida sem salvar (login {login}); e-mail {email}: "
                         f"{acao}; nada foi enviado"), {"previa": mensagem_criado(item, email, mascarar=True),
                                                       "email": email, "login": login}
    if tem_caixa:
        try:
            cpanel.alterar_senha(login, item["senha"])
            feito_email = f"nova senha no e-mail {email}"
        except Exception as erro:  # noqa: BLE001
            return "erro", (f"nova senha salva na SULTS, mas o e-mail {email} não foi alterado "
                            f"({sem_senha(erro, item['senha'])}). O chamado NÃO foi respondido"), {"email": email,
                                                                                                    "login": login}
    else:
        import abertura_chamados as ab
        sit, feito_email = ab.criar_caixa(cpanel, item["id_pedido"], login, item["senha"], logins_email)
        if sit != "criada":
            return "erro", (f"nova senha salva na SULTS, mas {feito_email}. O chamado NÃO foi respondido"), {
                "email": email, "login": login}
    feito = responder_e_encerrar(api, item, email)
    return "concluido", f"{reativou}nova senha na SULTS (login {login}); {feito_email}; {feito}", {"email": email,
                                                                                         "login": login}


def ler_itens(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    faltam = [c for c in ("chamado", "nome", "cpf", "login", "senha") if linhas and c not in linhas[0]]
    if faltam:
        raise ValueError(f"CSV sem as colunas: {', '.join(faltam)}")
    return linhas


def main(argv: list[str]) -> int:
    acao = argv[1] if len(argv) > 1 else ""
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        emitir(ok=False, motivo=f"API do SULTS não configurada: {motivo}")
        return 2
    try:
        api = ag.criar_api()
        if acao == "listar":
            itens = listar(api)
            emitir(ok=True, fim=True, chamados=itens, robo_id=str(ag.SULTS_API_USUARIO_ID))
            return 0
        if acao == "devolver" and len(argv) > 3:
            with open(argv[3], encoding="utf-8") as f:
                emitir(fim=True, **devolver(api, so_digitos(argv[2]), f.read(), ag.MODO_TESTE))
            return 0
        if acao == "atender" and len(argv) > 2:
            if not (ag.USUARIO and ag.SENHA):
                emitir(ok=False, motivo="preencha SULTS_USUARIO e SULTS_SENHA no .env do robô")
                return 2
            import inativacao_email
            res = atender(ler_itens(argv[2]), api, inativacao_email.criar_cpanel(), ag.MODO_TESTE)
            por = {s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}}
            emitir(ok=not por.get("erro"), fim=True, total=len(res), por_situacao=por)
            return 6 if por.get("nao_mapeado") else (1 if por.get("erro") else 0)
    except sults_api.ApiTokenInvalido:
        emitir(ok=False, motivo="a API recusou o token (401): gere um token v2 novo")
        return 2
    except (sults_api.ApiErro, RuntimeError, ValueError, OSError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=False, motivo="uso: criacao_usuario.py listar | atender <itens.csv> | devolver <chamado> <msg.txt>")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
