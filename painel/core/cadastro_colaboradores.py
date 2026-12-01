"""Cadastro REAL de colaboradores na SULTS (API v2, módulo Empresas) a partir das planilhas.

Quem cadastra é o robô (cadastro_colaboradores.py, com o .env dele): o token não passa pelo painel. O painel
transforma as linhas da planilha em um CSV temporário (apagado em seguida) e mostra o resultado.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pandas as pd

import config
from core import robo_inativacao as robo
from core import validacao as v

SCRIPT = "cadastro_colaboradores.py"
ARQ_CRIADOS = config.AGENTE_INATIVACAO_DIR / "historico" / "colaboradores_criados.csv"
ARQ_CARGOS = config.AGENTE_INATIVACAO_DIR / "cargos_sults.csv"
CAMPOS = ["id_pedido", "nome", "cpf", "celular", "email", "cnpj", "unidade_id", "cargo", "job_title_id", "tipo",
          "login"]
SITUACOES = {
    "criado": ("✅", "Cadastrado na SULTS"),
    "ja_criado": ("🔁", "Já cadastrado antes"),
    "teste": ("🧪", "Teste OK (nada criado)"),
    "invalido": ("✏️", "Dados a corrigir"),
    "incerto": ("⚠️", "Sem resposta da SULTS: conferir"),
    "erro": ("⛔", "Recusado pela SULTS"),
}


def disponivel() -> tuple[bool, str]:
    ok, info = robo.disponivel()
    if ok and not (config.AGENTE_INATIVACAO_DIR / SCRIPT).exists():
        return False, f"{SCRIPT} não encontrado no robô"
    if ok and not robo.config_robo()["api_ok"]:
        return False, robo.config_robo()["motivo"]
    return ok, info


def linha_do_cadastro(dados: dict, codigos_unidades: dict | None = None) -> dict:
    """dados do painel (os mesmos do criar_usuario) -> linha do CSV de entrada do robô.
    E-mail: só o corporativo (login@domínio), por decisão do projeto; o e-mail pessoal do Forms não vai à SULTS."""
    cnpj = v.so_digitos(dados.get("cnpj"))
    login = (dados.get("login") or "").strip().lower()
    return {"id_pedido": dados.get("id_pedido", ""), "nome": dados.get("nome", ""),
            "cpf": v.so_digitos(dados.get("cpf")), "celular": v.so_digitos(dados.get("telefone")),
            "email": f"{login}@{config.DOMINIO_EMAIL}" if login else "", "cnpj": cnpj,
            "unidade_id": dados.get("unidade_id") or (codigos_unidades or {}).get(cnpj, ""),
            "cargo": dados.get("cargo", ""),
            "job_title_id": dados.get("job_title_id", ""), "tipo": dados.get("qualificacao", ""),
            "login": dados.get("login", "")}


def cadastrar(lista_dados: list[dict], modo_teste: bool, ao_resultado=None,
              codigos_unidades: dict | None = None) -> tuple[list[str], list[dict], dict]:
    """Cadastra (ou só valida, no Teste) as pessoas. Devolve (log, resultados, fim).
    codigos_unidades: {CNPJ: companyId} da Base SULTS (fontes.codigos_unidades)."""
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linha_do_cadastro(d, codigos_unidades) for d in lista_dados)
        entrada = f.name
    try:
        eventos = robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "cadastrar", entrada], modo_teste,
                                 travar=False, tempo_maximo=900)
        return robo.acompanhar(eventos, lambda _l: None, ao_resultado)
    finally:
        Path(entrada).unlink(missing_ok=True)  # o CSV tem CPFs: não fica no disco


def sincronizar() -> dict:
    """Atualiza no robô unidades_sults.csv (CNPJ -> companyId) e cargos_sults.csv pela API."""
    _log, res, fim = robo.acompanhar(
        robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "sincronizar"], True, travar=False, tempo_maximo=600),
        lambda _l: None)
    return res[-1] if res else {"ok": False, "motivo": fim.get("mensagem", "sem resposta do robô")}


def ler_cargos() -> pd.DataFrame:
    if not ARQ_CARGOS.exists():
        return pd.DataFrame(columns=["id", "nome", "ativo"])
    return pd.read_csv(ARQ_CARGOS, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")


def ler_criados() -> pd.DataFrame:
    if not ARQ_CRIADOS.exists():
        return pd.DataFrame(columns=["cpf", "colaborador_id", "situacao"])
    return pd.read_csv(ARQ_CRIADOS, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
