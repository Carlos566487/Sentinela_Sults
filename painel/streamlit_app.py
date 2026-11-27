"""Sentinela_Sults · Painel de Automação SULTS — Diniz Franchising.

Executar:  streamlit run streamlit_app.py
"""
import streamlit as st

import config
from core import marca

st.set_page_config(
    page_title=f"{config.NOME_PROJETO} · {config.EMPRESA}",
    page_icon=str(marca.LOGO) if marca.LOGO.exists() else ":material/manage_accounts:",
    layout="wide",
)

if "operador" not in st.session_state:
    st.session_state.operador = ""

pagina = st.navigation(
    {
        "": [
            st.Page("app_pages/central.py", title="Central", icon=":material/dashboard:", default=True),
        ],
        "Chamados": [
            st.Page("app_pages/chamados_sults.py", title="Chamados na SULTS", icon=":material/inbox:"),
            st.Page("app_pages/criacao.py", title="Criação de usuário", icon=":material/person_add:"),
            st.Page("app_pages/inativacao.py", title="Inativação de usuário", icon=":material/person_off:"),
            st.Page("app_pages/planilha.py", title="Acessos via planilha", icon=":material/upload_file:"),
        ],
        "Controle": [
            st.Page("app_pages/historico.py", title="Histórico", icon=":material/history:"),
            st.Page("app_pages/encerrados.py", title="Chamados encerrados", icon=":material/task_alt:"),
            st.Page("app_pages/configuracoes.py", title="Fontes e regras", icon=":material/tune:"),
        ],
    },
    position="sidebar",
)

marca.aplicar_estilo()

with st.sidebar:
    st.text_input(
        "Operador",
        key="operador",
        placeholder="Seu nome",
        help="Gravado no histórico como responsável pelas ações.",
    )
    if config.MODO_SIMULACAO:
        st.caption(":material/science: Modo simulação: nenhuma ação de criação é enviada ao SULTS. "
                   "Status e histórico ficam na pasta dados/ do painel.")
    marca.rodape_lateral()

# A simulação vale para a criação de usuários; a inativação usa o robô real (com Teste/Produção na própria página)
rotulo_modo = None
if pagina.title == "Inativação de usuário":
    rotulo_modo = "Produção" if st.session_state.get("inat_modo") == "real" else "Teste"
elif pagina.title == "Chamados na SULTS":
    rotulo_modo = "Somente leitura"
marca.cabecalho(pagina.title, (st.session_state.operador or "").strip(), config.MODO_SIMULACAO, rotulo_modo)
pagina.run()
