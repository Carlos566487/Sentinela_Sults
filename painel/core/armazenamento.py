"""Armazenamento próprio do painel (CSV na pasta dados/).

O painel NÃO escreve no Controle_Acesso_SULTS.xlsx: status, histórico e fila de inativação
ficam aqui, sempre ligados pelo ID da resposta do Forms ou pelo nº do chamado.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import pandas as pd

import config

ARQ_STATUS = config.DADOS / "status_pedidos.csv"
ARQ_HISTORICO = config.DADOS / "historico.csv"
ARQ_INATIVACAO = config.DADOS / "fila_inativacao.csv"
ARQ_REGRAS = config.DADOS / "regras_cargo.csv"

COLS_STATUS = ["id", "status", "login_criado", "data_liberacao", "responsavel", "observacoes", "atualizado_em",
               "colaborador_id"]  # colaborador_id = pessoa já criada na SULTS pela API (falta concluir)
COLS_HIST = ["quando", "fluxo", "referencia", "cpf", "nome", "login", "cnpj", "acao", "resultado", "responsavel", "detalhe"]
COLS_INAT = ["item", "chamado", "recebido_em", "cpf", "nome_informado", "cnpj_solicitante", "solicitante",
             "status", "executado_em", "observacoes"]
COLS_REGRAS = ["cargo", "visao", "qualificacao", "job_title_id"]  # job_title_id = código do cargo na SULTS

REGRAS_PADRAO = [
    ("Vendedor(a) / Consultor(a) de Vendas", config.VISAO_PADRAO, "Funcionário"),
    ("Gerente / Gerente de Loja", config.VISAO_PADRAO, "Funcionário"),
    ("Caixa / Operador(a) de Caixa", config.VISAO_PADRAO, "Funcionário"),
    ("Auxiliar de Loja / Auxiliar de Vendas", config.VISAO_PADRAO, "Funcionário"),
    ("Administrativo / Auxiliar Administrativo", config.VISAO_PADRAO, "Funcionário"),
    ("Supervisor(a)", config.VISAO_PADRAO, "Funcionário"),
    ("Diretor(a)", "Franqueado / Gestão", "Proprietário"),
]


def agora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ler(caminho, colunas) -> pd.DataFrame:
    if caminho.exists():
        df = pd.read_csv(caminho, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        for c in colunas:
            if c not in df.columns:
                df[c] = ""
        return df[colunas]
    return pd.DataFrame({c: pd.Series(dtype="string") for c in colunas})


def _gravar(df: pd.DataFrame, caminho):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temp = caminho.with_suffix(".tmp")
    df.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(caminho)


# ------------------------------------------------------------------ status dos pedidos (Forms)
def ler_status() -> pd.DataFrame:
    return _ler(ARQ_STATUS, COLS_STATUS)


def gravar_status(id_pedido: str, **campos):
    df = ler_status()
    campos = {k: ("" if v is None else str(v)) for k, v in campos.items()}
    campos["atualizado_em"] = agora()
    if (df["id"] == id_pedido).any():
        for k, val in campos.items():
            df.loc[df["id"] == id_pedido, k] = val
    else:
        linha = {c: "" for c in COLS_STATUS} | {"id": id_pedido} | campos
        df = pd.concat([df, pd.DataFrame([linha])], ignore_index=True)
    _gravar(df, ARQ_STATUS)


# ------------------------------------------------------------------ histórico / auditoria
def ler_historico() -> pd.DataFrame:
    df = _ler(ARQ_HISTORICO, COLS_HIST)
    return df.sort_values("quando", ascending=False).reset_index(drop=True)


def registrar(fluxo, acao, resultado, responsavel, referencia="", cpf="", nome="", login="", cnpj="", detalhe=""):
    df = _ler(ARQ_HISTORICO, COLS_HIST)
    linha = dict(quando=agora(), fluxo=fluxo, referencia=referencia, cpf=cpf, nome=nome, login=login, cnpj=cnpj,
                 acao=acao, resultado=resultado, responsavel=responsavel, detalhe=detalhe)
    _gravar(pd.concat([df, pd.DataFrame([linha])], ignore_index=True), ARQ_HISTORICO)


# ------------------------------------------------------------------ fila de inativação
def ler_inativacao() -> pd.DataFrame:
    return _ler(ARQ_INATIVACAO, COLS_INAT)


def adicionar_inativacao(chamado, cpf, nome_informado, cnpj_solicitante, solicitante, observacoes=""):
    df = ler_inativacao()
    linha = dict(item=uuid.uuid4().hex[:8], chamado=str(chamado), recebido_em=agora(), cpf=cpf,
                 nome_informado=nome_informado, cnpj_solicitante=cnpj_solicitante, solicitante=solicitante,
                 status="Aguardando conferência", executado_em="", observacoes=observacoes)
    _gravar(pd.concat([df, pd.DataFrame([linha])], ignore_index=True), ARQ_INATIVACAO)


def atualizar_inativacao(item, **campos):
    df = ler_inativacao()
    for k, val in campos.items():
        df.loc[df["item"] == item, k] = str(val)
    _gravar(df, ARQ_INATIVACAO)


def remover_inativacao(itens: list[str]):
    df = ler_inativacao()
    _gravar(df[~df["item"].isin(itens)], ARQ_INATIVACAO)


# ------------------------------------------------------------------ chamados assumidos (varredura da SULTS)
ARQ_ASSUMIDOS = config.DADOS / "chamados_assumidos.csv"
COLS_ASSUMIDOS = ["chamado", "estado", "cpf", "nome", "cnpj", "texto", "detalhe", "lido_em"]


def ler_assumidos() -> pd.DataFrame:
    return _ler(ARQ_ASSUMIDOS, COLS_ASSUMIDOS)


def gravar_assumidos(linhas: list[dict]):
    """Substitui o retrato anterior pela varredura mais recente."""
    momento = agora()
    df = pd.DataFrame([{c: str(l.get(c, "") or "") for c in COLS_ASSUMIDOS} | {"lido_em": momento} for l in linhas],
                      columns=COLS_ASSUMIDOS)
    _gravar(df, ARQ_ASSUMIDOS)


def inativacao_existente(chamado: str, cpf: str) -> bool:
    df = ler_inativacao()
    return bool(((df["chamado"] == str(chamado)) & (df["cpf"] == cpf) &
                 ~df["status"].isin(["Devolvido ao solicitante"])).any())


# ------------------------------------------------------------------ regras cargo → visão
def ler_regras() -> pd.DataFrame:
    if not ARQ_REGRAS.exists():
        _gravar(pd.DataFrame([(*r, "") for r in REGRAS_PADRAO], columns=COLS_REGRAS), ARQ_REGRAS)
    return _ler(ARQ_REGRAS, COLS_REGRAS)


def gravar_regras(df: pd.DataFrame):
    df = df.fillna("")
    _gravar(df[df["cargo"].astype(str).str.strip() != ""][COLS_REGRAS], ARQ_REGRAS)
