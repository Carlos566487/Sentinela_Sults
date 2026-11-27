"""Visão dos chamados abertos na SULTS: não assumidos (Fila), Recebidos e com outro responsável, por assunto."""
import pandas as pd
import streamlit as st

from core import classificacao_chamados as cc
from core import robo_inativacao as robo

ok_robo, info_robo = robo.disponivel()
cfg = robo.config_robo() if ok_robo else {"api_ok": False, "motivo": info_robo}
if not cfg["api_ok"]:
    st.warning(f"A consulta usa a API do SULTS, que está indisponível: {cfg['motivo']}.", icon=":material/link_off:")
    st.stop()

topo = st.container(horizontal=True, vertical_alignment="bottom")
so_ti = topo.toggle("Só o departamento Tecnologia", value=True, key="cs_ti",
                    help="Desligado: chamados abertos de todos os departamentos que o token enxerga.")
atualizar = topo.button("Atualizar", icon=":material/refresh:", key="cs_atualizar")
chave = "cs_dados_ti" if so_ti else "cs_dados_todos"
if atualizar or chave not in st.session_state:
    with st.spinner("Lendo os chamados na SULTS…"):
        st.session_state[chave] = robo.chamados_sults("Tecnologia" if so_ti else None)
dados = st.session_state[chave]
if not dados.get("ok"):
    st.error(f"Não consegui ler os chamados: {dados.get('motivo', '')}", icon=":material/cloud_off:")
    st.stop()
st.caption(f"Chamados abertos · departamento: {dados['departamento']} · lidos em {dados['consultado_em']} "
           "pela API (nada foi alterado). *Recebido* = assumido pelo usuário do robô.")

t = dados["totais"]
m = st.columns(4)
m[0].metric("Abertos", t["total"], border=True)
m[1].metric("Não assumidos", t["nao_assumido"], border=True, help="Sem responsável (Fila).")
m[2].metric("Recebidos", t["recebido"], border=True, help="Assumidos pelo usuário do robô.")
m[3].metric("Com outro responsável", t["outro_responsavel"], border=True)

st.markdown("#### Por assunto")
assuntos = pd.DataFrame(dados["por_assunto"])
st.dataframe(
    pd.DataFrame({
        "Assunto": assuntos["assunto"],
        "Não assumidos": assuntos["nao_assumido"],
        "Recebidos": assuntos["recebido"],
        "Com outro responsável": assuntos["outro_responsavel"],
        "Total": assuntos["total"],
        "Chamados": assuntos["chamados"].map(lambda l: ", ".join(f"#{n}" for n in l)),
    }),
    hide_index=True,
    column_config={c: st.column_config.NumberColumn(width="small")
                   for c in ("Não assumidos", "Recebidos", "Com outro responsável", "Total")},
)

lista = pd.DataFrame(dados["chamados"])
if lista.empty:
    st.success("Nenhum chamado aberto.", icon=":material/celebration:")
    st.stop()

st.markdown("#### Chamados")
f1, f2 = st.columns([3, 2])
sit_sel = f1.pills("Situação", list(cc.SITUACOES), format_func=cc.SITUACOES.get, selection_mode="multi",
                   key="cs_situacao")
ass_sel = f2.multiselect("Assunto", [a for a in assuntos["assunto"] if (assuntos.set_index("assunto").loc[a, "total"])],
                         key="cs_assunto", placeholder="Todos")
vista = lista
if sit_sel:
    vista = vista[vista["situacao"].isin(sit_sel)]
if ass_sel:
    vista = vista[vista["assunto"].isin(ass_sel)]


def _data(iso):
    d = pd.to_datetime(iso, utc=True, errors="coerce")
    return d.tz_convert("America/Sao_Paulo").tz_localize(None) if pd.notna(d) else pd.NaT


st.dataframe(
    pd.DataFrame({
        "Chamado": "#" + vista["chamado"],
        "Situação": vista["situacao_texto"],
        "Assunto": vista["assunto"],
        "Título": vista["titulo"],
        "Status": vista["status_texto"],
        "Responsável": vista["responsavel"],
        "Solicitante": vista["solicitante"],
        "Loja": vista["unidade"],
        "Aberto em": vista["aberto_em"].map(_data),
        "Prazo": vista["prazo"].map(_data),
    }),
    hide_index=True,
    column_config={"Aberto em": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm"),
                   "Prazo": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm"),
                   "Título": st.column_config.TextColumn(width="large")},
)
st.caption(f"{len(vista)} de {len(lista)} chamado(s).")
