from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import cadastro_colaboradores as cadastro
from core import criacao_chamados as cc
from core import fontes

aba_base, aba_fontes, aba_regras = st.tabs(["Base SULTS", "Fontes de dados", "Regras cargo → visão"])

# ------------------------------------------------------------------ Base SULTS (atualização manual)
with aba_base:
    st.caption(
        f"Planilha geral de usuários do SULTS, atualizada manualmente. Pasta: `{config.BASE_SULTS_DIR}`. "
        "O painel usa sempre o arquivo mais recente da pasta."
    )
    base, arq = fontes.base_sults()
    idade = fontes.idade_arquivo_dias(arq)
    c1, c2, c3 = st.columns(3)
    c1.metric("Arquivo em uso", arq.name if arq else "Nenhum (exemplo)", border=True)
    c2.metric("Usuários", f"{len(base):,}".replace(",", "."), border=True)
    c3.metric("Atualizada há", f"{idade} dia(s)" if idade is not None else "—", border=True,
              delta="desatualizada" if idade and idade > config.BASE_SULTS_ALERTA_DIAS else None,
              delta_color="inverse")

    with st.container(border=True):
        st.markdown("**Extrair da SULTS (API v1)**")
        token_v1 = cc.token_v1_configurado()
        st.caption("O robô lê pela API v1 todas as pessoas **ativas** com vínculo em loja ativa (CPF, nome, loja, "
                   "cargo, qualificação, e-mails e telefones) e grava `Base_SULTS_<data>_API.xlsx` com as abas "
                   "*Pessoas* e *Diretores*. A API não traz login nem visão: eles são copiados da última exportação "
                   "manual, pelo CPF. Pessoas inativas não vêm pela API (a tela confere o CPF antes de cadastrar).")
        if not token_v1:
            st.caption(":orange[:material/key_off: Falta o token v1: acrescente `SULTS_API_TOKEN_V1=<token>` no "
                       "`.env` do robô (o mesmo token v1 testado em 28/11).]")
        if st.button("Extrair agora", icon=":material/cloud_download:", type="primary", disabled=not token_v1,
                     key="cfg_base_api"):
            with st.spinner("Lendo pessoas e lojas pela API v1 (alguns minutos)…"):
                r = cc.exportar_base()
            fontes.limpar_cache()
            if r.get("ok"):
                st.success(f"Base extraída: {Path(r['arquivo']).name} · {r['pessoas']:,} pessoas · {r['linhas']:,} "
                           f"vínculos · {r['diretores']:,} diretores · login copiado em {r['com_login']:,}."
                           .replace(",", "."))
            else:
                st.error(f"Extração não concluída: {r.get('motivo', '')}")

    with st.container(border=True):
        st.markdown("**Atualizar a base**")
        st.caption("No SULTS, exporte *Pessoas* para Excel e envie o arquivo aqui, ou salve-o direto na pasta acima.")
        novo = st.file_uploader("Exportação Pessoas (.xlsx)", type=["xlsx"], key="cfg_base_upload")
        if novo is not None and st.button("Salvar como base atual", type="primary", icon=":material/save:"):
            config.BASE_SULTS_DIR.mkdir(parents=True, exist_ok=True)
            destino = config.BASE_SULTS_DIR / f"Base_SULTS_{datetime.now():%Y-%m-%d_%H%M}.xlsx"
            destino.write_bytes(novo.getvalue())
            fontes.limpar_cache()
            try:
                linhas = len(fontes.base_sults()[0])
                st.success(f"Base salva: {destino.name} · {linhas:,} usuários.".replace(",", "."))
            except Exception as erro:
                destino.unlink(missing_ok=True)
                st.error(f"Arquivo não reconhecido como exportação do SULTS: {erro}")
        novo_dir = st.file_uploader("Relatório de diretores (.xlsx)", type=["xlsx"], key="cfg_dir_upload",
                                    help="Planilha com a coluna Nome (ou Diretor). Serve para conferir o diretor "
                                         "responsável informado nos chamados de criação de usuário.")
        if novo_dir is not None and st.button("Salvar relatório de diretores", icon=":material/save:"):
            config.BASE_SULTS_DIR.mkdir(parents=True, exist_ok=True)
            destino = config.BASE_SULTS_DIR / f"Diretores_SULTS_{datetime.now():%Y-%m-%d_%H%M}.xlsx"
            destino.write_bytes(novo_dir.getvalue())
            fontes.limpar_cache()
            diretores, _ = fontes.diretores_sults()
            if diretores.empty:
                destino.unlink(missing_ok=True)
                st.error("Nenhum nome encontrado: a planilha precisa da coluna Nome (ou Diretor).")
            else:
                st.success(f"Relatório salvo: {destino.name} · {len(diretores)} diretor(es).")

    arquivos = fontes.arquivos_base_sults()
    if arquivos:
        st.dataframe(
            pd.DataFrame({
                "Arquivo": [a.name for a in arquivos],
                "Modificado em": [datetime.fromtimestamp(a.stat().st_mtime) for a in arquivos],
                "Tamanho (KB)": [round(a.stat().st_size / 1024) for a in arquivos],
            }),
            hide_index=True,
            column_config={"Modificado em": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")},
        )
    if st.button("Recarregar fontes", icon=":material/refresh:"):
        fontes.limpar_cache()
        st.rerun()

# ------------------------------------------------------------------ Fontes
with aba_fontes:
    caminho = config.CONTROLE_ACESSO
    existe = caminho.exists()
    st.markdown(f"**Planilha do Power Automate** · {':green-badge[encontrada]' if existe else ':red-badge[não encontrada]'}")
    st.code(str(caminho), language=None)
    if existe:
        resp, _ = fontes.respostas()
        st.caption(
            f"Aba *{config.ABA_RESPOSTAS}* (tblRespostas): {len(resp)} respostas · última modificação "
            f"{datetime.fromtimestamp(caminho.stat().st_mtime):%d/%m/%Y %H:%M}. Somente leitura."
        )
        st.caption(f"Aba *{config.ABA_UNIDADES}*: {len(fontes.unidades())} unidades.")
    st.markdown("**Dados do painel**")
    st.code(str(config.DADOS), language=None)
    st.caption("status_pedidos.csv · historico.csv · fila_inativacao.csv · regras_cargo.csv")
    st.markdown("**Modo de execução**")
    st.caption("Simulação: nenhuma ação vai ao SULTS. Para produção, defina a variável SULTS_MODO=producao "
               "e ligue o robô em core/sults.py.")

# ------------------------------------------------------------------ Regras
with aba_regras:
    st.caption("Define a visão (perfil), a qualificação e o **código do cargo na SULTS** para cada cargo do "
               "formulário. O código é obrigatório para o cadastro real de colaboradores pela API.")
    cargos_sults = cadastro.ler_cargos()
    c_sync, c_info = st.columns([1, 3], vertical_alignment="center")
    if c_sync.button("Buscar cargos na SULTS", icon=":material/sync:", key="cfg_sync",
                     help="Lê as unidades (CNPJ → código) e os cargos pela API, sem alterar nada."):
        with st.spinner("Consultando a SULTS…"):
            r = cadastro.sincronizar()
        if r.get("ok"):
            st.success(f"{r.get('cargos', 0)} cargos e {r.get('unidades', 0)} unidades atualizados.")
            cargos_sults = cadastro.ler_cargos()
        else:
            st.error(r.get("motivo", "Não foi possível consultar a SULTS."), icon=":material/cloud_off:")
    c_info.caption(f"{len(cargos_sults)} cargos da SULTS conhecidos." if not cargos_sults.empty
                   else "Cargos da SULTS ainda não carregados: use o botão ao lado ou digite o código manualmente.")
    regras = arm.ler_regras()
    editado = st.data_editor(
        regras,
        num_rows="dynamic",
        hide_index=True,
        key="cfg_regras",
        column_config={
            "cargo": st.column_config.TextColumn("Cargo (como aparece no Forms)", required=True),
            "visao": st.column_config.SelectboxColumn(
                "Visão no SULTS",
                options=["Colaborador - Universidade Diniz", "Colaborador - Marketing e Universidade Diniz",
                         "Colaborador - Marketing", "Franqueado / Gestão"],
                required=True,
            ),
            "qualificacao": st.column_config.SelectboxColumn("Qualificação",
                                                             options=["Funcionário", "Proprietário", "Terceirizado"]),
            "job_title_id": st.column_config.TextColumn("Código do cargo na SULTS",
                                                        help="jobTitleId (Buscar cargos na SULTS mostra a lista)"),
        },
    )
    if st.button("Salvar regras", type="primary", icon=":material/save:"):
        arm.gravar_regras(editado)
        st.success("Regras salvas.")
    if not cargos_sults.empty:
        with st.expander(f"Cargos da SULTS ({len(cargos_sults)})", icon=":material/badge:"):
            st.dataframe(cargos_sults, hide_index=True)
