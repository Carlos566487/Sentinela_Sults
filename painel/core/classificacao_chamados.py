# -*- coding: utf-8 -*-
"""Classificação dos chamados da SULTS (lista crua da API v2 -> visão para o operador).

Sem dependências externas: roda tanto no Python do painel quanto no do robô.

    classificar_chamados(chamados, usuario_id="57", departamento="Tecnologia")

Cada chamado recebe:
  - situacao : "nao_assumido" (sem responsável = Fila) | "recebido" (assumido pelo usuário do robô)
               | "outro_responsavel" (assumido por outra pessoa)
  - assunto  : um dos ASSUNTOS do departamento (print de 27/11/2026) ou "Outros assuntos"
"""
from __future__ import annotations

import re
import unicodedata
from collections import OrderedDict

# Assuntos do departamento Tecnologia, na ordem da SULTS
ASSUNTOS = [
    "Alteração de dados cadastrais",
    "Criação de Acessos Via Planilha",
    "Criação de Usuário",
    "Dataweb",
    "Inativação de Usuário",
    "Solicitação de Acesso – Plataforma de vendas: ABcomex",
    "Suporte e Dúvidas – Plataforma Sults",
]
OUTROS = "Outros assuntos"

SITUACOES = OrderedDict([
    ("nao_assumido", "Não assumido"),
    ("recebido", "Recebido"),
    ("outro_responsavel", "Com outro responsável"),
])

STATUS_ABERTOS = ("NEW", "IN_PROGRESS", "AWAITING_ASSIGNEE", "AWAITING_REQUESTER")
STATUS_PT = {
    "NEW": "Novo", "IN_PROGRESS": "Em andamento", "AWAITING_ASSIGNEE": "Aguardando responsável",
    "AWAITING_REQUESTER": "Aguardando solicitante", "RESOLVED": "Resolvido", "CLOSED": "Concluído",
}


def _chave(texto: str) -> str:
    """Minúsculas, sem acento, sem pontuação e sem o prefixo 'Solicitação de' (para comparar assuntos)."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    t = re.sub(r"^(solicitacao\s+)+", "", t)          # "Solicitação: Solicitação de ..." -> "de ..."
    t = re.sub(r"^de\s+", "", t)
    return t


_CHAVES = {_chave(a): a for a in ASSUNTOS}


def assunto_do_chamado(chamado: dict) -> tuple[str, str]:
    """(grupo do print, nome do assunto na SULTS). O grupo é decidido pelo assunto (category.name);
    sem assunto, tenta pelo título ("Solicitação: ...")."""
    nome = ((chamado.get("category") or {}).get("name") or "").strip()
    for texto in (nome, chamado.get("subject") or ""):
        chave = _chave(texto)
        if chave in _CHAVES:
            return _CHAVES[chave], nome or texto.strip()
    return OUTROS, nome or (chamado.get("subject") or "").strip() or "(sem assunto)"


def situacao_do_chamado(chamado: dict, usuario_id) -> str:
    responsavel = str((chamado.get("assigneeUser") or {}).get("id") or "")
    if not responsavel:
        return "nao_assumido"
    return "recebido" if responsavel == str(usuario_id) else "outro_responsavel"


def classificar_chamados(chamados: list[dict], usuario_id, departamento: str | None = "Tecnologia",
                         status: tuple[str, ...] = STATUS_ABERTOS) -> dict:
    """Classifica os chamados por situação (não assumido / recebido / outro responsável) e por assunto.

    departamento: nome do departamento de entrada (inboundDepartment.name); None = todos.
    status: só os chamados nesses status (padrão: abertos).
    Devolve {"totais": {...}, "por_assunto": [...], "chamados": [...]}.
    """
    dep_chave = _chave(departamento) if departamento else None
    linhas = []
    for c in chamados or []:
        if status and c.get("status") not in status:
            continue
        dep = (c.get("inboundDepartment") or {}).get("name") or ""
        if dep_chave and _chave(dep) != dep_chave:
            continue
        grupo, nome_assunto = assunto_do_chamado(c)
        situacao = situacao_do_chamado(c, usuario_id)
        linhas.append({
            "chamado": str(c.get("id") or ""),
            "titulo": re.sub(r"\s+", " ", c.get("subject") or "").strip(),
            "assunto": grupo,
            "assunto_sults": nome_assunto,
            "situacao": situacao,
            "situacao_texto": SITUACOES[situacao],
            "status": c.get("status") or "",
            "status_texto": STATUS_PT.get(c.get("status") or "", c.get("status") or ""),
            "responsavel": (c.get("assigneeUser") or {}).get("name") or "",
            "solicitante": (c.get("requesterUser") or {}).get("name") or "",
            "unidade": (c.get("company") or {}).get("name") or "",
            "departamento": dep,
            "aberto_em": c.get("openedAt") or "",
            "prazo": c.get("dueDate") or "",
            "atualizado_em": c.get("lastUpdatedAt") or "",
        })
    linhas.sort(key=lambda l: l["aberto_em"])

    por_assunto = OrderedDict((a, {"assunto": a, "total": 0, **{s: 0 for s in SITUACOES}, "chamados": []})
                              for a in ASSUNTOS + [OUTROS])
    for l in linhas:
        g = por_assunto[l["assunto"]]
        g["total"] += 1
        g[l["situacao"]] += 1
        g["chamados"].append(l["chamado"])
    if not por_assunto[OUTROS]["total"]:
        por_assunto.pop(OUTROS)

    totais = {"total": len(linhas), **{s: sum(1 for l in linhas if l["situacao"] == s) for s in SITUACOES}}
    return {"departamento": departamento or "Todos", "totais": totais,
            "por_assunto": list(por_assunto.values()), "chamados": linhas}
