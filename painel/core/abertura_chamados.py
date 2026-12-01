"""Chamados "Solicitação de Criação de Usuário" na SULTS: um por colaborador (Planilha 1 e Planilha 2).

Quem fala com a SULTS é o robô (abertura_chamados.py, com o .venv e o .env dele): o token da API nunca passa
pelo painel. O painel escolhe os pedidos, gera um CSV temporário (apagado em seguida) e mostra o resultado.
  - abrir():           abre o chamado do colaborador (antes do cadastro);
  - encerrar():        conclui o chamado depois do cadastro e, na Planilha 2, informa o diretor no chamado dele
                       (nome, login e senha provisória: a senha só existe no CSV temporário e na interação);
  - concluir_origem(): resumo final + conclusão do chamado do diretor.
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
ARQ_ORIGEM = config.AGENTE_INATIVACAO_DIR / "historico" / "chamados_origem.csv"
CAMPOS = ["id_pedido", "nome", "cpf", "telefone", "cargo", "cnpj", "diretor", "visao"]
CAMPOS_ENCERRAR = ["id_pedido", "chamado", "nome", "cpf", "login", "email", "senha", "operador",
                   "sem_chamado", "informar_diretor"]
ARQ_CAIXAS = config.AGENTE_INATIVACAO_DIR / "historico" / "caixas_email.csv"  # caixas criadas pelo robô (sem senha)
CAMPOS_RESUMO = ["chamado_origem", "linha", "nome", "resultado", "login", "chamado"]
CAMPOS_EMAIL = ["id_pedido", "nome", "login", "senha"]
ARQ_LOGINS_EMAIL = config.AGENTE_INATIVACAO_DIR / "caixas_email_logins.csv"  # logins já usados no cPanel
DIRECOES = {
    "ADMIN_TO_ADMIN": "Interno (TI abre em nome do robô)",
    "COMPANY_TO_ADMIN": "Da loja para a TI",
    "ADMIN_TO_COMPANY": "Da TI para a loja",
}
SITUACOES = {
    "aberto": ("✅", "Chamado aberto"),
    "ja_aberto": ("🔁", "Já tinha chamado"),
    "teste": ("🧪", "Teste OK (nada criado)"),
    "invalido": ("✏️", "Dados a corrigir"),
    "incerto": ("⚠️", "Sem resposta da SULTS: conferir"),
    "erro": ("⛔", "Recusado pela SULTS"),
    "concluido": ("✅", "Chamado concluído"),
    "ja_concluido": ("🔁", "Já estava concluído"),
    "criada": ("✅", "E-mail criado"),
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
        "direcao": (valores.get("CRIACAO_DIRECAO") or "COMPANY_TO_ADMIN").upper(),  # mesmo padrão do robô
        "planilha_solicitante": valores.get("CRIACAO_PLANILHA_SOLICITANTE_ID", "428"),
        "planilha_unidade": valores.get("CRIACAO_PLANILHA_UNIDADE_ID", "1080"),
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


def _rodar(acao: str, campos: list[str], linhas: list[dict], modo_teste: bool, ao_resultado=None):
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)
        entrada = f.name
    try:
        eventos = robo._executar([str(config.AGENTE_PYTHON), SCRIPT, acao, entrada], modo_teste,
                                 travar=False, tempo_maximo=600)
        return robo.acompanhar(eventos, lambda _l: None, ao_resultado)
    finally:
        Path(entrada).unlink(missing_ok=True)  # o CSV tem CPFs (e senhas, no encerrar): não fica no disco


def abrir(linhas: list[dict], modo_teste: bool, ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """Abre os chamados (ou só simula, no Teste). Devolve (log, resultados, fim)."""
    return _rodar("abrir", CAMPOS, linhas, modo_teste, ao_resultado)


def encerrar(linhas: list[dict], modo_teste: bool, ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """Conclui o chamado de cada colaborador cadastrado (e informa o diretor, na Planilha 2)."""
    return _rodar("encerrar", CAMPOS_ENCERRAR, linhas, modo_teste, ao_resultado)


def criar_emails(linhas: list[dict], modo_teste: bool, ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """E-mails avulsos no cPanel (fora das planilhas). A senha só existe no CSV temporário (apagado em seguida)."""
    return _rodar("criar-emails", CAMPOS_EMAIL, linhas, modo_teste, ao_resultado)


def concluir_origem(linhas: list[dict], modo_teste: bool) -> dict:
    """Resumo + conclusão do chamado do diretor. Devolve o resultado do robô ({situacao, detalhe, previa?})."""
    _log, res, fim = _rodar("concluir-origem", CAMPOS_RESUMO, linhas, modo_teste)
    return (next((r for r in res if r.get("situacao")), None)
            or {"situacao": "erro", "detalhe": (res[-1].get("motivo") if res else "") or fim.get("mensagem", "")})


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
    """{id_pedido: nº do chamado} dos pedidos com chamado na SULTS (aberto ou já concluído)."""
    df = ler_abertos()
    df = df[df["situacao"].isin(["aberto", "concluido"])]
    return dict(zip(df["id_pedido"], df["chamado"]))


def email_configurado() -> bool:
    """True se o .env do robô tem o cPanel dos colaboradores (CPANEL_FRANQUIAS_*). O token não sai do robô."""
    valores = robo.ler_env_robo()
    return all((valores.get(k) or "").strip() for k in
               ("CPANEL_FRANQUIAS_URL", "CPANEL_FRANQUIAS_USUARIO", "CPANEL_FRANQUIAS_TOKEN"))


def logins_email() -> set:
    """Logins (antes do @) das caixas que já existem no cPanel, da última consulta do robô."""
    if not ARQ_LOGINS_EMAIL.exists():
        return set()
    df = pd.read_csv(ARQ_LOGINS_EMAIL, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return set(df["login"].str.lower()) if "login" in df.columns else set()


def atualizar_caixas() -> dict:
    """Pede ao robô a lista de caixas do cPanel (só leitura). Devolve {ok, caixas | motivo}."""
    _log, res, fim = robo.acompanhar(
        robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "listar-caixas"], True, travar=False, tempo_maximo=300),
        lambda _l: None)
    return res[-1] if res else {"ok": False, "motivo": fim.get("mensagem", "sem resposta do robô")}


def chamados_concluidos() -> set:
    """ids dos pedidos cujo chamado de cadastro já foi concluído."""
    df = ler_abertos()
    return set(df.loc[df["situacao"] == "concluido", "id_pedido"])


def caixas_criadas() -> dict:
    """{id do pedido: login} das caixas de e-mail que o robô já criou (para repetir a conclusão com o mesmo login)."""
    if not ARQ_CAIXAS.exists():
        return {}
    df = pd.read_csv(ARQ_CAIXAS, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if not {"id_pedido", "email", "situacao"} <= set(df.columns):
        return {}
    df = df[df["situacao"] == "criada"]
    return {i: e.split("@")[0].lower() for i, e in zip(df["id_pedido"], df["email"])}


def diretores_informados() -> set:
    """ids das linhas da Planilha 2 já informadas no chamado do diretor."""
    if not ARQ_ORIGEM.exists():
        return set()
    df = pd.read_csv(ARQ_ORIGEM, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return set(df.loc[df["situacao"] == "informado", "id_pedido"])
