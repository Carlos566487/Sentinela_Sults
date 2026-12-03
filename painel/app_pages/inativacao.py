"""Inativação de usuários na SULTS.

Uso do dia a dia (aba "Atender chamados"):
  1. O painel consulta pela API os pedidos de inativação aguardando e já faz uma pré-checagem.
  2. Um clique atende os pedidos: o robô inativa e, com a garantia do botão verde, encerra o chamado.
  3. O que não deu certo aparece com o próximo passo; dados errados voltam ao solicitante com um clique.
"""
from datetime import datetime

import pandas as pd
import streamlit as st

from core import armazenamento as arm
from core import fontes, regras, robo_inativacao as robo, sults, ui
from core import validacao as v

base, _ = fontes.base_sults()
unid = fontes.unidades()
st.session_state.setdefault("inat_ver", 0)

robo_ok, robo_info = robo.disponivel()
cfg = robo.config_robo() if robo_ok else {"api_ok": False, "motivo": robo_info, "login_ok": False, "fechar": "nao",
                                          "mensagem": robo.MENSAGEM_PADRAO, "privado": False, "conferir_nome": True,
                                          "aguardando_solicitante": False,
                                          "cpanel_ok": False, "email_inativacao": "nao"}
ocupado = robo.execucao_em_andamento() if robo_ok else None
tem_operador = bool((st.session_state.get("operador") or "").strip())

MODOS = {"teste": "Teste", "real": "Produção"}
STATUS_SULTS = {"NEW": "Novo", "IN_PROGRESS": "Em andamento", "AWAITING_ASSIGNEE": "Aguardando responsável",
                "AWAITING_REQUESTER": "Aguardando solicitante"}


def _nome_chave(nome: str) -> str:
    return " ".join(v.sem_acento(str(nome or "")).lower().split())


def _hora_local(iso: str) -> str:
    try:
        t = pd.to_datetime(iso, utc=True)
        try:
            t = t.tz_convert("America/Sao_Paulo")
        except Exception:  # noqa: BLE001  (sem base de fusos: Brasília = UTC-3)
            t = t - pd.Timedelta(hours=3)
        return t.strftime("%d/%m %H:%M")
    except (ValueError, TypeError):
        return ""


# ================================================================== topo: situação e modo
with st.container(border=True):
    c_sit, c_modo = st.columns([3, 2], vertical_alignment="center")
    with c_sit:
        chips = st.container(horizontal=True, gap="small")
        if not robo_ok:
            chips.badge("Robô não encontrado", icon=":material/smart_toy:", color="red")
        else:
            chips.badge("Robô instalado", icon=":material/smart_toy:", color="green")
            chips.badge("Login da SULTS" if cfg["login_ok"] else "Login não configurado", icon=":material/key:",
                        color="green" if cfg["login_ok"] else "red")
            chips.badge("API ligada" if cfg["api_ok"] else "API desligada", icon=":material/api:",
                        color="green" if cfg["api_ok"] else "orange")
            if ocupado:
                chips.badge(f"Robô trabalhando desde {ocupado.get('inicio', '?')}", icon=":material/hourglass_top:",
                            color="violet")
            else:
                chips.badge("Robô livre", icon=":material/check_circle:", color="green")
        if not robo_ok:
            st.caption(robo_info)
        elif not cfg["api_ok"]:
            st.caption(f"API: {cfg['motivo']}. Sem a API o robô lê a tela da SULTS (mais lento) e não encerra chamados.")
        if ocupado:
            st.caption(f":material/info: Em andamento: {ocupado.get('descricao', '')} · "
                       f"{ocupado.get('operador') or 'operador não informado'}. Aguarde terminar para iniciar outra.")
    with c_modo:
        modo = st.segmented_control("Modo de execução", list(MODOS), format_func=MODOS.get, default="teste",
                                    key="inat_modo", disabled=not robo_ok,
                                    help="Teste: o robô faz todo o caminho e clica em \"Não\" na confirmação. Nada é inativado "
                                         "e nenhuma mensagem é enviada. Produção: inativa de verdade.") or "teste"
        if modo == "real":
            st.badge("Ações reais na SULTS", icon=":material/warning:", color="red")
        else:
            st.badge("Teste: ninguém é inativado", icon=":material/science:", color="blue")
        conferir_nome = st.toggle(
            "Conferir o nome do colaborador", value=cfg.get("conferir_nome", True), key="inat_conferir_nome",
            disabled=not robo_ok,
            help="Ligado: antes de inativar, o robô compara o nome do chamado com o nome que a SULTS mostra para o "
                 "CPF e para se forem diferentes. Desligado: inativa só pelo CPF (o nome não é comparado). "
                 "O padrão vem de CONFERIR_NOME no .env do robô.")
        if not conferir_nome:
            st.caption(":orange[:material/badge: Inativação **só pelo CPF**: o nome do chamado não é conferido. "
                       "Confira o CPF com atenção.]")
        aguardando_solicitante = st.toggle(
            "Incluir chamados \"Aguardando solicitante\"", value=cfg.get("aguardando_solicitante", False),
            key="inat_aguardando_solicitante", disabled=not (robo_ok and cfg["api_ok"]),
            help="Ligado: a lista e o robô também tratam os chamados de inativação com status Aguardando "
                 "solicitante (por exemplo, os devolvidos para corrigir o CPF). Se o solicitante respondeu com o "
                 "CPF, vale o CPF da resposta mais recente. Precisa da API. O padrão vem de "
                 "INCLUIR_AGUARDANDO_SOLICITANTE no .env do robô.")
        if not cfg["api_ok"]:
            aguardando_solicitante = False
        opcoes_email = {"nao": "Manter", "suspender": "Inativar", "excluir": "Excluir"}
        email_inativacao = st.radio(
            "E-mail do colaborador no cPanel", list(opcoes_email), format_func=opcoes_email.get, horizontal=True,
            index=list(opcoes_email).index(cfg.get("email_inativacao", "nao")), key="inat_email_cpanel",
            disabled=not (robo_ok and cfg.get("cpanel_ok")),
            help="Depois da inativação confirmada (botão verde 'Ativar Pessoa'), o robô lê o e-mail na página da "
                 "pessoa na SULTS e trata a caixa @franquias no cPanel. Manter: não mexe no e-mail. Inativar: "
                 "suspende a caixa (bloqueia acesso, recebimento e envio) sem apagar nada; dá para reativar no "
                 "cPanel. Excluir: apaga a caixa COM as mensagens. Só age se o CPF da página for o do chamado e "
                 "houver uma única caixa do domínio. No Teste só informa o que seria feito. O padrão vem de "
                 "EMAIL_INATIVACAO no .env do robô.")
        if not cfg.get("cpanel_ok"):
            email_inativacao = "nao"
            st.caption(":material/link_off: Inativar/excluir o e-mail indisponível: cPanel não configurado no .env "
                       "do robô.")
        elif email_inativacao == "excluir" and modo == "real":
            st.caption(":red[:material/delete_forever: A caixa de e-mail e **todas as mensagens** serão apagadas. "
                       "Não há como desfazer.]")
        elif email_inativacao == "suspender" and modo == "real":
            st.caption(":orange[:material/block: A caixa de e-mail será suspensa (acesso, recebimento e envio). "
                       "As mensagens ficam guardadas e dá para reativar no cPanel.]")
modo_teste = modo != "real"

if not tem_operador:
    ui.exigir_operador()

# ------------------------------------------------------------------ mensagens da última ação
if msg := st.session_state.pop("inat_msg", None):
    tipo, texto, log, resposta = msg
    (st.success if tipo == "ok" else st.warning)(texto)
    if log:
        with st.expander("Registro técnico da execução", icon=":material/terminal:"):
            st.code("\n".join(log[-300:]), language=None)
    if resposta:
        ui.mensagem_chamado("Resposta sugerida para o chamado", resposta)


def executar_com_andamento(gerar_eventos, titulo: str, ao_resultado=None):
    """Roda o robô mostrando o andamento em frases simples. Devolve (log, resultados, fim) ou None se ocupado."""
    andamento = st.status(titulo, expanded=True)
    visto = {"n": 0, "ultima": None}

    def ao_log(linhas):
        for linha in linhas[visto["n"]:]:
            frase = robo.etapa_amigavel(linha)
            if frase and frase != visto["ultima"]:
                andamento.markdown(f":material/arrow_right: {frase}…")
                andamento.update(label=f"{titulo} · {frase}")
                visto["ultima"] = frase
        visto["n"] = len(linhas)

    def ao_res(d):
        if d.get("chamado"):
            c = robo.classificar(d)
            andamento.markdown(f"{c['icone']} **#{d['chamado']}** {d.get('nome') or ''} · {c['titulo']}")
        if ao_resultado:
            ao_resultado(d)

    try:
        log, resultados, fim = robo.acompanhar(gerar_eventos(), ao_log, ao_res)
    except robo.RoboOcupado as erro:
        andamento.update(label=str(erro), state="error", expanded=False)
        return None
    codigo = fim.get("codigo", 1)
    andamento.update(label=f"{titulo} · {'concluído' if codigo == 0 else fim.get('mensagem', 'não concluído')}",
                     state="complete" if codigo == 0 else "error", expanded=False)
    return log, resultados, fim


def resumo(resultados: list[dict]) -> str:
    cont = pd.Series([robo.classificar(r)["titulo"] for r in resultados]).value_counts()
    return "; ".join(f"{n} × {t.lower()}" for t, n in cont.items())


def caixa_correcao(candidatos: list[dict], chave: str):
    """Pedir correção ao solicitante (chamado volta para 'Aguardando solicitante' com a mensagem)."""
    if not candidatos:
        return
    with st.container(border=True):
        st.markdown("**:material/edit_note: Pedir correção ao solicitante**")
        st.caption("O chamado volta para *Aguardando solicitante* com a mensagem abaixo e sai da fila do robô até "
                   "o solicitante responder. Nada é alterado no cadastro da pessoa.")
        opcoes = {c["chamado"]: c for c in candidatos}
        escolhido = st.selectbox(
            "Chamado", list(opcoes), key=f"{chave}_chamado",
            format_func=lambda n: f"#{n} · {opcoes[n].get('nome') or 'sem nome'} · {robo.classificar(opcoes[n])['titulo']}")
        alvo = opcoes[escolhido]
        texto = st.text_area("Mensagem ao solicitante", key=f"{chave}_msg_{escolhido}", height=110,
                             value=robo.MENSAGEM_CORRECAO.format(motivo=robo.motivo_correcao(alvo)))
        if not cfg["api_ok"]:
            st.caption(f":material/link_off: Indisponível: {cfg['motivo']}.")
        elif modo_teste:
            st.caption(":material/science: No Teste a mensagem não é enviada. Mude para **Produção** para enviar.")
        if st.button("Enviar ao solicitante", icon=":material/send:", key=f"{chave}_enviar",
                     disabled=not (cfg["api_ok"] and tem_operador and texto.strip()) or modo_teste):
            with st.spinner(f"Enviando a mensagem no chamado #{escolhido}…"):
                res = robo.pedir_correcao(escolhido, texto.strip(), modo_teste=False)
            ok = bool(res.get("ok"))
            arm.registrar("Inativação de usuário", "Pedir correção ao solicitante", "Sucesso" if ok else "Falha",
                          ui.operador(), referencia=f"Chamado {escolhido}", cpf=v.mascarar_cpf(alvo.get("cpf", "")),
                          nome=alvo.get("nome", ""), detalhe=res.get("motivo", "") or f"interação {res.get('interacao_id', '')}")
            st.session_state.pop("inat_sit", None)
            st.session_state.inat_msg = (
                "ok" if ok else "erro",
                f"Chamado #{escolhido} devolvido ao solicitante." if ok
                else f"Não foi possível devolver o chamado #{escolhido}: {res.get('motivo', '')}", [], "")
            st.rerun()


aba_atender, aba_fila, aba_hist = st.tabs([
    ":material/support_agent: Atender chamados",
    ":material/fact_check: Conferência manual",
    ":material/history: Histórico e pendências",
])

# ================================================================== aba 1: atender chamados (uso diário)
with aba_atender:
    if not robo_ok:
        st.error(robo_info, icon=":material/smart_toy:")
    else:
        # ---------------- 1. pedidos aguardando (API, sem abrir o navegador)
        sit = st.session_state.get("inat_sit")
        if sit is not None and sit.get("_aguardando_solicitante") != aguardando_solicitante:
            sit = None  # a chave mudou: consulta de novo com o filtro de status certo
        topo = st.container(horizontal=True, vertical_alignment="center")
        topo.markdown("#### Pedidos aguardando")
        atualizar = topo.button("Atualizar", icon=":material/refresh:", key="inat_atualizar",
                                disabled=not cfg["api_ok"])
        if cfg["api_ok"] and (sit is None or atualizar):
            with st.spinner("Consultando a SULTS…"):
                sit = robo.situacao_sults(aguardando_solicitante=aguardando_solicitante)
            sit["_aguardando_solicitante"] = aguardando_solicitante
            st.session_state.inat_sit = sit

        pedidos = pd.DataFrame()
        if not cfg["api_ok"]:
            st.info("Com a API desligada não dá para ver os pedidos antes de rodar. O robô vai ler a lista "
                    "**Recebido** na tela e atender o que encontrar.", icon=":material/visibility_off:")
        elif not sit.get("ok"):
            st.error(f"Não consegui consultar a SULTS: {sit.get('motivo', '')}", icon=":material/cloud_off:")
        else:
            pedidos = pd.DataFrame(sit.get("chamados") or [])
            st.caption(f"Consultado às {sit.get('consultado_em', '')} pela API (nada foi alterado).")

        if cfg["api_ok"] and sit and sit.get("ok") and pedidos.empty:
            st.success("Nenhum pedido de inativação aguardando. Tudo em dia!", icon=":material/celebration:")

        if not pedidos.empty:
            b_idx = base[base["cpf"] != ""].drop_duplicates("cpf").set_index("cpf")

            def pre_checagem(p):
                if p.get("situacao") == "AWAITING_REQUESTER" and not p.get("cpf_da_resposta"):
                    return "⏳ Aguardando solicitante: ainda sem CPF na resposta (robô usa o CPF do formulário)"
                if p["leitura"] == "cpf_invalido":
                    return "✏️ CPF inválido: pedir correção"
                if p["leitura"] == "sem_cpf":
                    return "✏️ Sem CPF no chamado"
                if p["leitura"] == "varios_cpfs":
                    return "✏️ Mais de um CPF"
                if p["leitura"] == "api_falhou":
                    return "🔎 Robô lê o CPF na tela"
                cpf = v.normalizar_cpf(p["cpf"])
                if not b_idx.empty and cpf not in b_idx.index:
                    return "⚠️ CPF fora da base local (robô confere)"
                if conferir_nome and not b_idx.empty and _nome_chave(b_idx.loc[cpf, "nome"]) != _nome_chave(p["nome"]):
                    return "⚠️ Nome diferente do cadastro"
                if p["ultimo_resultado"] in ("parada", "erro", "nao_confirmado"):
                    return "🔁 Parou antes: tentar de novo"
                return "✅ Pronto (CPF da resposta do solicitante)" if p.get("cpf_da_resposta") else "✅ Pronto"

            pedidos["checagem"] = pedidos.apply(pre_checagem, axis=1)
            n_fila = int((pedidos["onde"] == "fila").sum())
            n_corrigir = int(pedidos["checagem"].str.startswith("✏️").sum())
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Aguardando", len(pedidos), border=True)
            m2.metric("Já com você (Recebido)", int((pedidos["onde"] == "robo").sum()), border=True)
            m3.metric("Na Fila", n_fila, border=True, help="Ainda sem responsável: o robô assume ao atender.")
            m4.metric("Precisam de correção", n_corrigir, border=True,
                      help="Dados errados no chamado: devolva ao solicitante (abaixo).")
            st.dataframe(
                pd.DataFrame({
                    "Chamado": "#" + pedidos["chamado"],
                    "Aberto em": pedidos["aberto_em"].map(_hora_local),
                    "Colaborador": pedidos["nome"],
                    "CPF": pedidos["cpf"].map(v.mascarar_cpf),
                    "Loja": pedidos["unidade"].where(pedidos["unidade"] != "", pedidos["cnpj"].map(v.formatar_cnpj)),
                    "Solicitante": pedidos["solicitante"],
                    "Onde está": pedidos["onde"].map({"robo": "Com você", "fila": "Na Fila"}),
                    "Status": pedidos["situacao"].map(STATUS_SULTS).fillna(pedidos["situacao"]),
                    "Pré-checagem": pedidos["checagem"],
                }),
                hide_index=True,
            )

        # ---------------- 2. atender
        with st.container(border=True):
            st.markdown("#### :material/play_circle: Atender")
            n_recebido = int((pedidos["onde"] == "robo").sum()) if not pedidos.empty else 0
            n_na_fila = int((pedidos["onde"] == "fila").sum()) if not pedidos.empty else 0
            contar = cfg["api_ok"] and not pedidos.empty   # só mostra números quando a API trouxe a lista

            o1, o2, o3 = st.columns(3, gap="medium")

            # 1) De onde: Recebido x Recebido + Fila
            with o1.container(border=True):
                st.markdown("**1 · De onde**")
                origens = {"recebido": "Só Recebido", "fila": "Recebido + Fila"}
                if contar:
                    origens = {"recebido": f"Só Recebido · {n_recebido}",
                               "fila": f"Recebido + Fila · {n_recebido + n_na_fila}"}
                origem = st.segmented_control(
                    "De onde", list(origens), format_func=origens.get, key="inat_origem",
                    default="fila" if cfg["api_ok"] else "recebido", disabled=not cfg["api_ok"],
                    label_visibility="collapsed") or ("fila" if cfg["api_ok"] else "recebido")
                if not cfg["api_ok"]:
                    origem = "recebido"
                    st.caption(":material/link_off: Sem a API, só os chamados já assumidos (Recebido).")
                elif origem == "fila":
                    st.caption(":material/front_hand: Os pedidos da Fila são **assumidos** pelo robô"
                               + (", inclusive no Teste." if modo_teste else "."))
                else:
                    st.caption(":material/inbox: Só os chamados que já estão com você.")
            incluir_fila = origem == "fila"

            # 2) Quantos: só o próximo x todos
            with o2.container(border=True):
                st.markdown("**2 · Quantos**")
                total = (n_recebido + n_na_fila if incluir_fila else n_recebido) if contar else 0
                qtds = {"proximo": "Só o próximo", "todos": f"Todos · {total}" if contar else "Todos"}
                quantidade = st.segmented_control(
                    "Quantos", list(qtds), format_func=qtds.get, key="inat_qtd", default="todos",
                    label_visibility="collapsed") or "todos"
                st.caption(":material/looks_one: Bom para conferir um caso antes de rodar o resto."
                           if quantidade == "proximo" else ":material/format_list_numbered: Um atrás do outro, "
                           "na ordem da lista. Os que pararam antes ficam por último.")

            # 3) Depois de inativar: deixar aberto x resolver x resolver e concluir
            with o3.container(border=True):
                st.markdown("**3 · Depois de inativar**")
                fechamentos = {"nao": "Deixar aberto", "resolver": "Resolver", "concluir": "Resolver e concluir"}
                fechar = st.segmented_control(
                    "Depois de inativar", list(fechamentos), format_func=fechamentos.get, key="inat_fechar",
                    default=cfg["fechar"] if cfg["api_ok"] and cfg["fechar"] in fechamentos else "nao",
                    disabled=not cfg["api_ok"], label_visibility="collapsed") or "nao"
                if not cfg["api_ok"]:
                    fechar = "nao"
                    st.caption(f":material/link_off: Encerramento automático indisponível: {cfg['motivo']}.")
                elif modo_teste:
                    st.caption(":material/science: No Teste o chamado nunca é encerrado (ninguém foi inativado).")
                elif fechar == "nao":
                    st.caption(":material/pending: O chamado continua aberto; encerre na SULTS.")
                else:
                    st.caption(f":material/verified: Só com a garantia do botão verde \"Ativar Pessoa\". "
                               f"Mensagem ({'interna' if cfg['privado'] else 'o solicitante vê'}): "
                               f"*{cfg['mensagem']}*")

            # resumo do que vai acontecer, em uma linha
            alvo_txt = "o próximo pedido" if quantidade == "proximo" else (f"{total} pedido(s)" if total else "os pedidos")
            partes = [f"**{MODOS[modo]}**", alvo_txt,
                      "Recebido + Fila" if incluir_fila else "só Recebido"]
            if not modo_teste:
                partes.append({"nao": "chamado fica aberto", "resolver": "chamado resolvido",
                               "concluir": "chamado resolvido e concluído"}[fechar])
            st.markdown(":material/summarize: " + " · ".join(partes))

            confirma = True
            if modo == "real":
                confirma = st.checkbox("Confirmo: o robô vai **inativar de verdade** os colaboradores dos pedidos",
                                       key="inat_conf_real")
            rotulo = ("Testar " if modo_teste else "Atender ") + alvo_txt
            bloqueado = bool(ocupado) or not tem_operador or not confirma or not cfg["login_ok"] or \
                (cfg["api_ok"] and sit is not None and sit.get("ok") and pedidos.empty)
            if st.button(rotulo, type="primary", icon=":material/play_arrow:", key="inat_atender",
                         disabled=bloqueado, width="stretch"):
                inicio_exec = datetime.now()
                saida = executar_com_andamento(
                    lambda: robo.processar_assumidos(modo_teste=modo_teste, limite=1 if quantidade == "proximo" else 0,
                                                     fechar=fechar, incluir_fila=incluir_fila, operador=ui.operador(),
                                                     conferir_nome=conferir_nome,
                                                     aguardando_solicitante=aguardando_solicitante,
                                                     email_inativacao=email_inativacao),
                    "Robô atendendo os pedidos" if not modo_teste else "Robô em teste")
                if saida is not None:
                    log, res_proc, fim = saida
                    tratados = [r for r in res_proc if r.get("chamado")]
                    for r in tratados:
                        c = robo.classificar(r)
                        arm.registrar("Inativação de usuário", "Atender chamado" + (" (teste)" if modo_teste else ""),
                                      "Sucesso" if c["tipo"] in ("ok", "info") else "Falha", ui.operador(),
                                      referencia=f"Chamado {r['chamado']}", cpf=v.mascarar_cpf(r.get("cpf", "")),
                                      nome=r.get("nome", ""), cnpj=r.get("cnpj", ""),
                                      detalhe=(f"{c['titulo']} · {r.get('detalhe', '')}"
                                               + ("" if conferir_nome else " · só pelo CPF (nome não conferido)"))[:300])
                    st.session_state.inat_resultado = {
                        "quando": inicio_exec.strftime("%d/%m %H:%M"), "modo": modo, "resultados": tratados,
                        "fim": fim, "log": log,
                    }
                    st.session_state.pop("inat_sit", None)
                    st.rerun()
            if ocupado:
                st.caption(":material/hourglass_top: O robô já está trabalhando. Clique em **Atualizar** em instantes.")
            elif not tem_operador:
                st.caption(":material/badge: Informe seu nome em **Operador** na barra lateral para liberar o botão.")
            elif not cfg["login_ok"]:
                st.caption(":material/key: Preencha SULTS_USUARIO e SULTS_SENHA no .env do robô.")
            elif modo == "real" and not confirma:
                st.caption(":material/check_box: Marque a confirmação acima para liberar o botão.")
            st.caption("Durante a execução o Edge abre sozinho: não use o mouse nele. As travas do robô continuam "
                       "valendo: nome divergente, CPF não cadastrado e confirmação pelo botão verde.")

        # ---------------- 3. resultado da última execução
        ultimo = st.session_state.get("inat_resultado")
        if ultimo:
            st.markdown(f"#### Resultado de {ultimo['quando']} · {MODOS[ultimo['modo']]}")
            res = ultimo["resultados"]
            fim = ultimo["fim"]
            if fim.get("codigo", 1) not in (0, None) and not res:
                st.error(f"A execução não terminou: {fim.get('mensagem', '')}", icon=":material/error:")
            elif not res:
                st.success("Nenhum pedido de inativação pendente: todos já foram atendidos.",
                           icon=":material/celebration:")
            else:
                (st.success if all(robo.classificar(r)["tipo"] in ("ok", "info") for r in res) else st.warning)(
                    f"{len(res)} pedido(s): {resumo(res)}.")
                st.dataframe(pd.DataFrame([{
                    "": robo.classificar(r)["icone"],
                    "Chamado": f"#{r['chamado']}",
                    "Colaborador": r.get("nome", ""),
                    "CPF": v.mascarar_cpf(r.get("cpf", "")),
                    "Resultado": robo.classificar(r)["titulo"],
                    "Próximo passo": robo.classificar(r)["proximo"],
                    "Detalhe técnico": r.get("detalhe", ""),
                } for r in res]), hide_index=True,
                    column_config={"": st.column_config.TextColumn(width="small"),
                                   "Detalhe técnico": st.column_config.TextColumn(width="medium")})
                if fim.get("codigo", 0) != 0:
                    st.warning(f"A execução terminou com aviso: {fim.get('mensagem', '')}", icon=":material/warning:")
            with st.expander("Registro técnico da execução", icon=":material/terminal:"):
                st.code("\n".join(ultimo["log"][-300:]) or "(vazio)", language=None)

        # ---------------- 4. correções (pedidos com dados errados)
        corrigir = []
        if not pedidos.empty:
            for _, p in pedidos[pedidos["checagem"].str.startswith("✏️")].iterrows():
                detalhe = {"cpf_invalido": "CPF inválido no chamado", "sem_cpf": "CPF do colaborador não encontrado no chamado",
                           "varios_cpfs": "O chamado tem mais de um CPF"}.get(p["leitura"], "")
                corrigir.append({"chamado": p["chamado"], "nome": p["nome"], "cpf": p["cpf"], "estado": "parada",
                                 "detalhe": detalhe})
        vistos = {c["chamado"] for c in corrigir}
        for r in (ultimo or {}).get("resultados", []):
            if robo.classificar(r)["tipo"] == "corrigir" and r["chamado"] not in vistos:
                corrigir.append(r)
        caixa_correcao(corrigir, "corr")

# ================================================================== aba 2: conferência manual
with aba_fila:
    st.caption("Para pedidos que não vieram pelo assunto padrão (ou vários CPFs num chamado). Cada pedido é cruzado "
               "com a base SULTS pelo CPF, conferindo a loja do solicitante, antes de ir ao robô.")
    demonstracao = st.toggle("Demonstração (sem robô: nada vai à SULTS)", key="inat_demo", value=not robo_ok,
                             disabled=not robo_ok)
    executor = "simulacao" if demonstracao or not robo_ok else modo
    rotulos_exec = {"simulacao": "Demonstração", "teste": "Teste", "real": "Produção"}

    with st.expander("Registrar pedido de inativação", icon=":material/add_circle:",
                     expanded=arm.ler_inativacao().empty):
        st.caption("Um CPF por linha; opcionalmente `CPF;Nome como está no chamado`. "
                   "O nome é conferido pelo robô com o cadastro da SULTS.")
        with st.form("form_inativacao", clear_on_submit=True):
            a, b, c = st.columns(3)
            chamado = a.text_input("Nº do chamado SULTS")
            cnpj_sol = b.text_input("CNPJ da loja solicitante")
            solicitante = c.text_input("Solicitante")
            cpfs = st.text_area("CPFs dos colaboradores", placeholder="123.456.789-09;Nome do colaborador\n98765432100")
            if st.form_submit_button("Adicionar à fila", icon=":material/playlist_add:"):
                linhas = [l.strip() for l in cpfs.splitlines() if l.strip()]
                if not chamado or not linhas:
                    st.error("Informe o nº do chamado e ao menos um CPF.")
                else:
                    for l in linhas:
                        cpf, _, nome = l.partition(";")
                        arm.adicionar_inativacao(chamado.strip().lstrip("#"), v.normalizar_cpf(cpf), nome.strip(),
                                                 v.normalizar_cnpj(cnpj_sol), solicitante.strip())
                    st.session_state.inat_msg = ("ok", f"{len(linhas)} pedido(s) adicionados ao chamado {chamado}.", [], "")
                    st.rerun()

        if executor == "simulacao" and not base.empty:
            if st.button("Carregar pedidos de exemplo", icon=":material/science:",
                         help="Cria 4 pedidos de teste a partir da base. Só disponível em Demonstração."):
                amostra = base[base["cpf"].map(v.cpf_valido)].sample(min(3, len(base)), random_state=7)
                outra_loja = unid["cnpj"].iloc[0] if not unid.empty else ""
                for i, (_, p) in enumerate(amostra.iterrows()):
                    arm.adicionar_inativacao("EXEMPLO-1", p["cpf"], p["nome"], p["cnpj"] if i < 2 else outra_loja,
                                             "Exemplo (simulação)")
                arm.adicionar_inativacao("EXEMPLO-1", "52998224725", "CPF não cadastrado", outra_loja, "Exemplo (simulação)")
                st.rerun()

    fila = regras.enriquecer_inativacao(arm.ler_inativacao(), base, unid)
    if fila.empty:
        st.caption("Fila vazia. Registre um pedido acima.")
    else:
        ver_finalizados = st.toggle("Mostrar finalizados", key="inat_finalizados")
        if not ver_finalizados:
            fila = fila[~fila["situacao"].isin(["Inativado", "Devolvido ao solicitante"])]

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Na fila", len(fila), border=True)
        m2.metric("Podem ser inativados", int((fila["situacao"] == "Pode inativar").sum()), border=True)
        m3.metric("Confirmar loja", int((fila["situacao"] == "Confirmar loja").sum()), border=True)
        m4.metric("Não localizados / CPF inválido", int(fila["situacao"].isin(["Não localizado", "CPF inválido"]).sum()),
                  border=True)

        fila = fila.reset_index(drop=True)
        vista = pd.DataFrame({
            "Chamado": fila["chamado"],
            "Nome informado": fila["nome_informado"],
            "CPF": fila["cpf"].map(v.mascarar_cpf),
            "Login no SULTS": fila["login"],
            "Nome no SULTS": fila["nome_sults"],
            "Unidade no SULTS": fila["unidade_sults"],
            "Loja confere": fila["mesma_loja"],
            "Situação": fila["situacao"],
            "Observação": fila["observacoes"],
        })
        st.caption("Marque os pedidos conferidos. Só \"Pode inativar\" e \"Confirmar loja\" podem ser executados.")
        evento = st.dataframe(
            vista, hide_index=True, on_select="rerun", selection_mode="multi-row",
            key=f"inat_tab_{st.session_state.inat_ver}",
            column_config={"Loja confere": st.column_config.CheckboxColumn(width="small"),
                           "Observação": st.column_config.TextColumn(width="large")},
        )
        sel = fila.iloc[evento.selection.rows] if evento.selection.rows else fila.iloc[0:0]
        executaveis = sel[sel["situacao"].isin(["Pode inativar", "Confirmar loja"])]
        if executor != "simulacao":
            # pedidos de exemplo usam pessoas reais da base: nunca vão para o robô
            exemplos = executaveis["chamado"].str.upper().str.startswith("EXEMPLO")
            if exemplos.any():
                st.warning(f"{int(exemplos.sum())} pedido(s) de exemplo selecionados foram ignorados: exemplos só "
                           "rodam em Demonstração.", icon=":material/block:")
            executaveis = executaveis[~exemplos]

        def _registrar(r, resultado_ok: bool, acao: str, detalhe: str):
            arm.registrar("Inativação de usuário", acao, "Sucesso" if resultado_ok else "Falha", ui.operador(),
                          referencia=f"Chamado {r['chamado']}", cpf=v.mascarar_cpf(r["cpf"]), nome=r["nome_sults"],
                          login=r["login"], cnpj=r["cnpj_sults"], detalhe=f"[{rotulos_exec[executor]}] {detalhe}"
                                 + ("" if conferir_nome else " · só pelo CPF (nome não conferido)"))

        def _executar_simulacao(lote: pd.DataFrame, barra) -> tuple[list[str], int, int]:
            cli = sults.ClienteSimulado()
            log, ok = [f"{arm.agora()}  lote iniciado · {len(lote)} usuário(s) · Demonstração"], 0
            for i, (_, r) in enumerate(lote.iterrows(), start=1):
                res = sults.executar(cli.inativar_usuario, r["login"])
                log.append(f"{arm.agora()}  {r['login']:<28} {'OK ' if res.ok else 'ERRO'}  {res.mensagem}")
                if res.ok:
                    ok += 1
                    arm.atualizar_inativacao(r["item"], status="Inativado", executado_em=arm.agora(),
                                             observacoes="Demonstração")
                _registrar(r, res.ok, "Inativar usuário", res.mensagem)
                barra.progress(i / len(lote), text=f"{i} de {len(lote)}")
            return log, ok, len(lote) - ok

        def _executar_robo(lote: pd.DataFrame, fechar_manual: str):
            itens = [{"item": r["item"], "chamado": r["chamado"], "cpf": r["cpf"],
                      "nome": r["nome_informado"] or r["nome_sults"], "cnpj": r["cnpj_solicitante"] or r["cnpj_sults"]}
                     for _, r in lote.iterrows()]
            por_item = {r["item"]: r for _, r in lote.iterrows()}
            feitos = {"ok": 0}

            def ao_resultado(d):
                r = por_item.get(d.get("item"))
                if r is None:
                    return
                estado, mensagem = d.get("estado"), d.get("mensagem", "")
                if estado == "ok":
                    feitos["ok"] += 1
                    arm.atualizar_inativacao(r["item"], status="Inativado", executado_em=arm.agora(),
                                             observacoes=f"Robô · {d.get('id_tratamento', '')}")
                elif estado == "teste":
                    feitos["ok"] += 1
                    arm.atualizar_inativacao(r["item"], observacoes=f"Teste OK em {arm.agora()}")
                else:
                    arm.atualizar_inativacao(r["item"], observacoes=f"Robô: {mensagem}")
                _registrar(r, estado in ("ok", "teste"), "Inativar usuário (teste)" if executor == "teste"
                           else "Inativar usuário", mensagem)

            saida = executar_com_andamento(
                lambda: robo.inativar_cpfs(itens, executor == "teste", fechar_manual, operador=ui.operador(),
                                           conferir_nome=conferir_nome, email_inativacao=email_inativacao),
                "Robô inativando os CPFs conferidos", ao_resultado)
            if saida is None:
                return None
            log, _res, fim = saida
            if fim:
                log.append(f"--- {fim['mensagem']}")
            return log, feitos["ok"], len(itens) - feitos["ok"]

        @st.dialog("Confirmar inativação", width="large")
        def confirmar(lote: pd.DataFrame):
            if executor == "real":
                st.markdown(f"O robô vai **inativar {len(lote)} pessoa(s) na SULTS**. O acesso é bloqueado na hora.")
            elif executor == "teste":
                st.markdown(f"Teste: o robô percorre a SULTS para **{len(lote)} CPF(s)** e clica em **Não** na "
                            "confirmação. Ninguém é inativado.")
            else:
                st.markdown(f"Demonstração com **{len(lote)}** usuário(s). Nada é enviado à SULTS.")
            st.dataframe(lote[["chamado", "login", "nome_informado", "nome_sults", "unidade_sults", "situacao"]].rename(
                columns={"chamado": "Chamado", "login": "Login", "nome_informado": "Nome no pedido",
                         "nome_sults": "Nome na SULTS", "unidade_sults": "Unidade", "situacao": "Situação"}),
                hide_index=True)
            if (lote["situacao"] == "Confirmar loja").any():
                st.warning("Há colaboradores vinculados a outra loja que não a do solicitante.", icon=":material/warning:")
            fechar_manual = "nao"
            if executor == "real" and cfg["api_ok"]:
                if st.toggle("Encerrar o chamado depois de confirmar a inativação", value=True, key="dlg_encerrar"):
                    fechar_manual = "resolver"
            ok = st.checkbox("Conferi nomes, logins e lojas")
            if executor == "real":
                ok = ok and st.checkbox("Entendo que a inativação é real")
            rotulo_btn = {"simulacao": "Demonstrar", "teste": "Testar no robô", "real": "Inativar agora"}[executor]
            if st.button(rotulo_btn, type="primary", disabled=not ok or bool(ocupado), icon=":material/person_off:"):
                if executor == "simulacao":
                    barra = st.progress(0.0, text="Iniciando…")
                    log, n_ok, n_falha = _executar_simulacao(lote, barra)
                else:
                    saida = _executar_robo(lote, fechar_manual)
                    if saida is None:
                        st.stop()
                    log, n_ok, n_falha = saida
                chamados = ", ".join(sorted(lote["chamado"].unique()))
                if executor == "teste":
                    texto = f"Teste concluído: {n_ok} fluxo(s) validados, {n_falha} com parada ou erro."
                    resposta = ""
                else:
                    texto = f"Inativação concluída: {n_ok} ok, {n_falha} com parada ou falha."
                    resposta = (f"Olá! Os acessos de {n_ok} colaborador(es) foram inativados no SULTS em "
                                f"{pd.Timestamp.now():%d/%m/%Y às %H:%M} (chamado {chamados}).") if n_ok else ""
                    if n_falha:
                        resposta += f"\n{n_falha} pedido(s) não puderam ser concluídos e serão verificados pela TI."
                st.session_state.inat_msg = ("ok" if not n_falha else "erro", texto, log, resposta)
                st.session_state.inat_ver += 1
                st.rerun()

        acoes = st.container(horizontal=True)
        rotulo_sel = {"simulacao": "Demonstrar selecionados", "teste": "Testar selecionados",
                      "real": "Inativar selecionados"}[executor]
        if acoes.button(f"{rotulo_sel} ({len(executaveis)})", type="primary", icon=":material/person_off:",
                        disabled=executaveis.empty or not tem_operador):
            confirmar(executaveis)
        if acoes.button("Devolver ao solicitante", icon=":material/reply:", disabled=sel.empty or not tem_operador):
            for _, r in sel.iterrows():
                arm.atualizar_inativacao(r["item"], status="Devolvido ao solicitante", executado_em=arm.agora(),
                                         observacoes=r["situacao"])
                arm.registrar("Inativação de usuário", "Devolver pedido", "Sucesso", ui.operador(),
                              referencia=f"Chamado {r['chamado']}", cpf=v.mascarar_cpf(r["cpf"]),
                              nome=r["nome_informado"], detalhe=r["situacao"])
            motivos = "; ".join(f"{v.mascarar_cpf(r['cpf'])}: {r['situacao'].lower()}" for _, r in sel.iterrows())
            st.session_state.inat_msg = ("ok", f"{len(sel)} pedido(s) devolvidos.", [],
                                         f"Olá! Não foi possível concluir parte da solicitação ({motivos}). "
                                         "Confira o CPF e a loja do colaborador e abra o chamado novamente.")
            st.session_state.inat_ver += 1
            st.rerun()
        if acoes.button("Remover da fila", icon=":material/delete:", disabled=sel.empty):
            arm.remover_inativacao(sel["item"].tolist())
            st.session_state.inat_ver += 1
            st.rerun()

# ================================================================== aba 3: histórico e pendências
RESULTADOS = {
    "inativado": "✅ Inativado", "modo_teste": "🧪 Teste OK", "em_andamento": "⏳ Em andamento",
    "parada": "⛔ Parada de segurança", "erro": "❌ Erro", "nao_confirmado": "🔁 Não confirmado",
    "inativado_sem_fechar_chamado": "⚠️ Inativado, chamado não encerrado",
    "devolvido_ao_solicitante": "↩️ Devolvido ao solicitante",
}


def proximo_passo(resultado: str, detalhe: str) -> str:
    if resultado == "em_andamento":
        return "Execução interrompida no meio: rode o atendimento de novo (o robô reconfere antes de mexer)."
    estado = {"nao_confirmado": "repetir", "inativado_sem_fechar_chamado": "ok"}.get(resultado, "parada")
    return robo.classificar({"estado": estado, "detalhe": detalhe, "erro_encerramento": detalhe
                             if resultado == "inativado_sem_fechar_chamado" else ""})["proximo"]


with aba_hist:
    # ---------------- planilha definitiva de inativações (gravada pelo robô a cada pessoa inativada em Produção)
    arq_inat = robo.planilha_inativacoes() if robo_ok else None
    with st.container(border=True):
        st.markdown("#### :material/table_view: Planilha de inativações")
        if arq_inat is None or not arq_inat.exists():
            st.caption("Ainda sem registros. A planilha é criada na primeira inativação em Produção, com o chamado, a "
                       "data da inativação e da ação no e-mail, os dados do colaborador e do solicitante.")
        else:
            try:
                planilha_inat = pd.read_excel(arq_inat, dtype=str).fillna("")
            except Exception as erro:  # noqa: BLE001  (ex.: aberta no Excel)
                planilha_inat = None
                st.warning(f"Não consegui ler a planilha ({type(erro).__name__}). Feche-a no Excel e atualize.")
            if planilha_inat is not None:
                situacao_email = planilha_inat.get("Situação do e-mail", pd.Series(dtype=str))
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Inativações registradas", len(planilha_inat), border=True)
                c2.metric("E-mails inativados", int((situacao_email == "Inativado (suspenso)").sum()), border=True)
                c3.metric("E-mails excluídos", int((situacao_email == "Excluído").sum()), border=True)
                c4.metric("Última", (planilha_inat["Registrado em"].iloc[-1] if len(planilha_inat) else "-"),
                          border=True)
                ver = planilha_inat.tail(20).iloc[::-1].copy()
                if "CPF" in ver:
                    ver["CPF"] = ver["CPF"].map(v.mascarar_cpf)
                st.dataframe(ver[[c for c in ["Registrado em", "Chamado", "Colaborador", "CPF", "Situação do e-mail",
                                              "E-mail tratado", "E-mail excluído", "Solicitante", "Unidade do solicitante"]
                                  if c in ver]], hide_index=True)
                st.download_button("Baixar a planilha completa", arq_inat.read_bytes(), file_name=arq_inat.name,
                                   icon=":material/download:",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if arq_inat is not None and arq_inat.with_suffix(".pendentes.csv").exists():
            st.caption(":orange[:material/pending: Há linhas aguardando gravação (a planilha estava aberta no "
                       "Excel). Elas entram na próxima inativação.]")

    rastreio = robo.ler_rastreio()
    if rastreio.empty:
        st.caption(f"Nenhum atendimento registrado ainda em `{robo.ARQ_RASTREIO}`.")
    else:
        # pendências: chamados cujo ÚLTIMO registro não terminou bem
        ultimos = rastreio.drop_duplicates("chamado")  # já ordenado do mais recente
        pend = ultimos[ultimos["resultado"].isin(["parada", "erro", "nao_confirmado", "inativado_sem_fechar_chamado",
                                                  "em_andamento"])]
        sit_h = st.session_state.get("inat_sit") or {}
        if sit_h.get("ok") and not pend.empty:
            # com a API: só interessa o que ainda está aberto na SULTS (o resto foi resolvido fora do robô)
            abertos = {c["chamado"] for c in sit_h.get("chamados", [])}
            fechados_fora = pend[~pend["chamado"].isin(abertos)]
            pend = pend[pend["chamado"].isin(abertos)]
            if not fechados_fora.empty:
                st.caption(f":material/visibility_off: {len(fechados_fora)} pendência(s) antiga(s) ocultada(s): os "
                           f"chamados ({', '.join('#' + c for c in fechados_fora['chamado'])}) já não estão abertos "
                           "na SULTS.")
        if pend.empty:
            st.success("Sem pendências: o último atendimento de cada chamado terminou bem.", icon=":material/task_alt:")
        else:
            st.markdown(f"#### :material/pending_actions: Pendências ({len(pend)})")
            st.caption("Chamados cujo último atendimento não terminou bem. Depois de resolver, rode o atendimento "
                       "de novo ou devolva ao solicitante na aba **Atender chamados**.")
            st.dataframe(pd.DataFrame({
                "Quando": pend["_inicio"],
                "Chamado": "#" + pend["chamado"],
                "Colaborador": pend.get("colaborador", ""),
                "Situação": pend["resultado"].map(RESULTADOS).fillna(pend["resultado"]),
                "Próximo passo": [proximo_passo(r, d) for r, d in zip(pend["resultado"], pend["detalhe"])],
                "Detalhe": pend["detalhe"],
            }), hide_index=True,
                column_config={"Quando": st.column_config.DatetimeColumn(format="DD/MM HH:mm"),
                               "Detalhe": st.column_config.TextColumn(width="large")})

        st.markdown("#### Todos os atendimentos do robô")
        filtro = st.text_input("Buscar nº do chamado ou colaborador", key="hist_busca",
                               placeholder="ex.: 3037 ou Vanessa")
        vista_r = rastreio
        if filtro:
            alvo = filtro.lower().lstrip("#")
            vista_r = rastreio[rastreio["chamado"].str.contains(alvo, regex=False)
                               | rastreio.get("colaborador", pd.Series("", index=rastreio.index)).str.lower()
                               .str.contains(alvo, regex=False)]
        st.dataframe(
            pd.DataFrame({
                "Início": vista_r["_inicio"],
                "Chamado": "#" + vista_r.get("chamado", ""),
                "CPF": vista_r.get("cpf", "").map(v.mascarar_cpf),
                "Colaborador": vista_r.get("colaborador", ""),
                "Resultado": vista_r.get("resultado", "").map(RESULTADOS).fillna(vista_r.get("resultado", "")),
                "Chamado encerrado": vista_r.get("chamado_fechado", "").map(
                    {"resolvido": "Resolvido", "concluido": "Concluído", "nao": "Não"}).fillna(""),
                "Tentativas": vista_r.get("tentativas", ""),
                "Detalhe": vista_r.get("detalhe", ""),
            }).head(200),
            hide_index=True,
            column_config={"Início": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm:ss"),
                           "Detalhe": st.column_config.TextColumn(width="large")},
        )
        st.caption("Registro oficial do robô (CPF completo no arquivo, aqui mascarado). Chamados encerrados com "
                   "êxito também ficam na página **Chamados encerrados**.")

    if robo_ok:
        with st.expander("Ferramentas avançadas", icon=":material/build:"):
            st.markdown("**Robô original (um chamado por execução)**: procura em Fila/Recebido o próximo pedido, "
                        "assume, inativa e encerra. Chamados da Fila com outros assuntos podem ser assumidos pelo "
                        "robô no modo sem API (passo 11.2), inclusive no Teste.")
            conf_orig = st.checkbox("Entendo que a inativação é real", key="inat_conf_original") if modo == "real" else True
            if st.button("Rodar o robô original" + (" (teste)" if modo_teste else ""), icon=":material/smart_toy:",
                         disabled=not (tem_operador and conf_orig) or bool(ocupado)):
                inicio = datetime.now()
                saida = executar_com_andamento(
                    lambda: robo.processar_proximo_chamado(modo_teste, (cfg["fechar"] if cfg["fechar"] != "nao"
                                                                        else "resolver") if not modo_teste else "nao",
                                                           operador=ui.operador(), conferir_nome=conferir_nome,
                                                           aguardando_solicitante=aguardando_solicitante,
                                                           email_inativacao=email_inativacao),
                    "Robô original")
                if saida is not None:
                    log, _, fim = saida
                    for _, t in robo.rastreio_desde(inicio).iterrows():
                        arm.registrar("Inativação de usuário", "Robô original" + (" (teste)" if modo_teste else ""),
                                      "Sucesso" if t.get("resultado") in ("inativado", "modo_teste") else "Falha",
                                      ui.operador(), referencia=f"Chamado {t.get('chamado', '')}",
                                      cpf=v.mascarar_cpf(t.get("cpf", "")), nome=t.get("colaborador", ""),
                                      cnpj=t.get("cnpj_loja", ""),
                                      detalhe=f"{t.get('resultado', '')} {t.get('detalhe', '')}".strip())
                    st.session_state.inat_msg = ("ok" if fim.get("codigo", 1) == 0 else "erro",
                                                 f"Robô original: {fim.get('mensagem', '')}", log, "")
                    st.rerun()

            if not cfg["api_ok"]:
                st.divider()
                st.markdown("**Consultar pela tela (sem API)**: lê a lista *Recebido* e mostra os CPFs, sem alterar nada.")
                if st.button("Consultar chamados na tela da SULTS", icon=":material/travel_explore:",
                             disabled=not tem_operador or bool(ocupado)):
                    saida = executar_com_andamento(lambda: robo.varrer_assumidos(operador=ui.operador()),
                                                   "Consultando a lista Recebido")
                    if saida is not None:
                        log, lidos, fim = saida
                        lidos = [r for r in lidos if r.get("chamado")]
                        if fim.get("codigo", 1) == 0:
                            arm.gravar_assumidos(lidos)
                        st.session_state.inat_msg = (
                            "ok" if fim.get("codigo", 1) == 0 else "erro",
                            f"Consulta: {len(lidos)} pedido(s) de inativação em Recebido." if fim.get("codigo", 1) == 0
                            else f"Consulta não concluída: {fim.get('mensagem', '')}", log, "")
                        st.rerun()
                lidos_df = arm.ler_assumidos()
                if not lidos_df.empty:
                    st.caption(f"Última consulta: {lidos_df['lido_em'].iloc[0]}")
                    st.dataframe(pd.DataFrame({
                        "Chamado": "#" + lidos_df["chamado"], "Colaborador": lidos_df["nome"],
                        "CPF": lidos_df["cpf"].map(v.mascarar_cpf), "Leitura": lidos_df["estado"],
                        "Detalhe": lidos_df["detalhe"]}), hide_index=True)
