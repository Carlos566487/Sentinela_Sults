"""Cadastro de colaboradores PELA TELA da SULTS (robô no Edge: robo/cadastro_tela.py). Mapeado em 29/11/2026.

Quem abre o navegador e entra na SULTS é o robô (com SULTS_USUARIO/SULTS_SENHA do .env dele). O painel gera um CSV
temporário com as linhas escolhidas (tem CPF e senha provisória: é apagado em seguida) e mostra o resultado.
Os dados vêm da fila (planilhas): nome, CPF, telefone, CNPJ da loja, cargo, visão/qualificação das regras de
cargo, login e senha provisória.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import config
from core import robo_inativacao as robo
from core import validacao as v

SCRIPT = "cadastro_tela.py"
CAMPOS = ["id_pedido", "nome", "cpf", "celular", "email", "cnpj", "unidade", "cargo", "visao", "login", "senha",
          "qualificacao"]
SITUACOES = {
    "criado": ("✅", "Pessoa e login criados pela tela"),
    "ja_existe": ("🔁", "Já existe na SULTS"),
    "teste": ("🧪", "Teste OK (nada salvo)"),
    "invalido": ("✏️", "Dados a corrigir"),
    "nao_mapeado": ("🗺️", "Tela ainda em mapeamento"),
    "erro": ("⛔", "Erro na tela da SULTS"),
}


def disponivel() -> tuple[bool, str]:
    ok, info = robo.disponivel()
    if not ok:
        return ok, info
    if not (config.AGENTE_INATIVACAO_DIR / SCRIPT).exists():
        return False, f"{SCRIPT} não encontrado no robô"
    valores = robo.ler_env_robo()
    if not (valores.get("SULTS_USUARIO") and valores.get("SULTS_SENHA")):
        return False, "preencha SULTS_USUARIO e SULTS_SENHA no .env do robô"
    if (valores.get("HEADLESS") or "false").strip().lower() == "true":
        return False, "a SULTS não aceita navegador sem janela: use HEADLESS=false no .env do robô"
    return True, info


def linha(dados: dict) -> dict:
    login = (dados.get("login") or "").strip().lower()
    return {"id_pedido": dados.get("id_pedido", ""), "nome": dados.get("nome", ""),
            "cpf": v.so_digitos(dados.get("cpf")), "celular": v.so_digitos(dados.get("telefone")),
            "email": f"{login}@{config.DOMINIO_EMAIL}" if login else "", "cnpj": v.so_digitos(dados.get("cnpj")),
            "unidade": dados.get("unidade", ""), "cargo": dados.get("cargo", ""), "visao": dados.get("visao", ""),
            "login": login, "senha": dados.get("senha", ""), "qualificacao": dados.get("qualificacao", "")}


def cadastrar(lista_dados: list[dict], modo_teste: bool, ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """Cadastra (ou só preenche sem salvar, no Teste) pela tela. Devolve (log, resultados, fim)."""
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linha(d) for d in lista_dados)
        entrada = f.name
    try:
        eventos = robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "cadastrar", entrada], modo_teste,
                                 travar=False, tempo_maximo=1800)
        return robo.acompanhar(eventos, lambda _l: None, ao_resultado)
    finally:
        Path(entrada).unlink(missing_ok=True)  # CPF e senha provisória: não ficam no disco
