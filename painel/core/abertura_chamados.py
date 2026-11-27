"""Abertura de chamados "Solicitação de Criação de Usuário" na SULTS a partir da planilha de controle.

Quem cria o chamado é o robô (abertura_chamados.py, com o .venv e o .env dele): o token da API nunca passa
pelo painel. O painel escolhe os pedidos, gera um CSV temporário (apagado em seguida) e mostra o resultado.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pandas as pd

import config
from core import regras, robo_inativacao as robo
from core import validacao as v

SCRIPT = "abertura_chamados.py"
ARQ_ABERTOS = config.AGENTE_INATIVACAO_DIR / "historico" / "chamados_abertos.csv"
CAMPOS = ["id_pedido", "nome", "cpf", "telefone", "cargo", "cnpj", "diretor", "visao"]
DIRECOES = {
    "ADMIN_TO_ADMIN": "Interno (TI abre em nome do robô)",
    "COMPANY_TO_ADMIN": "Da loja para a TI (em nome da unidade)",
    "ADMIN_TO_COMPANY": "Da TI para a loja",
}
SITUACOES = {
    "aberto": ("✅", "Chamado aberto"),
    "ja_aberto": ("🔁", "Já tinha chamado"),
    "teste": ("🧪", "Teste OK (nada criado)"),
    "invalido": ("✏️", "Dados a corrigir"),
    "incerto": ("⚠️", "Sem resposta da SULTS: conferir"),
    "erro": ("⛔", "Recusado pela SULTS"),
}


def disponivel() -> tuple[bool, str]:
    ok, info = robo.disponivel()
    if ok and not (config.AGENTE_INATIVACAO_DIR / SCRIPT).exists():
        return False, f"{SCRIPT} não encontrado no robô ({config.AGENTE_INATIVACAO_DIR})"
    return ok, info


def configuracao() -> dict:
    """Parâmetros CRIACAO_* do .env do robô (para mostrar na tela; o token não sai do robô)."""
    valores = robo.ler_env_robo()
    return {
        "direcao": (valores.get("CRIACAO_DIRECAO") or "ADMIN_TO_ADMIN").upper(),
        "assunto": valores.get("CRIACAO_CATEGORIA_ID") or "9",
        "departamento": valores.get("CRIACAO_DEPARTAMENTO_ID") or "16",
        "responsavel": valores.get("CRIACAO_RESPONSAVEL_ID") or "",
        "prazo_horas": valores.get("CRIACAO_PRAZO_HORAS") or "",
    }


def linhas_para_robo(pedidos: pd.DataFrame, regras_cargo: pd.DataFrame) -> list[dict]:
    """Pedidos enriquecidos (regras.enriquecer_pedidos) -> linhas do CSV de entrada do robô."""
    linhas = []
    for _, r in pedidos.iterrows():
        visao, _q = regras.visao_do_cargo(r["cargo"], regras_cargo)
        linhas.append({"id_pedido": r["id"], "nome": v.normalizar_nome(r["nome"]), "cpf": r["cpf_d"],
                       "telefone": v.so_digitos(r["telefone"]), "cargo": r["cargo"], "cnpj": r["cnpj_d"],
                       "diretor": r.get("diretor", ""), "visao": visao})
    return linhas


def abrir(linhas: list[dict], modo_teste: bool, ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """Abre os chamados (ou só simula, no Teste). Devolve (log, resultados, fim)."""
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)
        entrada = f.name
    try:
        eventos = robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "abrir", entrada], modo_teste,
                                 travar=False, tempo_maximo=600)
        return robo.acompanhar(eventos, lambda _l: None, ao_resultado)
    finally:
        Path(entrada).unlink(missing_ok=True)  # o CSV tem CPFs: não fica no disco


def aprender_unidades() -> dict:
    """Atualiza unidades_sults.csv do robô (CNPJ -> unidade da SULTS), lendo chamados antigos das lojas."""
    _log, res, fim = robo.acompanhar(
        robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "aprender-unidades"], True, travar=False,
                       tempo_maximo=900), lambda _l: None)
    return (res[-1] if res else {"ok": False, "motivo": fim.get("mensagem", "sem resposta do robô")})


def ler_abertos() -> pd.DataFrame:
    """Último registro de cada pedido em historico/chamados_abertos.csv do robô."""
    if not ARQ_ABERTOS.exists():
        return pd.DataFrame(columns=["id_pedido", "chamado", "situacao", "data"])
    df = pd.read_csv(ARQ_ABERTOS, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return df.drop_duplicates("id_pedido", keep="last").reset_index(drop=True)


def chamado_por_pedido() -> dict:
    """{id_pedido: nº do chamado} dos pedidos com chamado aberto na SULTS."""
    df = ler_abertos()
    df = df[df["situacao"] == "aberto"]
    return dict(zip(df["id_pedido"], df["chamado"]))
