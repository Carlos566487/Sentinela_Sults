"""Pequenos utilitários de interface reutilizados pelas páginas."""
from __future__ import annotations

import io

import pandas as pd
import streamlit as st


def operador() -> str:
    return (st.session_state.get("operador") or "").strip() or "Não informado"


def tem_operador() -> bool:
    """O operador preencheu o nome (operador() devolve "Não informado" quando está vazio)."""
    return bool((st.session_state.get("operador") or "").strip())


def exigir_operador() -> bool:
    if not (st.session_state.get("operador") or "").strip():
        st.warning("Informe seu nome em **Operador**, na barra lateral, para registrar as ações.", icon=":material/badge:")
        return False
    return True


def badge(texto: str, cores: dict[str, str]) -> str:
    cor = cores.get(texto, "gray")
    return f":{cor}-badge[{texto}]"


def para_excel(dfs: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nome, df in dfs.items():
            df.to_excel(w, sheet_name=nome[:31], index=False)
    return buf.getvalue()


def mensagem_chamado(rotulo: str, texto: str):
    """Mostra o texto da resposta do chamado com botão de copiar (canto do bloco)."""
    st.caption(rotulo)
    st.code(texto, language=None, wrap_lines=True)
