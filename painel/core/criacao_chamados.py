"""Atendimento dos chamados "Solicitação de Criação de Usuário" (robo/criacao_usuario.py) e extração da Base SULTS
pela API v1 (robo/base_sults.py).

Regras (decisões de 04/12/2026):
  - CPF (ou outro dado do formulário) inválido: devolver ao solicitante, como na inativação.
  - CPF fora da Base SULTS: NOVO -> cadastrar pessoa e login pela tela, criar o e-mail no cPanel com a MESMA senha,
    responder no chamado (resposta pública com usuário, e-mail e senha) e encerrar.
  - CPF na Base SULTS: JÁ CADASTRADO -> nova senha (a mesma) na SULTS (prints 7_A a 7_F) e no e-mail; cria a caixa
    se não houver; responde e encerra. Pessoa inativa: reativada antes (print 7_G). Outra loja: a troca do vínculo
    aguarda prints e o robô para sem alterar nada.
  - Senha provisória: DF@<ano># + 5 letras do primeiro nome (planilha_diretor.gerar_senha), igual nos dois sistemas.
"""
from __future__ import annotations

import csv
import importlib.util
import tempfile
from functools import lru_cache
from pathlib import Path

import pandas as pd

import config
from core import planilha_diretor as p2
from core import regras
from core import robo_inativacao as robo
from core import validacao as v

SCRIPT = "criacao_usuario.py"
SCRIPT_BASE = "base_sults.py"
CAMPOS_ATENDER = ["chamado", "onde", "nome", "cpf", "celular", "cnpj", "unidade", "cargo", "visao", "qualificacao",
                  "login", "senha", "diretor", "caminho", "mesma_loja", "mensagem"]
# visão pedida no formulário do chamado -> visão de acesso na SULTS (chave sem acento e em minúsculas)
VISOES_FORMULARIO = {"modulo universidade diniz": config.VISAO_PADRAO}

NOVO, JA_CADASTRADO, DEVOLVER, CONFERIR, AGUARDANDO, OUTRO = (
    "Novo", "Já cadastrado", "Devolver ao solicitante", "Conferir", "Aguardando solicitante", "Com outro responsável")


# ---------------------------------------------------------------------------- robô
def _rodar(args: list[str], modo_teste: bool = True, tempo: int = 300, operador: str = "") -> tuple[dict, list, int]:
    log, res, fim = robo.acompanhar(
        robo._executar([str(config.AGENTE_PYTHON), *args], modo_teste, travar=False, tempo_maximo=tempo,
                       operador=operador), lambda _l: None)
    return (res[-1] if res else {}), log, fim.get("codigo", 1)


def _motivo(log: list[str], codigo: int) -> str:
    ultima = next((l for l in reversed(log) if "Error" in l or "ERRO" in l.upper()), "")
    return ultima[-200:] or f"o robô terminou com o código {codigo}"


def listar() -> dict:
    """{ok, motivo, chamados:[...], robo_id} lidos pela API (sem navegador)."""
    res, log, codigo = _rodar([SCRIPT, "listar"])
    return res or {"ok": False, "motivo": _motivo(log, codigo), "chamados": []}


def devolver(chamado: str, mensagem: str, modo_teste: bool, operador: str = "") -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(mensagem)
        arq = f.name
    try:
        res, log, codigo = _rodar([SCRIPT, "devolver", str(chamado), arq], modo_teste, 120, operador)
    finally:
        Path(arq).unlink(missing_ok=True)
    return res or {"ok": False, "motivo": _motivo(log, codigo)}


def atender(itens: list[dict], modo_teste: bool, operador: str = "", ao_resultado=None):
    """Caminho NOVO pela tela + cPanel + resposta. O CSV tem CPF e senha: apagado no fim. (log, resultados, fim)."""
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_ATENDER, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(itens)
        entrada = f.name
    try:
        eventos = robo._executar([str(config.AGENTE_PYTHON), SCRIPT, "atender", entrada], modo_teste,
                                 descricao="criação de usuário (chamados)", operador=operador, tempo_maximo=3600)
        return robo.acompanhar(eventos, lambda _l: None, ao_resultado)
    finally:
        Path(entrada).unlink(missing_ok=True)


def exportar_base() -> dict:
    """Extrai a Base SULTS pela API v1 (token v1 no .env do robô). {ok, motivo | arquivo, pessoas, diretores...}."""
    res, log, codigo = _rodar([SCRIPT_BASE, "exportar", str(config.BASE_SULTS_DIR)], True, 900)
    return res or {"ok": False, "motivo": _motivo(log, codigo)}


def token_v1_configurado() -> bool:
    return bool((robo.ler_env_robo().get("SULTS_API_TOKEN_V1") or "").strip())


# ---------------------------------------------------------------------------- mensagem de liberação (WhatsApp)
@lru_cache(maxsize=1)
def _modelo():
    """robo/mensagem_acesso.py, carregado pelo arquivo (o mesmo texto que o robô publica no chamado)."""
    arq = config.AGENTE_INATIVACAO_DIR / "mensagem_acesso.py"
    spec = importlib.util.spec_from_file_location("mensagem_acesso", arq)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def whatsapp_configurado() -> bool:
    try:
        return bool(_modelo().configuracao(robo.ler_env_robo())["TELEFONE"])  # o atendente é opcional
    except (OSError, ImportError, AttributeError):
        return False


def texto_whatsapp(a: dict, r: dict) -> tuple[str, str]:
    """(mensagem, aviso) do padrão "mensagem-de-fechamento-de-chamado" com a mesma senha no e-mail e na SULTS."""
    login = r.get("login") or a.get("login")
    email = r.get("email") or (f"{login}@{config.DOMINIO_EMAIL}" if login else "")
    return _modelo().gerar(v.normalizar_nome(a.get("nome")), email, a.get("senha"), login, a.get("senha"),
                           robo.ler_env_robo())


# ---------------------------------------------------------------------------- análise (sem tocar na SULTS)
def visao_pedida(texto: str) -> str:
    return VISOES_FORMULARIO.get(v.sem_acento(str(texto or "")).strip().lower(), "")


def problemas_do_formulario(c: dict) -> list[str]:
    erros = []
    if not v.cpf_valido(c.get("cpf")):
        erros.append("CPF do colaborador inválido")
    if len(v.normalizar_nome(c.get("nome")).split()) < 2:
        erros.append("nome completo do colaborador ausente")
    if not v.cnpj_valido(c.get("cnpj")):
        erros.append("CNPJ da loja inválido")
    if len(v.so_digitos(c.get("telefone"))) not in (10, 11):
        erros.append("telefone de contato inválido (DDD + número)")
    return erros


def mensagem_correcao(nome: str, erros: list[str]) -> str:
    primeiro = (v.normalizar_nome(nome).split() or [""])[0].capitalize()
    quem = f" de {primeiro}" if primeiro else ""
    return (f"Olá! Não conseguimos criar o acesso{quem} ao SULTS porque: {'; '.join(erros)}.\n"
            "Por favor, responda este chamado com o dado correto (o CPF com os 11 números). "
            "Assim que recebermos a resposta, o atendimento continua.")


def analisar(chamados: list[dict], base: pd.DataFrame, regras_cargo: pd.DataFrame, ocupados: set[str],
             caixas: set[str]) -> list[dict]:
    """Decide o caminho de cada chamado e prepara login, senha, visão e qualificação do caminho NOVO.
    `ocupados` = logins da Base + caixas do cPanel (é alterado: os logins propostos ficam reservados)."""
    por_cpf = {}
    for _, l in base[base["cpf"] != ""].iterrows():
        por_cpf.setdefault(l["cpf"], []).append(l)
    vistos, saida = {}, []
    for c in chamados:
        cpf = v.normalizar_cpf(c.get("cpf"))
        a = dict(c) | {"cpf": cpf, "visao_pedida": c.get("visao", ""), "caminho": NOVO, "observacao": "", "login": "", "senha": "", "visao": "",
                       "qualificacao": "", "login_base": "", "lojas_base": "", "mesma_loja": None, "tem_caixa": None,
                       "erros": []}
        if c.get("leitura", "ok") != "ok":
            a |= {"caminho": CONFERIR, "observacao": c["leitura"]}
        elif c.get("onde") == "outro":
            a |= {"caminho": OUTRO, "observacao": f"assumido por {c.get('responsavel') or 'outra pessoa'}"}
        elif c.get("status") == "AWAITING_REQUESTER":
            a |= {"caminho": AGUARDANDO, "observacao": "devolvido ao solicitante; volta quando ele responder"}
        elif erros := problemas_do_formulario(c):
            a |= {"caminho": DEVOLVER, "erros": erros, "observacao": "; ".join(erros),
                  "mensagem": mensagem_correcao(c.get("nome", ""), erros)}
        elif cpf in vistos:
            a |= {"caminho": CONFERIR, "observacao": f"CPF repetido: também no chamado #{vistos[cpf]}"}
        elif cpf in por_cpf:
            linhas = por_cpf[cpf]
            login = next((str(l["login"]) for l in linhas if l["login"]), "")
            lojas = sorted({l["cnpj"] for l in linhas if l["cnpj"]})
            mesma = v.so_digitos(c.get("cnpj")) in lojas
            tem_caixa = bool(login) and login in caixas
            if mesma:
                obs = "nova senha na SULTS e no e-mail (a mesma)" + ("" if tem_caixa else "; criar a caixa de e-mail")
            else:
                obs = "em outra loja: a troca do vínculo aguarda o mapeamento da tela (prints)"
            a |= {"caminho": JA_CADASTRADO, "login_base": login, "lojas_base": ", ".join(lojas), "mesma_loja": mesma,
                  "tem_caixa": tem_caixa, "login": login, "senha": p2.gerar_senha(c.get("nome", "")),
                  "observacao": obs}
        else:
            visao = visao_pedida(c.get("visao"))
            _visao_cargo, qualif = regras.visao_do_cargo(c.get("cargo", ""), regras_cargo)
            login, _ = v.sugerir_login(c.get("nome", ""), ocupados)
            if not visao:
                a |= {"caminho": CONFERIR, "observacao": f"visão pedida '{c.get('visao')}' sem correspondência na "
                                                          "SULTS (VISOES_FORMULARIO em core/criacao_chamados.py)"}
            elif not login:
                a |= {"caminho": CONFERIR, "observacao": "não foi possível sugerir um login pelo nome"}
            else:
                ocupados.add(login)
                a |= {"login": login, "senha": p2.gerar_senha(c.get("nome", "")), "visao": visao,
                      "qualificacao": qualif or "Funcionário",
                      "observacao": "cadastrar na SULTS pela tela, criar o e-mail e responder no chamado"}
        if cpf and a["caminho"] not in (CONFERIR,):
            vistos.setdefault(cpf, c.get("chamado"))
        saida.append(a)
    return saida


def item_para_robo(a: dict, mensagem: str = "padrao") -> dict:
    return {"chamado": a["chamado"], "onde": a.get("onde", ""), "nome": v.normalizar_nome(a.get("nome")),
            "cpf": a["cpf"], "celular": v.so_digitos(a.get("telefone")), "cnpj": v.so_digitos(a.get("cnpj")),
            "unidade": "", "cargo": a.get("cargo", ""), "visao": a["visao"], "qualificacao": a["qualificacao"],
            "login": a["login"], "senha": a["senha"], "diretor": a.get("diretor", ""),
            "caminho": "existente" if a["caminho"] == JA_CADASTRADO else "novo",
            "mesma_loja": "1" if a.get("mesma_loja") else "0", "mensagem": mensagem}


def registro_planilha(a: dict, r: dict, operador: str) -> dict:
    """Linha da planilha única de cadastros (Cadastros_SULTS.xlsx) para um chamado concluído."""
    return {"Pedido": f"SC{a['chamado']}", "Origem": "Chamado SULTS", "Referência": f"Chamado {a['chamado']}",
            "Chamado do colaborador": a["chamado"], "Nome": v.normalizar_nome(a.get("nome")),
            "CPF": v.formatar_cpf(a["cpf"]), "Celular": v.formatar_telefone(a.get("telefone")),
            "CNPJ da loja": v.formatar_cnpj(a.get("cnpj")), "Unidade": a.get("unidade_solicitante", ""),
            "Cargo": a.get("cargo", ""), "Login SULTS": r.get("login") or a["login"], "E-mail corporativo": r.get("email", ""),
            "Senha provisória": a["senha"],
            "E-mail no cPanel": "Nova senha (já cadastrado)" if a["caminho"] == JA_CADASTRADO and a.get("tem_caixa")
            else "Criado pelo sistema", "Operador": operador}
