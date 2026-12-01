"""Regras de negócio: cruza pedidos com Unidades, Base SULTS e o status do painel."""
from __future__ import annotations

import pandas as pd

import config
from core import armazenamento as arm
from core import validacao as v


def grupo_motivo(motivo: str) -> str:
    m = (motivo or "").lower()
    if m.startswith("primeiro acesso"):
        return "primeiro"
    if "esqueci" in m or "senha" in m:
        return "senha"
    if "bloque" in m:
        return "bloqueado"
    if "mudei" in m or "mudança" in m:
        return "mudanca"
    return "outros"


def logins_ocupados(base: pd.DataFrame) -> set[str]:
    usados = set(base["login"].dropna().astype(str).str.lower())
    usados |= set(arm.ler_status()["login_criado"].astype(str).str.lower())
    usados.discard("")
    return usados


def codigo_do_cargo(cargo: str, regras: pd.DataFrame) -> str:
    """Código do cargo na SULTS (jobTitleId) definido em Fontes e regras; vazio se não houver."""
    if "job_title_id" not in regras.columns:
        return ""
    linha = regras[regras["cargo"].str.lower() == str(cargo).lower()]
    return "" if linha.empty else str(linha.iloc[0]["job_title_id"] or "").strip()


def visao_do_cargo(cargo: str, regras: pd.DataFrame) -> tuple[str, str]:
    linha = regras[regras["cargo"].str.lower() == str(cargo).lower()]
    if linha.empty:
        return config.VISAO_PADRAO, "Funcionário"
    return linha.iloc[0]["visao"] or config.VISAO_PADRAO, linha.iloc[0]["qualificacao"] or "Funcionário"


def enriquecer_pedidos(resp: pd.DataFrame, base: pd.DataFrame, unid: pd.DataFrame) -> pd.DataFrame:
    df = resp.copy()
    df["cpf_d"] = df["cpf"].map(v.normalizar_cpf)
    df["cnpj_d"] = df["cnpj"].map(v.normalizar_cnpj)
    df["cpf_ok"] = df["cpf_d"].map(v.cpf_valido)
    df["cnpj_ok"] = df["cnpj_d"].map(v.cnpj_valido)
    df["grupo"] = df["motivo"].map(grupo_motivo)

    u = unid.set_index("cnpj")
    df["unidade"] = df["cnpj_d"].map(u["unidade"]).fillna("")
    df["municipio"] = (df["cnpj_d"].map(u["municipio"]).fillna("") + "/" + df["cnpj_d"].map(u["uf"]).fillna("")).str.strip("/")
    df["diretor"] = df["cnpj_d"].map(u["diretor"]).fillna("")
    df["unidade_ok"] = df["unidade"] != ""

    b = base[base["cpf"] != ""].drop_duplicates("cpf").set_index("cpf")
    df["login_atual"] = df["cpf_d"].map(b["login"]).fillna("")
    df["unidade_sults"] = df["cpf_d"].map(b["cnpj"]).map(u["unidade"]).fillna(df["cpf_d"].map(b["unidade"])).fillna("")
    df["existe_sults"] = df["login_atual"] != ""
    df["repetido"] = df.duplicated("cpf_d", keep=False) & (df["cpf_d"] != "")

    st_ = arm.ler_status().set_index("id")
    df["status"] = df["id"].map(st_["status"]).fillna("")
    df["login_criado"] = df["id"].map(st_["login_criado"]).fillna("")
    df["observacoes"] = df["id"].map(st_["observacoes"]).fillna("")
    df["responsavel"] = df["id"].map(st_["responsavel"]).fillna("")
    df["colaborador_id"] = df["id"].map(st_["colaborador_id"]).fillna("")

    df["pendencias"] = df.apply(_pendencias, axis=1)
    df["situacao"] = df.apply(_situacao, axis=1)
    return df.sort_values("concluido_em", ascending=False).reset_index(drop=True)


def _pendencias(r) -> str:
    p = []
    if not r["cpf_ok"]:
        p.append("CPF inválido")
    if not r["cnpj_ok"]:
        p.append("CNPJ inválido")
    elif not r["unidade_ok"]:
        p.append("CNPJ fora de Unidades")
    if not v.telefone_valido(r["telefone"]):
        p.append("Telefone incompleto")
    if r["repetido"]:
        p.append("Pedido repetido")
    return ", ".join(p)


def _situacao(r) -> str:
    if r["status"] in config.STATUS_FINAIS:
        return "Recusado" if r["status"].startswith("Recusado") else "Concluído"
    dados_ruins = (not r["cpf_ok"]) or (not r["cnpj_ok"]) or (not r["unidade_ok"])
    if r["grupo"] == "primeiro":
        if dados_ruins:
            return "Corrigir dados"
        if r["existe_sults"]:
            return "Já tem usuário"
        return "Pronto para criar"
    if r["grupo"] == "outros":
        return "Análise manual"
    if not r["existe_sults"]:
        return "Usuário não encontrado"
    return "Pronto para atender"


SITUACAO_COR = {
    "Pronto para criar": "green",
    "Pronto para atender": "green",
    "Já tem usuário": "orange",
    "Corrigir dados": "red",
    "Usuário não encontrado": "red",
    "Análise manual": "violet",
    "Concluído": "gray",
    "Recusado": "gray",
}


# ------------------------------------------------------------------ inativação
def enriquecer_inativacao(fila: pd.DataFrame, base: pd.DataFrame, unid: pd.DataFrame) -> pd.DataFrame:
    df = fila.copy()
    if df.empty:
        for c in ("cpf_ok", "login", "nome_sults", "cnpj_sults", "unidade_sults", "mesma_loja", "situacao"):
            df[c] = pd.Series(dtype="object")
        return df
    df["cpf"] = df["cpf"].map(v.normalizar_cpf)
    df["cnpj_solicitante"] = df["cnpj_solicitante"].map(v.normalizar_cnpj)
    df["cpf_ok"] = df["cpf"].map(v.cpf_valido)
    b = base[base["cpf"] != ""].drop_duplicates("cpf").set_index("cpf")
    df["login"] = df["cpf"].map(b["login"]).fillna("")
    df["nome_sults"] = df["cpf"].map(b["nome"]).fillna("")
    df["cnpj_sults"] = df["cpf"].map(b["cnpj"]).fillna("")
    u = unid.set_index("cnpj")["unidade"]
    df["unidade_sults"] = df["cnpj_sults"].map(u).fillna(df["cpf"].map(b["unidade"])).fillna("")
    df["mesma_loja"] = (df["cnpj_solicitante"] == "") | (df["cnpj_solicitante"] == df["cnpj_sults"])

    def situacao(r):
        if r["status"] in ("Inativado", "Devolvido ao solicitante"):
            return r["status"]
        if not r["cpf_ok"]:
            return "CPF inválido"
        if not r["login"]:
            return "Não localizado"
        if not r["mesma_loja"]:
            return "Confirmar loja"
        return "Pode inativar"

    df["situacao"] = df.apply(situacao, axis=1)
    return df


SITUACAO_INAT_COR = {
    "Pode inativar": "green",
    "Confirmar loja": "orange",
    "Não localizado": "red",
    "CPF inválido": "red",
    "Inativado": "gray",
    "Devolvido ao solicitante": "gray",
}
