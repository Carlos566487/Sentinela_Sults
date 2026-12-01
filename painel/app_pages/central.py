import altair as alt
import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import fontes, regras

resp, origem = fontes.respostas()
base, arq_base = fontes.base_sults()
unid = fontes.unidades()
pedidos = regras.enriquecer_pedidos(resp, base, unid)
fila_inat = regras.enriquecer_inativacao(arm.ler_inativacao(), base, unid)
hist = arm.ler_historico()

if origem == "exemplo":
    st.info(
        f"Planilha do Power Automate não encontrada em `{config.CONTROLE_ACESSO}`. Mostrando dados de exemplo.",
        icon=":material/info:",
    )

abertos = pedidos[~pedidos["situacao"].isin(["Concluído", "Recusado"])]
prontos = abertos[abertos["situacao"].isin(["Pronto para criar", "Pronto para atender"])]
com_pend = abertos[abertos["situacao"].isin(["Corrigir dados", "Usuário não encontrado", "Análise manual"])]
inat_abertas = fila_inat[~fila_inat["situacao"].isin(["Inativado", "Devolvido ao solicitante"])] if not fila_inat.empty else fila_inat
idade = fontes.idade_arquivo_dias(arq_base)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Pedidos de acesso", len(pedidos), help="Linhas da tblRespostas (Forms → Power Automate)", border=True)
c2.metric("Em aberto", len(abertos), border=True)
c3.metric("Prontos para executar", len(prontos), border=True)
c4.metric("Com pendência", len(com_pend), border=True)
c5.metric("Inativações na fila", len(inat_abertas), border=True)

if arq_base is None:
    st.warning("Nenhuma planilha geral do SULTS no diretório da base. Envie uma exportação em **Fontes e regras**.",
               icon=":material/folder_off:")
elif idade is not None and idade > config.BASE_SULTS_ALERTA_DIAS:
    st.warning(f"A base de usuários do SULTS (`{arq_base.name}`) tem {idade} dias. "
               "Atualize em **Fontes e regras** para evitar criar usuários duplicados.", icon=":material/update:")
else:
    st.caption(f"Base SULTS em uso: `{arq_base.name}` · {len(base):,} usuários · atualizada há {idade} dia(s)".replace(",", "."))

esq, dir_ = st.columns([3, 2])

with esq:
    with st.container(border=True):
        st.subheader("Pedidos em aberto por motivo")
        if abertos.empty:
            st.caption("Nenhum pedido em aberto.")
        else:
            por = (
                abertos.assign(Motivo=abertos["grupo"].map(config.MOTIVOS), Situação=abertos["situacao"])
                .groupby(["Motivo", "Situação"]).size().reset_index(name="Pedidos")
            )
            cores = {"Pronto para criar": "#B7002B", "Pronto para atender": "#E0334F", "Já tem usuário": "#3F3F46",
                     "Corrigir dados": "#E07A8B", "Usuário não encontrado": "#7A0E26", "Análise manual": "#A1A1AA"}
            dominio = [s for s in cores if s in set(por["Situação"])]
            grafico = (
                alt.Chart(por)
                .mark_bar(cornerRadiusEnd=3, height=22)
                .encode(
                    y=alt.Y("Motivo:N", title=None, sort="-x", axis=alt.Axis(labelLimit=180)),
                    x=alt.X("Pedidos:Q", title="Pedidos", axis=alt.Axis(tickMinStep=1, grid=True)),
                    color=alt.Color("Situação:N", scale=alt.Scale(domain=dominio, range=[cores[d] for d in dominio]),
                                    legend=alt.Legend(orient="bottom", title=None, columns=2, labelLimit=220)),
                    order=alt.Order("Situação:N"),
                    tooltip=["Motivo", "Situação", "Pedidos"],
                )
                .properties(height=250)
            )
            st.altair_chart(grafico)

    with st.container(border=True):
        st.subheader("Precisa de atenção")
        if com_pend.empty:
            st.caption("Nenhuma pendência nos pedidos em aberto.")
        else:
            st.dataframe(
                com_pend[["id", "concluido_em", "nome", "unidade", "situacao", "pendencias"]].head(15),
                hide_index=True,
                column_config={
                    "id": "ID",
                    "concluido_em": st.column_config.DatetimeColumn("Recebido", format="DD/MM HH:mm"),
                    "nome": "Nome",
                    "unidade": "Unidade",
                    "situacao": "Situação",
                    "pendencias": "Pendências",
                },
            )
            st.page_link("app_pages/cadastro.py", label="Abrir Cadastro de colaboradores", icon=":material/arrow_forward:")

with dir_:
    with st.container(border=True):
        st.subheader("Alertas da planilha")
        alertas = {
            "CPF inválido": int((~pedidos["cpf_ok"]).sum()),
            "CNPJ inválido": int((~pedidos["cnpj_ok"]).sum()),
            "CNPJ fora de Unidades": int((pedidos["cnpj_ok"] & ~pedidos["unidade_ok"]).sum()),
            "Pedidos repetidos": int(pedidos["repetido"].sum()),
            "Já existem no SULTS": int(pedidos["existe_sults"].sum()),
            "Sem autorização LGPD gravada": int((pedidos["lgpd"] == "").sum()),
        }
        st.dataframe(
            pd.DataFrame({"Alerta": alertas.keys(), "Pedidos": alertas.values()}),
            hide_index=True,
        )
        st.caption("Mesmos critérios da aba Painel do Controle_Acesso_SULTS.xlsx, calculados aqui com a base SULTS mais recente.")

    with st.container(border=True):
        st.subheader("Últimas ações")
        if hist.empty:
            st.caption("Nenhuma ação registrada ainda. As execuções feitas no painel aparecem aqui.")
        else:
            st.dataframe(
                hist[["quando", "fluxo", "acao", "nome", "resultado"]].head(8),
                hide_index=True,
                column_config={"quando": "Quando", "fluxo": "Fluxo", "acao": "Ação", "nome": "Colaborador",
                               "resultado": "Resultado"},
            )
