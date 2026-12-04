# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Extração da Base SULTS (colaboradores e diretores) pela API v1, sem exportar à mão.

    ..\\.venv\\Scripts\\python base_sults.py exportar [pasta_destino]

Fontes (só leitura, token v1 em SULTS_API_TOKEN_V1 no .env):
  GET /v1/pessoas   pessoas ATIVAS com vínculo ativo em loja ativa (CPF, nome, lojas com cargo e qualificação,
                    e-mails e celulares). Pessoas inativas NÃO vêm: a conferência final é o "Verificar CPF" na tela.
  GET /v1/empresas  lojas (id -> CNPJ e nome), para preencher o CNPJ de cada vínculo.

Saída: <pasta>/Base_SULTS_<data_hora>_API.xlsx com as abas
  "Pessoas"    uma linha por pessoa e loja, nas colunas da exportação manual (o painel lê as duas do mesmo jeito);
  "Diretores"  as pessoas com qualificação de proprietário/diretor ou cargo de diretor/franqueado.
A v1 não traz Login nem Visão: são copiados da exportação manual mais recente (pelo CPF) quando existirem.

Garantias: o token nunca aparece em log, print ou exceção; nada é alterado na SULTS.
Saída para o painel: "@@RESULTADO {json}". Códigos: 0 ok, 1 erro, 2 token v1 ausente ou recusado.
"""
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent
MARCA = "@@RESULTADO "
URL_V1 = os.getenv("SULTS_API_URL_V1", "https://api.sults.com.br/v1").rstrip("/")
PASTA_PADRAO = Path(os.getenv("SULTS_BASE_DIR", BASE.parent / "painel" / "dados" / "base_sults"))
COLUNAS = ["Unidade ID", "Unidade", "CNPJ", "ID", "Nome", "CPF", "Telefones", "Email", "Qualificação", "Cargo",
           "Visão", "Login", "Dt. Cadastro", "Origem"]
_DIRETOR = re.compile(r"propriet|diretor|franquead|socio", re.I)


class TokenV1Ausente(Exception):
    pass


class TokenV1Recusado(Exception):
    pass


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False, default=str), flush=True)


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c))


def so_digitos(t) -> str:
    return re.sub(r"\D", "", str(t or ""))


class SultsV1:
    """Cliente mínimo e só de leitura da API v1 (token puro no Authorization, paginação start/limit ≤ 100)."""

    def __init__(self, token: str, url: str = URL_V1, sessao=None, intervalo: float = 0.4, dormir=time.sleep):
        if not token:
            raise TokenV1Ausente("preencha SULTS_API_TOKEN_V1 no .env do robô (token da API v1 da SULTS)")
        self.url = url.rstrip("/")
        self._sessao = sessao or requests.Session()
        self._sessao.headers.update({"Authorization": token, "Accept": "application/json"})
        self._intervalo, self._dormir = intervalo, dormir

    def __repr__(self) -> str:  # nunca mostra o token
        return f"SultsV1({self.url!r})"

    def _pagina(self, rota: str, start: int, params: dict) -> list:
        for espera in (0, 2, 5, 10):
            if espera:
                self._dormir(espera)
            try:
                r = self._sessao.get(f"{self.url}/{rota}", params={"start": start, "limit": 100} | params, timeout=60)
            except requests.RequestException as erro:
                ultimo = f"falha de rede ({type(erro).__name__})"
                continue
            if r.status_code in (401, 403):
                raise TokenV1Recusado(f"a API v1 recusou o token (HTTP {r.status_code}): confira SULTS_API_TOKEN_V1")
            if r.status_code == 429 or r.status_code >= 500:
                ultimo = f"HTTP {r.status_code}"
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"API v1 {rota}: HTTP {r.status_code}")
            dados = r.json()
            return dados if isinstance(dados, list) else (dados.get("data") or [])
        raise RuntimeError(f"API v1 {rota}: {ultimo} depois de 4 tentativas")

    def listar(self, rota: str, **params) -> list[dict]:
        saida, start = [], 0
        while True:
            pagina = self._pagina(rota, start, params)
            if not pagina:
                return saida
            saida.extend(pagina)
            if len(pagina) < 100:
                return saida
            start += 1
            self._dormir(self._intervalo)


def eh_diretor(qualificacao: str, cargo: str) -> bool:
    return bool(_DIRETOR.search(_sem_acento(f"{qualificacao} {cargo}")))


def montar_linhas(pessoas: list[dict], lojas: dict, anteriores: dict | None = None) -> list[dict]:
    """Uma linha por pessoa e loja, nas colunas da exportação manual. `lojas` = {id: {"cnpj", "nome"}};
    `anteriores` = {cpf: {"Login", "Visão"}} da exportação manual mais recente."""
    anteriores = anteriores or {}
    linhas = []
    for p in pessoas:
        cpf = so_digitos(p.get("cpf")).zfill(11) if so_digitos(p.get("cpf")) else ""
        antes = anteriores.get(cpf, {})
        comum = {
            "ID": p.get("id", ""), "Nome": (p.get("nome") or "").strip(), "CPF": cpf,
            "Telefones": ", ".join(so_digitos(t) for t in (p.get("celular") or []) + (p.get("telefone") or []) if t),
            "Email": ", ".join(e for e in (p.get("email") or []) if e),
            "Visão": antes.get("Visão", ""), "Login": antes.get("Login", ""),
            "Dt. Cadastro": (p.get("dtCadastro") or "")[:10], "Origem": "API v1",
        }
        for e in p.get("empresa") or [{}]:
            loja = lojas.get(str(e.get("id", "")), {})
            linhas.append(comum | {
                "Unidade ID": e.get("id", ""), "Unidade": e.get("nomeFantasia") or loja.get("nome", ""),
                "CNPJ": loja.get("cnpj", ""), "Qualificação": (e.get("qualificacao") or {}).get("nome", ""),
                "Cargo": (e.get("cargo") or {}).get("nome", ""),
            })
    return linhas


def anteriores_da_exportacao(pasta: Path) -> dict:
    """{cpf: {"Login", "Visão"}} da exportação MANUAL mais recente (a da API não tem login)."""
    import pandas as pd
    manuais = sorted((a for a in pasta.glob("Base_SULTS_*.xlsx") if not a.stem.endswith("_API")),
                     key=lambda a: a.stat().st_mtime, reverse=True)
    if not manuais:
        return {}
    df = pd.read_excel(manuais[0], dtype=str).fillna("")
    df.columns = [str(c).strip() for c in df.columns]
    saida = {}
    for _, l in df.iterrows():
        cpf = so_digitos(l.get("CPF", "")).zfill(11) if so_digitos(l.get("CPF", "")) else ""
        if cpf and (l.get("Login") or l.get("Visão")):
            saida[cpf] = {"Login": str(l.get("Login", "")).strip().lower(), "Visão": str(l.get("Visão", "")).strip()}
    return saida


def gravar(linhas: list[dict], pasta: Path, agora: datetime | None = None) -> Path:
    import pandas as pd
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"Base_SULTS_{(agora or datetime.now()):%Y-%m-%d_%H%M}_API.xlsx"
    df = pd.DataFrame(linhas, columns=COLUNAS)
    diretores = df[[eh_diretor(q, c) for q, c in zip(df["Qualificação"], df["Cargo"])]]
    tmp = destino.with_name(destino.stem + ".tmp.xlsx")
    with pd.ExcelWriter(tmp, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="Pessoas", index=False)      # 1ª aba: é a que o painel lê como base
        diretores.to_excel(w, sheet_name="Diretores", index=False)
    tmp.replace(destino)
    return destino


def exportar(cliente: SultsV1, pasta: Path = PASTA_PADRAO) -> dict:
    lojas = {str(u.get("id")): {"cnpj": so_digitos(u.get("cnpj")), "nome": u.get("nomeFantasia") or ""}
             for u in cliente.listar("empresas")}
    pessoas = cliente.listar("pessoas")
    linhas = montar_linhas(pessoas, lojas, anteriores_da_exportacao(pasta))
    destino = gravar(linhas, pasta)
    diretores = sum(eh_diretor(l["Qualificação"], l["Cargo"]) for l in linhas)
    return {"arquivo": str(destino), "pessoas": len(pessoas), "linhas": len(linhas), "lojas": len(lojas),
            "diretores": diretores, "com_login": sum(bool(l["Login"]) for l in linhas)}


def main(argv: list[str]) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE / ".env")
    except ImportError:
        pass
    if len(argv) < 2 or argv[1] != "exportar":
        emitir(ok=False, motivo="uso: base_sults.py exportar [pasta_destino]")
        return 1
    pasta = Path(argv[2]) if len(argv) > 2 else Path(os.getenv("SULTS_BASE_DIR", PASTA_PADRAO))
    try:
        res = exportar(SultsV1(os.getenv("SULTS_API_TOKEN_V1", "").strip()), pasta)
    except (TokenV1Ausente, TokenV1Recusado) as erro:
        emitir(ok=False, motivo=str(erro))
        return 2
    except (RuntimeError, OSError, ValueError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=True, fim=True, **res)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
