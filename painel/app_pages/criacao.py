from datetime import date

import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import abertura_chamados as abertura
from core import fontes, regras, robo_inativacao as robo, sults, ui
from core import validacao as v

resp, origem = fontes.respostas()
base, _ = fontes.base_sults()
unid = fontes.unidades()
regras_cargo = arm.ler_regras()
pedidos = regras.enriquecer_pedidos(resp, base, unid)
cli = sults.cliente()
chamados_abertos = abertura.chamado_por_pedido()  # {id do pedido: nº do chamado na SULTS}

st.session_state.setdefault("criacao_ver", 0)

st.caption(
    "Fonte: tabela **tblRespostas** do Controle_Acesso_SULTS.xlsx, alimentada pelo fluxo *Forms → Controle SULTS*."
    if origem == "planilha" else "Fonte: dados de exemplo (planilha não encontrada)."
)

# ------------------------------------------------------------------ retorno da última ação
if msg := st.session_state.pop("criacao_msg", None):
    tipo, texto, resposta = msg
    (st.success if tipo == "ok" else st.error)(texto)
    if resposta:
        ui.mensagem_chamado("Resposta sugerida para o colaborador", resposta)


# ------------------------------------------------------------------ ações
def _primeiro_nome(nome: str) -> str:
    return (v.normalizar_nome(nome).split(" ") or [""])[0]


def texto_criado(nome, login):
    return (f"Olá, {_primeiro_nome(nome)}! Seu acesso ao SULTS e à Universidade Diniz foi criado.\n"
            f"Usuário: {login}\nE-mail corporativo: {login}@{config.DOMINIO_EMAIL}\n"
            "A senha provisória será enviada separadamente e deve ser trocada no primeiro acesso.")


def texto_ja_tem(nome, login):
    return (f"Olá, {_primeiro_nome(nome)}! Você já possui usuário no SULTS: {login}.\n"
            "Use a opção \"Esqueci minha senha\" na tela de login. Se não conseguir, responda esta mensagem "
            "que redefinimos a senha para você.")


def texto_recusado(nome, motivo):
    return (f"Olá, {_primeiro_nome(nome)}! Não conseguimos concluir seu pedido de acesso ao SULTS: {motivo}.\n"
            "Por favor, envie o formulário novamente com os dados corretos.")


def concluir(r, status, acao, resultado: sults.Resultado, login="", obs="", resposta=""):
    if resultado.ok:
        arm.gravar_status(r["id"], status=status, login_criado=login or r["login_criado"],
                          data_liberacao=date.today().isoformat() if status in ("Cadastrado", "Liberado") else "",
                          responsavel=ui.operador(), observacoes=obs)
    arm.registrar("Criação de usuário", acao, "Sucesso" if resultado.ok else "Falha", ui.operador(),
                  referencia=f"Forms {r['id']}", cpf=v.mascarar_cpf(r["cpf_d"]), nome=r["nome"],
                  login=login or r["login_atual"], cnpj=r["cnpj_d"], detalhe=resultado.mensagem)
    st.session_state.criacao_msg = ("ok" if resultado.ok else "erro", resultado.mensagem, resposta if resultado.ok else "")
    st.session_state.criacao_ver += 1
    st.rerun()


@st.dialog("Criar usuários em lote", width="large")
def dialogo_lote(lote: pd.DataFrame):
    ocupados = regras.logins_ocupados(base)
    linhas = []
    for _, r in lote.iterrows():
        login, _ = v.sugerir_login(r["nome"], ocupados)
        ocupados.add(login)
        visao, qualif = regras.visao_do_cargo(r["cargo"], regras_cargo)
        linhas.append({"id": r["id"], "Nome": v.normalizar_nome(r["nome"]), "Login": login,
                       "Unidade": r["unidade"], "Cargo": r["cargo"], "Visão": visao, "_q": qualif})
    plano = pd.DataFrame(linhas)
    st.write(f"{len(plano)} pedidos de **primeiro acesso** sem pendências e sem usuário no SULTS.")
    st.dataframe(plano.drop(columns=["id", "_q"]), hide_index=True)
    ok = st.checkbox("Conferi nomes, logins e unidades")
    if st.button("Criar usuários", type="primary", disabled=not ok, icon=":material/group_add:"):
        barra = st.progress(0.0)
        falhas = 0
        for i, linha in enumerate(linhas, start=1):
            r = lote[lote["id"] == linha["id"]].iloc[0]
            dados = dict(nome=linha["Nome"], cpf=r["cpf_d"], telefone=v.so_digitos(r["telefone"]), cnpj=r["cnpj_d"],
                         cargo=r["cargo"], login=linha["Login"], email=f"{linha['Login']}@{config.DOMINIO_EMAIL}",
                         visao=linha["Visão"], qualificacao=linha["_q"])
            res = sults.executar(cli.criar_usuario, dados)
            falhas += 0 if res.ok else 1
            if res.ok:
                arm.gravar_status(r["id"], status="Cadastrado", login_criado=linha["Login"],
                                  data_liberacao=date.today().isoformat(), responsavel=ui.operador(), observacoes="Lote")
            arm.registrar("Criação de usuário", "Criar usuário (lote)", "Sucesso" if res.ok else "Falha", ui.operador(),
                          referencia=f"Forms {r['id']}", cpf=v.mascarar_cpf(r["cpf_d"]), nome=linha["Nome"],
                          login=linha["Login"], cnpj=r["cnpj_d"], detalhe=res.mensagem)
            barra.progress(i / len(linhas), text=f"{i} de {len(linhas)} · {linha['Login']}")
        st.session_state.criacao_msg = (
            "ok" if not falhas else "erro",
            f"Lote concluído: {len(linhas) - falhas} criados, {falhas} com falha.", "")
        st.session_state.criacao_ver += 1
        st.rerun()


# ------------------------------------------------------------------ abrir chamados na SULTS (API)
RESULT_ICONES = abertura.SITUACOES


def secao_abrir_chamados(pedidos_prontos: pd.DataFrame):
    """Um chamado 'Solicitação de Criação de Usuário' por pedido pronto, no formato do formulário das lojas."""
    ok_robo, info_robo = abertura.disponivel()
    cfg_api = robo.config_robo() if ok_robo else {"api_ok": False, "motivo": info_robo}
    cfg = abertura.configuracao() if ok_robo else {}
    with st.container(border=True):
        topo = st.container(horizontal=True, vertical_alignment="center")
        topo.markdown("#### :material/confirmation_number: Abrir chamados na SULTS")
        st.caption("Abre um chamado **Solicitação de Criação de Usuário** por pedido, no mesmo formato do formulário "
                   "das lojas. Pedidos que já têm chamado não são abertos de novo.")
        if not ok_robo or not cfg_api["api_ok"]:
            st.info(f"Indisponível: {info_robo if not ok_robo else cfg_api['motivo']}.", icon=":material/link_off:")
            return

        sem_chamado = pedidos_prontos[~pedidos_prontos["id"].isin(chamados_abertos)]
        resp_txt = f"usuário {cfg['responsavel']}" if cfg["responsavel"] else "Fila (sem responsável)"
        st.markdown(
            f":material/tune: Assunto **{cfg['assunto']}** · Departamento **{cfg['departamento']}** · "
            f"{abertura.DIRECOES.get(cfg['direcao'], cfg['direcao'])} · Vai para: **{resp_txt}**"
            + (f" · Prazo: **{cfg['prazo_horas']} h**" if cfg["prazo_horas"] else ""),
            help="Ajuste no .env do robô: CRIACAO_CATEGORIA_ID, CRIACAO_DEPARTAMENTO_ID, CRIACAO_DIRECAO, "
                 "CRIACAO_RESPONSAVEL_ID e CRIACAO_PRAZO_HORAS.")

        if sem_chamado.empty:
            st.success("Todos os pedidos prontos para criar já têm chamado na SULTS.", icon=":material/task_alt:")
        else:
            c1, c2 = st.columns([3, 2], gap="medium")
            with c1:
                todos = st.toggle(f"Todos os {len(sem_chamado)} pedidos prontos sem chamado", value=True,
                                  key="cri_ch_todos")
                tabela = pd.DataFrame({
                    "Pedido": sem_chamado["id"],
                    "Colaborador": sem_chamado["nome"].map(v.normalizar_nome),
                    "Unidade": sem_chamado["unidade"],
                    "Cargo": sem_chamado["cargo"],
                    "CPF": sem_chamado["cpf_d"].map(v.mascarar_cpf),
                }).reset_index(drop=True)
                if todos:
                    escolhidos = sem_chamado
                    st.dataframe(tabela, hide_index=True, height=min(38 + 35 * len(tabela), 260))
                else:
                    ev = st.dataframe(tabela, hide_index=True, on_select="rerun", selection_mode="multi-row",
                                      key=f"cri_ch_sel_{st.session_state.criacao_ver}",
                                      height=min(38 + 35 * len(tabela), 260))
                    escolhidos = sem_chamado.reset_index(drop=True).iloc[ev.selection.rows]
                    st.caption(f"{len(escolhidos)} selecionado(s). Clique nas linhas para escolher.")
            with c2:
                modo_ch = st.segmented_control("Modo", ["teste", "real"], default="teste", key="cri_ch_modo",
                                               format_func={"teste": "Teste", "real": "Produção"}.get,
                                               help="Teste: mostra o chamado que seria aberto, sem criar nada.") \
                    or "teste"
                if modo_ch == "real":
                    st.badge("Cria chamados de verdade", icon=":material/warning:", color="red")
                    confirma = st.checkbox("Confirmo a abertura dos chamados na SULTS", key="cri_ch_conf")
                else:
                    st.badge("Teste: nada é criado", icon=":material/science:", color="blue")
                    confirma = True
                n = len(escolhidos)
                rotulo = ("Testar " if modo_ch == "teste" else "Abrir ") + (f"{n} chamado(s)" if n else "chamados")
                tem_op = bool((st.session_state.get("operador") or "").strip())
                if st.button(rotulo, type="primary", icon=":material/add_task:", width="stretch",
                             disabled=not (n and confirma and tem_op), key="cri_ch_abrir"):
                    executar_abertura(escolhidos, modo_ch == "teste")
                if not tem_op:
                    st.caption(":material/badge: Informe seu nome em **Operador** para liberar.")

        if cfg["direcao"] == "COMPANY_TO_ADMIN":
            if st.button("Atualizar códigos das lojas na SULTS", icon=":material/sync:", key="cri_ch_unid",
                         help="Lê chamados antigos das lojas e anota o código de cada unidade (só leitura)."):
                with st.spinner("Lendo chamados das lojas…"):
                    r = abertura.aprender_unidades()
                (st.success if r.get("ok") else st.error)(
                    f"{r.get('conhecidas', 0)} lojas conhecidas ({r.get('novas', 0)} novas)." if r.get("ok")
                    else f"Não foi possível: {r.get('motivo', '')}")

        mostrar_resultado_abertura()


def executar_abertura(escolhidos: pd.DataFrame, modo_teste: bool):
    linhas = abertura.linhas_para_robo(escolhidos, regras_cargo)
    andamento = st.status(f"{'Testando' if modo_teste else 'Abrindo'} {len(linhas)} chamado(s)…", expanded=True)

    def ao_res(d):
        if d.get("id_pedido"):
            icone, titulo = RESULT_ICONES.get(d["situacao"], ("•", d["situacao"]))
            andamento.markdown(f"{icone} Pedido **{d['id_pedido']}** · {titulo}"
                               + (f" · chamado **#{d['chamado']}**" if d.get("chamado") else ""))

    _log, res, fim = abertura.abrir(linhas, modo_teste, ao_res)
    tratados = [r for r in res if r.get("id_pedido")]
    falha_geral = next((r for r in res if r.get("ok") is False and not r.get("fim")), None)
    andamento.update(label=falha_geral["motivo"] if falha_geral and not tratados
                     else f"Concluído: {len(tratados)} pedido(s)", state="error" if fim.get("codigo") else "complete",
                     expanded=False)
    for r in tratados:
        _, titulo = RESULT_ICONES.get(r["situacao"], ("", r["situacao"]))
        linha = escolhidos[escolhidos["id"] == r["id_pedido"]]
        arm.registrar("Criação de usuário", "Abrir chamado na SULTS" + (" (teste)" if modo_teste else ""),
                      "Sucesso" if r["situacao"] in ("aberto", "ja_aberto", "teste") else "Falha", ui.operador(),
                      referencia=f"Forms {r['id_pedido']}" + (f" · Chamado {r['chamado']}" if r.get("chamado") else ""),
                      cpf=v.mascarar_cpf(r.get("cpf", "")), nome=r.get("nome", ""),
                      cnpj=linha["cnpj_d"].iloc[0] if not linha.empty else "",
                      detalhe=f"{titulo} · {r.get('detalhe', '')}"[:300])
    st.session_state.cri_ch_resultado = {"teste": modo_teste, "resultados": tratados,
                                         "falha": (falha_geral or {}).get("motivo", "") if not tratados else "",
                                         "log": _log}
    st.session_state.criacao_ver += 1
    st.rerun()


def mostrar_resultado_abertura():
    ultimo = st.session_state.get("cri_ch_resultado")
    if not ultimo:
        return
    st.markdown(f"**Resultado {'do teste' if ultimo['teste'] else 'da abertura'}**")
    if ultimo["falha"]:
        st.error(f"Não foi possível abrir os chamados: {ultimo['falha']}", icon=":material/error:")
    res = ultimo["resultados"]
    if res:
        st.dataframe(pd.DataFrame([{
            "": RESULT_ICONES.get(r["situacao"], ("•", ""))[0],
            "Pedido": r["id_pedido"],
            "Colaborador": r.get("nome", ""),
            "Resultado": RESULT_ICONES.get(r["situacao"], ("", r["situacao"]))[1],
            "Chamado": f"#{r['chamado']}" if r.get("chamado") else "",
            "Detalhe": r.get("detalhe", ""),
        } for r in res]), hide_index=True, column_config={"": st.column_config.TextColumn(width="small")})
        previa = next((r for r in res if r.get("corpo")), None)
        if previa:
            with st.expander(f"Prévia do chamado · {previa['corpo']['subject']}", icon=":material/visibility:"):
                c = previa["corpo"]
                st.caption(f"Direção {c['direction']} · solicitante {c['requesterUserId']} · assunto "
                           f"{c.get('categoryId', '—')} · departamento {c.get('inboundDepartmentId', '—')} · "
                           f"responsável {c.get('assigneeUserId', 'Fila')}" + (f" · unidade {c['companyId']}"
                                                                                if c.get("companyId") else ""))
                st.html(c["messageHtml"])
    if ultimo.get("log"):
        with st.expander("Registro técnico", icon=":material/terminal:"):
            st.code("\n".join(ultimo["log"][-200:]), language=None)


# ------------------------------------------------------------------ fila
abertos = pedidos[~pedidos["situacao"].isin(["Concluído", "Recusado"])]
contagem = abertos.groupby("grupo").size()
grupo = st.segmented_control(
    "Fila por motivo do contato",
    list(config.MOTIVOS),
    format_func=lambda k: f"{config.MOTIVOS[k]} · {contagem.get(k, 0)}",
    default="primeiro",
    key="criacao_grupo",
) or "primeiro"

col_f1, col_f2 = st.columns([4, 1], vertical_alignment="bottom")
ver_concluidos = col_f2.toggle("Mostrar concluídos", key="criacao_concluidos")
fila = pedidos[pedidos["grupo"] == grupo]
if not ver_concluidos:
    fila = fila[~fila["situacao"].isin(["Concluído", "Recusado"])]
filtro = col_f1.pills("Situação", sorted(fila["situacao"].unique()), selection_mode="multi", key=f"criacao_sit_{grupo}")
if filtro:
    fila = fila[fila["situacao"].isin(filtro)]

prontos = fila[fila["situacao"] == "Pronto para criar"]
m1, m2, m3, m4 = st.columns(4)
m1.metric("Na fila", len(fila), border=True)
m2.metric("Prontos", int(fila["situacao"].isin(["Pronto para criar", "Pronto para atender"]).sum()), border=True)
m3.metric("Já têm usuário" if grupo == "primeiro" else "Não encontrados",
          int((fila["situacao"] == ("Já tem usuário" if grupo == "primeiro" else "Usuário não encontrado")).sum()),
          border=True)
m4.metric("Corrigir dados", int((fila["situacao"] == "Corrigir dados").sum()), border=True)

if grupo == "primeiro" and not prontos.empty:
    if st.button(f"Criar {len(prontos)} prontos em lote", type="primary", icon=":material/group_add:"):
        dialogo_lote(prontos)

if grupo == "primeiro":
    secao_abrir_chamados(pedidos[(pedidos["grupo"] == "primeiro") & (pedidos["situacao"] == "Pronto para criar")])

vista = pd.DataFrame({
    "ID": fila["id"],
    "Recebido": fila["concluido_em"],
    "Nome": fila["nome"].map(v.normalizar_nome),
    "Unidade": fila["unidade"].where(fila["unidade"] != "", fila["loja_informada"] + " (informada)"),
    "Cargo": fila["cargo"],
    "CPF": fila["cpf_d"].map(v.mascarar_cpf),
    "Situação": fila["situacao"],
    "Pendências": fila["pendencias"],
    "Login no SULTS": fila["login_atual"].where(fila["login_atual"] != "", fila["login_criado"]),
    "Chamado SULTS": fila["id"].map(lambda i: f"#{chamados_abertos[i]}" if i in chamados_abertos else ""),
}).reset_index(drop=True)

if vista.empty:
    st.caption("Nenhum pedido nesta fila.")
    st.stop()

st.caption("Selecione uma linha para conferir e atender o pedido.")
evento = st.dataframe(
    vista,
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    key=f"criacao_tab_{grupo}_{st.session_state.criacao_ver}",
    column_config={
        "Recebido": st.column_config.DatetimeColumn(format="DD/MM/YY HH:mm"),
        "ID": st.column_config.TextColumn(width="small"),
    },
)
selecao = evento.selection.rows
if not selecao:
    st.stop()

r = fila.reset_index(drop=True).iloc[selecao[0]]
rid = r["id"]

# ------------------------------------------------------------------ conferência do pedido
with st.container(border=True):
    st.subheader(f"{v.normalizar_nome(r['nome'])} · pedido {rid}")
    selos = [ui.badge(r["situacao"], regras.SITUACAO_COR),
             ":green-badge[CPF válido]" if r["cpf_ok"] else ":red-badge[CPF inválido]",
             ":green-badge[CNPJ em Unidades]" if r["unidade_ok"] else ":red-badge[CNPJ não encontrado]",
             f":orange-badge[Já existe no SULTS: {r['login_atual']}]" if r["existe_sults"] else ":blue-badge[Sem usuário no SULTS]",
             ":gray-badge[LGPD não gravada pelo fluxo]" if not r["lgpd"] else ":green-badge[LGPD autorizada]"]
    if r["repetido"]:
        selos.append(":orange-badge[Pedido repetido]")
    st.markdown(" ".join(selos))
    st.caption(f"Motivo: {r['motivo']} · Recebido em {r['concluido_em']:%d/%m/%Y %H:%M}" if pd.notna(r["concluido_em"])
               else f"Motivo: {r['motivo']}")

    dados_col, conf_col = st.columns([3, 2], gap="large")

    with dados_col:
        st.markdown("**Dados para o SULTS**")
        a, b = st.columns(2)
        nome = a.text_input("Nome completo", v.normalizar_nome(r["nome"]), key=f"c_nome_{rid}")
        cpf = b.text_input("CPF", v.formatar_cpf(r["cpf_d"]), key=f"c_cpf_{rid}")
        tel = a.text_input("Celular", v.formatar_telefone(r["telefone"]), key=f"c_tel_{rid}")
        cnpj = b.text_input("CNPJ da loja", v.formatar_cnpj(r["cnpj_d"]), key=f"c_cnpj_{rid}")
        cargos = list(dict.fromkeys([r["cargo"], *regras_cargo["cargo"].tolist()]))
        cargo = a.selectbox("Cargo", cargos, key=f"c_cargo_{rid}")
        visao, qualif = regras.visao_do_cargo(cargo, regras_cargo)
        b.text_input("Visão (perfil)", visao, disabled=True, key=f"c_visao_{rid}_{cargo}",
                     help="Definida pela regra cargo → visão em Fontes e regras.")

        if r["existe_sults"]:
            login = r["login_atual"]
            a.text_input("Login SULTS (atual)", login, disabled=True, key=f"c_login_atual_{rid}")
            b.text_input("E-mail corporativo", f"{login}@{config.DOMINIO_EMAIL}", disabled=True,
                         key=f"c_email_atual_{rid}")
        else:
            ocupados = regras.logins_ocupados(base)
            sugestao, tentados = v.sugerir_login(nome, ocupados)
            login = a.text_input("Login SULTS", r["login_criado"] or sugestao, key=f"c_login_{rid}").strip().lower()
            b.text_input("E-mail corporativo", f"{login}@{config.DOMINIO_EMAIL}" if login else "", disabled=True,
                         key=f"c_email_{rid}_{login}")
            if tentados:
                st.caption(f"Já ocupados no SULTS: {', '.join(tentados)}. Sugestão para o nome atual: **{sugestao}**")
            elif login != sugestao:
                st.caption(f"Sugestão para o nome atual: **{sugestao}**")

    with conf_col:
        st.markdown("**Conferência**")
        cnpj_d = v.normalizar_cnpj(cnpj)
        u = unid[unid["cnpj"] == cnpj_d]
        unidade_encontrada = not u.empty
        if not unidade_encontrada:
            st.markdown(f":red[CNPJ {v.formatar_cnpj(cnpj_d)} não está na aba Unidades.]  \nLoja informada: {r['loja_informada']}")
        else:
            u = u.iloc[0]
            st.markdown(f"**{u['unidade']}**  \n{u['razao_social']}  \n{u['municipio']}/{u['uf']} · Diretor: {u['diretor'] or '—'}")
        if r["existe_sults"]:
            st.markdown(f"Usuário atual no SULTS: `{r['login_atual']}`  \nUnidade no SULTS: {r['unidade_sults'] or '—'}")
        st.markdown(f"E-mail pessoal informado: {r['email'] or '—'}")
        if r["observacoes"]:
            st.caption(f"Observações: {r['observacoes']}")

    # validação com os valores editados
    problemas = []
    if not v.cpf_valido(cpf):
        problemas.append("CPF inválido")
    if not unidade_encontrada:
        problemas.append("CNPJ não encontrado em Unidades")
    if not v.telefone_valido(tel):
        problemas.append("celular incompleto")
    if grupo == "primeiro" and login in regras.logins_ocupados(base) and login != r["login_criado"]:
        problemas.append(f"login {login} já existe")
    cpf_d = v.normalizar_cpf(cpf)
    ja_existe = cpf_d in set(base["cpf"])

    st.markdown("**Ação**")
    acoes = st.container(horizontal=True)

    if r["situacao"] in ("Concluído", "Recusado"):
        st.caption(f"Pedido já finalizado como **{r['status']}** por {r['responsavel'] or '—'}.")
        if acoes.button("Reabrir pedido", icon=":material/undo:"):
            arm.gravar_status(rid, status="Em análise", responsavel=ui.operador(), observacoes="Reaberto")
            st.session_state.criacao_ver += 1
            st.rerun()
        st.stop()

    pode = ui.exigir_operador()

    if grupo == "primeiro" and not ja_existe:
        if problemas:
            st.caption(":red[Corrija antes de criar: " + "; ".join(problemas) + "]")
        if acoes.button("Criar usuário no SULTS", type="primary", icon=":material/person_add:",
                        disabled=bool(problemas) or not pode):
            dados = dict(nome=nome, cpf=cpf_d, telefone=v.so_digitos(tel), cnpj=cnpj_d, cargo=cargo, login=login,
                         email=f"{login}@{config.DOMINIO_EMAIL}", visao=visao, qualificacao=qualif)
            concluir(r, "Cadastrado", "Criar usuário", sults.executar(cli.criar_usuario, dados), login=login,
                     resposta=texto_criado(nome, login))
    elif grupo in ("primeiro", "senha") and ja_existe:
        login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
        if grupo == "primeiro" and acoes.button("Responder com o login atual", type="primary",
                                                 icon=":material/reply:", disabled=not pode):
            concluir(r, "Liberado", "Informar login existente", sults.Resultado(True, f"Login {login_atual} informado"),
                     login=login_atual, obs="Já possuía usuário", resposta=texto_ja_tem(nome, login_atual))
        if acoes.button("Redefinir senha", type="primary" if grupo == "senha" else "secondary",
                        icon=":material/lock_reset:", disabled=not pode):
            concluir(r, "Liberado", "Redefinir senha", sults.executar(cli.redefinir_senha, login_atual),
                     login=login_atual, resposta=texto_ja_tem(nome, login_atual))
    elif grupo == "bloqueado" and ja_existe:
        login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
        if acoes.button("Desbloquear usuário", type="primary", icon=":material/lock_open:", disabled=not pode):
            concluir(r, "Liberado", "Desbloquear", sults.executar(cli.desbloquear, login_atual), login=login_atual)
    elif grupo == "mudanca" and ja_existe:
        login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
        if acoes.button("Atualizar unidade e cargo", type="primary", icon=":material/swap_horiz:",
                        disabled=not pode or "CNPJ não encontrado em Unidades" in problemas):
            concluir(r, "Liberado", "Atualizar unidade/cargo",
                     sults.executar(cli.atualizar_vinculo, login_atual, cnpj_d, cargo), login=login_atual)
    elif grupo == "outros":
        st.caption("Pedidos com motivo livre: leia o texto do formulário e registre o atendimento.")
    else:
        st.caption(":red[CPF não encontrado na base SULTS. Confirme o CPF com a loja ou trate como primeiro acesso.]")

    obs = st.text_input("Observação (vai para o histórico e para a resposta de recusa)", key=f"c_obs_{rid}")
    if grupo == "outros" and acoes.button("Marcar como atendido", type="primary", icon=":material/task_alt:", disabled=not pode):
        concluir(r, "Liberado", "Atendimento manual", sults.Resultado(True, "Atendimento registrado"), obs=obs)
    if acoes.button("Em análise", icon=":material/hourglass_top:", disabled=not pode):
        arm.gravar_status(rid, status="Em análise", responsavel=ui.operador(), observacoes=obs)
        st.session_state.criacao_ver += 1
        st.rerun()
    if acoes.button("Recusar – dados incorretos", icon=":material/block:", disabled=not pode):
        motivo = obs or (r["pendencias"] or "dados incorretos").lower()
        concluir(r, "Recusado – dados incorretos", "Recusar pedido", sults.Resultado(True, "Pedido recusado"),
                 obs=motivo, resposta=texto_recusado(nome, motivo))
