import pandas as pd
import streamlit as st

from core import armazenamento as arm
from core import ui

hist = arm.ler_historico()
st.caption("Registro de todas as ações executadas pelo painel: quem fez, quando, em qual chamado e com qual resultado.")

if hist.empty:
    st.caption("Nenhuma ação registrada ainda.")
    st.stop()

hist["quando"] = pd.to_datetime(hist["quando"], errors="coerce")
f1, f2, f3 = st.columns([2, 2, 3])
fluxos = f1.multiselect("Fluxo", sorted(hist["fluxo"].unique()), key="hist_fluxo")
resultado = f2.segmented_control("Resultado", ["Sucesso", "Falha"], key="hist_res")
busca = f3.text_input("Buscar nome, login, chamado ou ID do Forms", key="hist_busca")
periodo = st.date_input("Período", value=(hist["quando"].min().date(), hist["quando"].max().date()), key="hist_periodo",
                        format="DD/MM/YYYY")

df = hist
if fluxos:
    df = df[df["fluxo"].isin(fluxos)]
if resultado:
    df = df[df["resultado"] == resultado]
if busca:
    alvo = busca.lower()
    df = df[df[["nome", "login", "referencia", "detalhe"]].apply(lambda c: c.str.lower().str.contains(alvo, regex=False)).any(axis=1)]
if isinstance(periodo, tuple) and len(periodo) == 2:
    ini, fim = periodo
    df = df[(df["quando"].dt.date >= ini) & (df["quando"].dt.date <= fim)]

m1, m2, m3 = st.columns(3)
m1.metric("Ações no filtro", len(df), border=True)
m2.metric("Com falha", int((df["resultado"] == "Falha").sum()), border=True)
m3.metric("Operadores", df["responsavel"].nunique(), border=True)

st.dataframe(
    df,
    hide_index=True,
    column_config={
        "quando": st.column_config.DatetimeColumn("Quando", format="DD/MM/YYYY HH:mm:ss"),
        "fluxo": "Fluxo", "referencia": "Referência", "cpf": "CPF", "nome": "Colaborador", "login": "Login",
        "cnpj": "CNPJ", "acao": "Ação", "resultado": "Resultado", "responsavel": "Responsável", "detalhe": "Detalhe",
    },
)
st.download_button("Exportar .xlsx", ui.para_excel({"Histórico": df}), "Historico_Automacao_SULTS.xlsx",
                   icon=":material/download:")
