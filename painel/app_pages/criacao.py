from datetime import date

import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import fontes, regras, sults, ui
from core import validacao as v

resp, origem = fontes.respostas()
base, _ = fontes.base_sults()
unid = fontes.unidades()
regras_cargo = arm.ler_regras()
pedidos = regras.enriquecer_pedidos(resp, base, unid)
cli = sults.cliente()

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
