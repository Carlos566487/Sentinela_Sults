"""Histórico e rastreabilidade dos chamados encerrados com êxito (historico/chamados_encerrados.csv do robô)."""
import pandas as pd
import streamlit as st

from core import robo_inativacao as robo, ui
from core import validacao as v

st.caption("Cada linha é um chamado **encerrado com êxito** depois da confirmação da inativação (botão verde "
           "\"Ativar Pessoa\" no passo 29.1). Registro gravado pelo robô em "
           f"`{robo.ARQ_ENCERRADOS}`.")

df = robo.ler_encerrados()
if df.empty:
    cfg = robo.config_robo()
    st.info("Nenhum chamado encerrado ainda." + ("" if cfg["api_ok"] else
            f" O encerramento pela API está desligado: {cfg['motivo']}."), icon=":material/inbox:")
    st.stop()

# ------------------------------------------------------------------ filtros
f1, f2, f3 = st.columns([2, 2, 3], vertical_alignment="bottom")
periodo = f1.date_input("Período", value=(df["_data"].min().date(), df["_data"].max().date()),
                        format="DD/MM/YYYY", key="enc_periodo")
situacoes = f2.pills("Situação", sorted(df["situacao"].unique()), selection_mode="multi", key="enc_situacao")
busca = f3.text_input("Buscar nº do chamado, colaborador ou CNPJ", key="enc_busca")

vista = df
if isinstance(periodo, tuple) and len(periodo) == 2:
    vista = vista[(vista["_data"].dt.date >= periodo[0]) & (vista["_data"].dt.date <= periodo[1])]
if situacoes:
    vista = vista[vista["situacao"].isin(situacoes)]
if busca:
    alvo = busca.lower().lstrip("#")
    vista = vista[vista[["chamado", "colaborador", "cnpj_loja"]]
                  .apply(lambda c: c.str.lower().str.contains(alvo, regex=False)).any(axis=1)]

# ------------------------------------------------------------------ indicadores
hoje = pd.Timestamp.now().normalize()
m1, m2, m3, m4 = st.columns(4)
m1.metric("Chamados encerrados (filtro)", len(vista), border=True)
m2.metric("Encerrados hoje", int((df["_data"] >= hoje).sum()), border=True)
m3.metric("No mês", int((df["_data"] >= hoje.replace(day=1)).sum()), border=True)
m4.metric("Concluídos", int((vista["situacao"] == "concluido").sum()), border=True,
          help="Resolvidos = mensagem + situação Resolvido. Concluídos = também finalizados (Concluído).")

st.dataframe(
    pd.DataFrame({
        "Encerrado em": vista["_data"],
        "Chamado": "#" + vista["chamado"],
        "Situação": vista["situacao"].map({"resolvido": "Resolvido", "concluido": "Concluído"}).fillna(vista["situacao"]),
        "Colaborador": vista["colaborador"],
        "CPF": vista["cpf"].map(v.mascarar_cpf),
        "CNPJ da loja": vista["cnpj_loja"].map(v.formatar_cnpj),
        "Interação": vista["interacao_id"],
        "Rastreio": vista["id_tratamento"],
        "Origem": vista["origem"].map({"robo": "Robô", "painel": "Painel"}).fillna(vista["origem"]),
    }),
    hide_index=True,
    column_config={"Encerrado em": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")},
)
st.caption("O CPF completo fica só no arquivo do robô (pasta historico/, acesso restrito). "
           "O nº de rastreio liga cada encerramento à linha da rastreabilidade do robô.")

exportar = vista.drop(columns=["_data"]).assign(cpf=vista["cpf"].map(v.mascarar_cpf))
st.download_button("Exportar .xlsx", ui.para_excel({"Chamados encerrados": exportar}),
                   "Chamados_encerrados_SULTS.xlsx", icon=":material/download:")
