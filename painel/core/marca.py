"""Identidade visual Diniz Franchising: cabeçalho com logo em todas as telas + ajustes de estilo."""
from __future__ import annotations

import base64
from functools import lru_cache
from html import escape

import streamlit as st

import config

LOGO = config.RAIZ / "assets" / "logo_diniz_franchising.png"

VERMELHO = "#B7002B"
VERMELHO_ESCURO = "#8A0021"
GRAFITE = "#1C1C21"


@lru_cache(maxsize=1)
def _logo_b64() -> str:
    try:
        return base64.b64encode(LOGO.read_bytes()).decode()
    except OSError:
        return ""


CSS = f"""
<style>
/* ---------- cabeçalho corporativo fixo no topo da área principal ---------- */
/* fixa o contêiner do Streamlit que envolve o cabeçalho (sticky precisa estar nele) */
.stElementContainer:has(.dz-topo), [data-testid="stElementContainer"]:has(.dz-topo) {{
  position: sticky; top: 3.75rem; z-index: 990;
}}
.dz-topo {{
  display: flex; align-items: center; gap: 20px;
  background: #FFFFFF;
  border: 1px solid #E2E2E6; border-radius: 12px;
  padding: 10px 20px 10px 10px;
  box-shadow: 0 1px 2px rgba(28,28,33,.04), 0 6px 18px -12px rgba(28,28,33,.18);
  margin-bottom: 6px;
}}
.dz-topo img {{ height: 54px; width: auto; border-radius: 7px; display: block; }}
.dz-sep {{ width: 1px; align-self: stretch; background: #E2E2E6; }}
.dz-titulos {{ display: flex; flex-direction: column; min-width: 0; gap: 1px; }}
.dz-sistema {{ font-size: .72rem; font-weight: 600; letter-spacing: .12em; text-transform: uppercase;
  color: {VERMELHO}; }}
.dz-pagina {{ font-family: "Montserrat", "Inter", sans-serif; font-weight: 800; font-size: 1.45rem;
  color: {GRAFITE}; line-height: 1.15; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.dz-meta {{ margin-left: auto; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  justify-content: flex-end; }}
.dz-chip {{ font-size: .76rem; font-weight: 600; padding: 4px 10px; border-radius: 999px;
  border: 1px solid #E2E2E6; color: #4A4A52; background: #F7F7F8; white-space: nowrap; }}
.dz-chip.sim {{ color: #8A5A00; background: #FFF4DC; border-color: #F2DDA6; }}
.dz-chip.prod {{ color: #FFFFFF; background: {VERMELHO}; border-color: {VERMELHO}; }}
.dz-chip b {{ font-weight: 700; color: {GRAFITE}; }}
@media (max-width: 760px) {{
  .dz-topo {{ flex-wrap: wrap; gap: 12px; }}
  .dz-topo img {{ height: 42px; }}
  .dz-sep {{ display: none; }}
  .dz-meta {{ margin-left: 0; justify-content: flex-start; }}
  .dz-pagina {{ font-size: 1.2rem; }}
}}

/* barra superior padrão do Streamlit: mesma cor do fundo, para o conteúdo não aparecer por trás ao rolar */
[data-testid="stHeader"] {{ background: #F5F5F6; }}
.block-container {{ padding-top: 3.9rem; }}

/* ---------- cartões de indicadores ---------- */
[data-testid="stMetric"] {{ background: #FFFFFF; border-radius: 10px; }}
[data-testid="stMetricValue"] {{ font-family: "Montserrat", "Inter", sans-serif; font-weight: 700;
  color: {GRAFITE}; }}
[data-testid="stMetricLabel"] p {{ font-weight: 600; color: #5B5B63; font-size: .82rem; }}

/* contêineres com borda = superfícies brancas */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {{ background: #FFFFFF; }}

/* ---------- barra lateral grafite ---------- */
[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {{
  background: rgba(183,0,43,.28);
}}
[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: #FFFFFF; font-weight: 600; }}
[data-testid="stSidebar"] [data-testid="stNavSectionHeader"] {{ color: #9A9AA3; letter-spacing: .08em;
  text-transform: uppercase; font-size: .72rem; }}
.dz-lateral-rodape {{ font-size: .72rem; color: #8C8C95; line-height: 1.5; margin-top: 8px; }}
.dz-lateral-rodape b {{ color: #C9C9CF; font-weight: 600; }}

/* botões primários com hover em vermelho escuro */
.stButton button[kind="primary"]:hover, .stDownloadButton button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover {{ background: {VERMELHO_ESCURO}; border-color: {VERMELHO_ESCURO}; }}

/* abas: sublinhado vermelho mais firme */
[data-baseweb="tab-highlight"] {{ background-color: {VERMELHO}; height: 3px; }}
</style>
"""


def aplicar_estilo():
    st.markdown(CSS, unsafe_allow_html=True)


def cabecalho(titulo_pagina: str, operador: str, simulacao: bool, rotulo_modo: str | None = None):
    """rotulo_modo: texto próprio da página (ex.: 'Teste'), no lugar de Modo simulação/Produção."""
    logo = _logo_b64()
    img = f'<img src="data:image/png;base64,{logo}" alt="Diniz Franchising">' if logo else ""
    if rotulo_modo:
        modo = f'<span class="dz-chip {"prod" if rotulo_modo == "Produção" else "sim"}">{escape(rotulo_modo)}</span>'
    else:
        modo = ('<span class="dz-chip sim">Modo simulação</span>' if simulacao
                else '<span class="dz-chip prod">Produção</span>')
    oper = (f'<span class="dz-chip">Operador: <b>{escape(operador)}</b></span>' if operador
            else '<span class="dz-chip">Operador não informado</span>')
    st.markdown(
        f"""<div class="dz-topo">
              {img}
              <div class="dz-sep"></div>
              <div class="dz-titulos">
                <span class="dz-sistema">{escape(config.NOME_PROJETO)} · {escape(config.NOME_COMPONENTE)}</span>
                <span class="dz-pagina">{escape(titulo_pagina)}</span>
              </div>
              <div class="dz-meta">{modo}{oper}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def rodape_lateral():
    st.markdown(
        f'<div class="dz-lateral-rodape"><b>{escape(config.NOME_PROJETO)}</b> v{escape(config.VERSAO)}<br>'
        f"{escape(config.EMPRESA)} · Tecnologia da Informação</div>",
        unsafe_allow_html=True,
    )
