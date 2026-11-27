import io

import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import fontes, regras, sults, ui
from core import validacao as v

base, _ = fontes.base_sults()
unid = fontes.unidades()
regras_cargo = arm.ler_regras()
cli = sults.cliente()

COLUNAS_MODELO = ["CPF", "NOME COLABORADOR", "CELULAR", "CNPJ LOJA", "QUALIFICAÇÃO", "CARGO", "SULTS USUARIO"]
MAPA = {"CPF": "cpf", "NOME COLABORADOR": "nome", "CELULAR": "celular", "E-MAIL CORPORATIVO": "email",
        "CNPJ LOJA": "cnpj", "QUALIFICAÇÃO": "qualificacao", "CARGO": "cargo", "SULTS USUARIO": "login"}

st.caption("Lê a *Planilha para Preenchimento SULTS* anexada ao chamado, valida linha a linha e cria só as linhas válidas.")


def modelo_xlsx() -> bytes:
    exemplo = pd.DataFrame([["390.533.447-05", "Nome Exemplo Sobrenome", "(11) 98765-4321", "11.222.333/0001-81",
                             "Funcionário", "Vendedor(a) / Consultor(a) de Vendas", ""]], columns=COLUNAS_MODELO)
    return ui.para_excel({"Preenchimento": exemplo, "Cargos": regras_cargo[["cargo"]].rename(columns={"cargo": "CARGO"})})


def ler_planilha(arquivo) -> tuple[pd.DataFrame, bool]:
    bruto = pd.read_excel(arquivo, header=None, dtype=str).fillna("")
    linha_cab = next((i for i, row in bruto.iterrows() if "CPF" in [str(x).strip().upper() for x in row]), None)
    if linha_cab is None:
        raise ValueError("Não encontrei a linha de cabeçalho com a coluna CPF.")
    cab = [str(x).strip().upper() for x in bruto.iloc[linha_cab]]
    df = bruto.iloc[linha_cab + 1:].copy()
    df.columns = cab
    tem_senha = any("SENHA" in c and (df[c].astype(str).str.strip() != "").any() for c in cab)
    df = df.rename(columns={c: MAPA[c] for c in cab if c in MAPA})
    for c in MAPA.values():
        if c not in df.columns:
            df[c] = ""
    df = df[list(MAPA.values())].apply(lambda s: s.astype(str).str.strip())
    df = df[(df["cpf"] != "") | (df["nome"] != "")]
    df.insert(0, "linha", df.index + 1)
    return df.reset_index(drop=True), tem_senha


def validar(df: pd.DataFrame) -> pd.DataFrame:
    ocupados = regras.logins_ocupados(base)
    cpfs_base = set(base["cpf"])
    cnpjs = set(unid["cnpj"])
    cargos = set(regras_cargo["cargo"].str.lower())
    out = df.copy()
    out["cpf_d"] = out["cpf"].map(v.normalizar_cpf)
    out["cnpj_d"] = out["cnpj"].map(v.normalizar_cnpj)
    dup = out.duplicated("cpf_d", keep="first") & (out["cpf_d"] != "")
    logins, classe, problema = [], [], []
    for i, r in out.iterrows():
        erros, avisos = [], []
        if not r["nome"]:
            erros.append("nome vazio")
        if not v.cpf_valido(r["cpf_d"]):
            erros.append("CPF inválido")
        if r["cnpj_d"] not in cnpjs:
            erros.append("CNPJ não é unidade da rede")
        if not v.telefone_valido(r["celular"]):
            avisos.append("celular incompleto")
        if not r["cargo"]:
            avisos.append("cargo vazio")
        elif r["cargo"].lower() not in cargos:
            avisos.append("cargo fora das regras (usa visão padrão)")
        login = r["login"].lower().rstrip(".") if r["login"] and not r["login"].endswith(".") else ""
        if not login:
            login, _ = v.sugerir_login(r["nome"], ocupados)
        elif login in ocupados:
            avisos.append(f"login {login} ocupado")
            login, _ = v.sugerir_login(r["nome"], ocupados)
        if dup.iloc[i]:
            classe.append("Duplicada")
            erros.append("CPF repetido na planilha")
        elif r["cpf_d"] in cpfs_base:
            classe.append("Já existe no SULTS")
            erros.append("já tem usuário: " + base.loc[base["cpf"] == r["cpf_d"], "login"].iloc[0])
        elif erros:
            classe.append("Erro")
        else:
            classe.append("Válida")
            ocupados.add(login)
        logins.append(login)
        problema.append("; ".join(erros + avisos))
    out["login_final"] = logins
    out["classe"] = classe
    out["problema"] = problema
    return out


topo = st.container(horizontal=True, vertical_alignment="bottom")
arquivo = st.file_uploader("Planilha do chamado (.xlsx)", type=["xlsx"], key="plan_arquivo")
topo.download_button("Baixar modelo sem senhas", modelo_xlsx(), "Modelo_Acessos_SULTS.xlsx",
                     icon=":material/download:")
chamado = topo.text_input("Nº do chamado", key="plan_chamado", width=200)

if arquivo is None:
    st.caption("Envie a planilha anexada ao chamado. O modelo atual (com colunas SENHA) também é aceito; "
               "as senhas são ignoradas.")
    st.stop()

try:
    dados, tem_senha = ler_planilha(io.BytesIO(arquivo.getvalue()))
except Exception as erro:
    st.error(f"Não consegui ler a planilha: {erro}")
    st.stop()

if tem_senha:
    st.warning("A planilha traz senhas preenchidas. Elas foram ignoradas: o robô gera senha provisória com troca "
               "no primeiro acesso. Peça às lojas para usar o modelo sem senhas.", icon=":material/key_off:")

res = validar(dados)
cont = res["classe"].value_counts()
m1, m2, m3, m4 = st.columns(4)
m1.metric("Válidas", int(cont.get("Válida", 0)), border=True)
m2.metric("Já existem no SULTS", int(cont.get("Já existe no SULTS", 0)), border=True)
m3.metric("Com erro", int(cont.get("Erro", 0)), border=True)
m4.metric("Duplicadas", int(cont.get("Duplicada", 0)), border=True)

filtro = st.pills("Mostrar", ["Válida", "Já existe no SULTS", "Erro", "Duplicada"], selection_mode="multi",
                  default=["Erro", "Duplicada", "Já existe no SULTS"] if (res["classe"] != "Válida").any() else ["Válida"],
                  key=f"plan_filtro_{arquivo.file_id}")
vista = res[res["classe"].isin(filtro)] if filtro else res
st.dataframe(
    pd.DataFrame({
        "Linha": vista["linha"], "CPF": vista["cpf_d"].map(v.mascarar_cpf), "Nome": vista["nome"].map(v.normalizar_nome),
        "CNPJ": vista["cnpj_d"].map(v.formatar_cnpj), "Cargo": vista["cargo"], "Login": vista["login_final"],
        "Classe": vista["classe"], "Problema": vista["problema"],
    }),
    hide_index=True,
    column_config={"Problema": st.column_config.TextColumn(width="large"), "Linha": st.column_config.NumberColumn(width="small")},
)

validas = res[res["classe"] == "Válida"]
relatorio = res.assign(cpf=res["cpf_d"].map(v.formatar_cpf))[["linha", "cpf", "nome", "cnpj", "cargo", "login_final",
                                                               "classe", "problema"]]
acoes = st.container(horizontal=True)
acoes.download_button("Baixar relatório de validação", ui.para_excel({"Validação": relatorio}),
                      f"Validacao_{chamado or 'planilha'}.xlsx", icon=":material/download:")


@st.dialog("Criar acessos da planilha", width="large")
def criar_lote(lote: pd.DataFrame):
    st.write(f"{len(lote)} linhas válidas serão criadas no SULTS.")
    ok = st.checkbox("Conferi as linhas válidas")
    if st.button("Criar acessos", type="primary", disabled=not ok, icon=":material/group_add:"):
        barra, falhas = st.progress(0.0), 0
        for i, (_, r) in enumerate(lote.iterrows(), start=1):
            visao, qualif = regras.visao_do_cargo(r["cargo"], regras_cargo)
            dados_u = dict(nome=v.normalizar_nome(r["nome"]), cpf=r["cpf_d"], telefone=v.so_digitos(r["celular"]),
                           cnpj=r["cnpj_d"], cargo=r["cargo"], login=r["login_final"],
                           email=f"{r['login_final']}@{config.DOMINIO_EMAIL}", visao=visao,
                           qualificacao=r["qualificacao"] or qualif)
            resultado = sults.executar(cli.criar_usuario, dados_u)
            falhas += 0 if resultado.ok else 1
            arm.registrar("Acessos via planilha", "Criar usuário", "Sucesso" if resultado.ok else "Falha", ui.operador(),
                          referencia=f"Chamado {chamado or '—'} · linha {r['linha']}", cpf=v.mascarar_cpf(r["cpf_d"]),
                          nome=dados_u["nome"], login=r["login_final"], cnpj=r["cnpj_d"], detalhe=resultado.mensagem)
            barra.progress(i / len(lote), text=f"{i} de {len(lote)} · {r['login_final']}")
        st.session_state.plan_msg = f"{len(lote) - falhas} acessos criados, {falhas} com falha."
        st.rerun()


if acoes.button(f"Criar {len(validas)} válidas", type="primary", icon=":material/group_add:",
                disabled=validas.empty or not (st.session_state.get("operador") or "").strip()):
    criar_lote(validas)
if msg := st.session_state.pop("plan_msg", None):
    st.success(msg + " Veja os detalhes em Histórico.")
if not (st.session_state.get("operador") or "").strip():
    ui.exigir_operador()
