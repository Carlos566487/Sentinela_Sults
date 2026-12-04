"""Leitura das fontes de dados: planilha do Power Automate, Unidades e Base SULTS.

Os arquivos são apenas LIDOS. Nada aqui grava no Controle_Acesso_SULTS.xlsx.
Quando um arquivo não existe, o painel usa dados de exemplo para continuar navegável.
"""
from __future__ import annotations

import warnings
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import config
from core import validacao as v

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _txt(serie: pd.Series) -> pd.Series:
    return serie.astype("string").fillna("").str.strip()


# ---------------------------------------------------------------- Respostas do Forms
COLUNAS_RESPOSTAS = {
    "ID": "id",
    "Hora de conclusao": "concluido_em",
    "Nome da loja": "loja_informada",
    "CNPJ da loja": "cnpj",
    "Nome completo": "nome",
    "CPF": "cpf",
    "Telefone": "telefone",
    "E-mail": "email",
    "Cargo": "cargo",
    "Motivo do contato": "motivo",
    "Autorizacao LGPD": "lgpd",
}


@st.cache_data(show_spinner="Lendo a planilha do Power Automate…")
def _ler_respostas(caminho: str, _mtime_chave: float) -> pd.DataFrame:
    df = pd.read_excel(caminho, sheet_name=config.ABA_RESPOSTAS, dtype=str)
    df = df.rename(columns={c: COLUNAS_RESPOSTAS.get(str(c).strip(), c) for c in df.columns})
    for col in COLUNAS_RESPOSTAS.values():
        if col not in df.columns:
            df[col] = ""
        df[col] = _txt(df[col])
    df = df[df["id"] != ""].copy()
    df["concluido_em"] = pd.to_datetime(df["concluido_em"], errors="coerce", utc=True).dt.tz_convert(
        "America/Sao_Paulo"
    ).dt.tz_localize(None)
    return df.reset_index(drop=True)


def respostas() -> tuple[pd.DataFrame, str]:
    """Retorna (dataframe, origem)."""
    caminho = config.CONTROLE_ACESSO
    if caminho.exists():
        try:
            return _ler_respostas(str(caminho), _mtime(caminho)), "planilha"
        except Exception as erro:  # arquivo aberto/bloqueado ou aba renomeada
            st.warning(f"Não consegui ler {caminho.name} ({erro}). Mostrando dados de exemplo.")
    return _exemplo_respostas(), "exemplo"


# ---------------------------------------------------------------- Unidades
@st.cache_data(show_spinner=False)
def _ler_unidades(caminho: str, _mtime_chave: float) -> pd.DataFrame:
    df = pd.read_excel(caminho, sheet_name=config.ABA_UNIDADES, dtype=str)
    df = df.rename(
        columns={
            "CNPJ": "cnpj",
            "Nome Fantasia": "unidade",
            "Razão Social": "razao_social",
            "UF": "uf",
            "Município": "municipio",
            "Diretor Responsável": "diretor",
            "Região": "regiao",
        }
    )
    for c in ("cnpj", "unidade", "razao_social", "uf", "municipio", "diretor", "regiao"):
        if c not in df.columns:
            df[c] = ""
        df[c] = _txt(df[c])
    df["cnpj"] = df["cnpj"].map(v.normalizar_cnpj)
    # Em várias lojas o "Nome Fantasia" veio preenchido com o próprio CNPJ: usa a razão social nesses casos
    sem_nome = ~df["unidade"].str.contains(r"[A-Za-zÀ-ÿ]", regex=True)
    df.loc[sem_nome, "unidade"] = df.loc[sem_nome, "razao_social"]
    return df[df["cnpj"] != ""].drop_duplicates("cnpj").reset_index(drop=True)


def unidades() -> pd.DataFrame:
    caminho = config.CONTROLE_ACESSO
    if caminho.exists():
        try:
            return _ler_unidades(str(caminho), _mtime(caminho))
        except Exception:
            pass
    return _exemplo_unidades()


# ---------------------------------------------------------------- Base SULTS (diretório)
def arquivos_base_sults() -> list[Path]:
    pasta = config.BASE_SULTS_DIR
    if not pasta.exists():
        return []
    # só as exportações da base (manual ou pela API v1): a pasta também guarda outras planilhas (ex.: a do Power
    # Automate), que não têm CPF e não podem virar a base por serem mais novas
    arquivos = [p for p in pasta.glob("Base_SULTS_*.xlsx") if not p.name.startswith("~$")]
    return sorted(arquivos, key=_mtime, reverse=True)


@st.cache_data(show_spinner="Lendo a base de usuários do SULTS…")
def _ler_base(caminho: str, _mtime_chave: float) -> pd.DataFrame:
    df = pd.read_excel(caminho, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    # Aceita a exportação "Pessoas" do SULTS e a aba simplificada "Base SULTS"
    mapa = {
        "CPF": "cpf",
        "Nome": "nome",
        "Login": "login",
        "CNPJ": "cnpj",
        "CNPJ da loja": "cnpj",
        "Unidade": "unidade",
        "Cargo": "cargo",
        "Qualificação": "qualificacao",
        "Visão": "visao",
        "Email": "email",
        "Dt. Último Login": "ultimo_login",
        "Dt. Cadastro": "cadastro",
    }
    df = df.rename(columns={c: mapa[c] for c in df.columns if c in mapa})
    df = df.loc[:, ~df.columns.duplicated()]
    for c in set(mapa.values()):
        if c not in df.columns:
            df[c] = ""
        df[c] = _txt(df[c])
    df["cpf"] = df["cpf"].map(v.normalizar_cpf)
    df["cnpj"] = df["cnpj"].map(v.normalizar_cnpj)
    df["login"] = df["login"].str.lower()
    return df[list(dict.fromkeys(mapa.values()))].reset_index(drop=True)


@st.cache_data(show_spinner=False)
def _ler_codigos_unidades(caminho: str, _mtime_chave: float) -> dict:
    """Pares CNPJ -> "Unidade ID" da exportação Pessoas. Pessoas com várias lojas trazem as listas separadas por
    vírgula, na mesma ordem nas duas colunas. CNPJ com mais de um código é descartado (ambíguo)."""
    df = pd.read_excel(caminho, dtype=str, usecols=lambda c: str(c).strip() in ("CNPJ", "Unidade ID")).fillna("")
    df.columns = [str(c).strip() for c in df.columns]
    if not {"CNPJ", "Unidade ID"} <= set(df.columns):
        return {}
    pares = {}
    for cnpjs, ids in zip(df["CNPJ"], df["Unidade ID"]):
        cs, us = [c.strip() for c in cnpjs.split(",")], [u.strip() for u in ids.split(",")]
        if len(cs) != len(us):
            continue
        for c, u in zip(cs, us):
            c = v.normalizar_cnpj(c)
            if len(c) == 14 and u.isdigit():
                pares.setdefault(c, set()).add(u)
    return {c: next(iter(u)) for c, u in pares.items() if len(u) == 1}


def codigos_unidades() -> dict:
    """{CNPJ: código da unidade na SULTS (companyId)} da Base SULTS mais recente ({} se não houver)."""
    arquivos = arquivos_base_sults()
    if not arquivos:
        return {}
    try:
        return _ler_codigos_unidades(str(arquivos[0]), _mtime(arquivos[0]))
    except Exception:  # noqa: BLE001  (arquivo aberto ou fora do formato da exportação)
        return {}


def base_sults() -> tuple[pd.DataFrame, Path | None]:
    arquivos = arquivos_base_sults()
    if arquivos:
        caminho = arquivos[0]
        try:
            return _ler_base(str(caminho), _mtime(caminho)), caminho
        except Exception as erro:
            st.warning(f"Não consegui ler {caminho.name} ({erro}). Usando base de exemplo.")
    return _exemplo_base(), None


def arquivos_diretores() -> list[Path]:
    """Relatórios de diretores: envio manual (Diretores_SULTS_*.xlsx) ou a aba Diretores da extração pela API."""
    pasta = config.BASE_SULTS_DIR
    if not pasta.exists():
        return []
    arquivos = [p for p in pasta.glob("Diretores_SULTS_*.xlsx") if not p.name.startswith("~$")]
    arquivos += [p for p in pasta.glob("Base_SULTS_*_API.xlsx") if not p.name.startswith("~$")]
    return sorted(arquivos, key=_mtime, reverse=True)


@st.cache_data(show_spinner=False)
def _ler_diretores(caminho: str, _mtime_chave: float) -> pd.DataFrame:
    abas = pd.read_excel(caminho, dtype=str, sheet_name=None)
    df = abas.get("Diretores", next(iter(abas.values())))
    df.columns = [str(c).strip() for c in df.columns]
    nome = next((c for c in df.columns if c.lower() in ("nome", "diretor", "nome do diretor")), df.columns[0])
    return pd.DataFrame({"nome": _txt(df[nome])}).query("nome != ''").reset_index(drop=True)


def diretores_sults() -> tuple[pd.DataFrame, Path | None]:
    """Nomes dos diretores do relatório mais recente (vazio se não houver)."""
    arquivos = arquivos_diretores()
    if not arquivos:
        return pd.DataFrame({"nome": pd.Series(dtype=str)}), None
    try:
        return _ler_diretores(str(arquivos[0]), _mtime(arquivos[0])), arquivos[0]
    except Exception:  # noqa: BLE001
        return pd.DataFrame({"nome": pd.Series(dtype=str)}), None


def idade_arquivo_dias(caminho: Path | None) -> int | None:
    if not caminho:
        return None
    return (datetime.now() - datetime.fromtimestamp(_mtime(caminho))).days


def limpar_cache():
    st.cache_data.clear()


# ---------------------------------------------------------------- Dados de exemplo
def _exemplo_unidades() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cnpj": ["11222333000181", "45723174000110", "19131243000197"],
            "unidade": ["Loja Exemplo Centro", "Loja Exemplo Shopping", "Loja Exemplo Norte"],
            "razao_social": ["Exemplo Óptica Centro Ltda", "Exemplo Óptica Shopping Ltda", "Exemplo Norte Ltda"],
            "uf": ["SP", "SP", "MG"],
            "municipio": ["Osasco", "São Paulo", "Belo Horizonte"],
            "diretor": ["Diretor Exemplo 1", "Diretor Exemplo 1", "Diretor Exemplo 2"],
            "regiao": ["Sudeste", "Sudeste", "Sudeste"],
        }
    )


def _exemplo_base() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cpf": ["52998224725", "11144477735"],
            "nome": ["Ana Exemplo Souza", "Bruno Exemplo Lima"],
            "login": ["ana.souza", "bruno.lima"],
            "cnpj": ["11222333000181", "45723174000110"],
            "unidade": ["Loja Exemplo Centro", "Loja Exemplo Shopping"],
            "cargo": ["Gerente", "Vendedor"],
            "qualificacao": ["Funcionário", "Funcionário"],
            "visao": [config.VISAO_PADRAO, config.VISAO_PADRAO],
            "email": ["ana.souza@" + config.DOMINIO_EMAIL, "bruno.lima@" + config.DOMINIO_EMAIL],
            "ultimo_login": ["20/11/2026", "18/11/2026"],
            "cadastro": ["01/03/2025", "10/06/2025"],
        }
    )


def _exemplo_respostas() -> pd.DataFrame:
    agora = pd.Timestamp.now().floor("min")
    linhas = [
        ("1001", "Loja Centro", "11222333000181", "Carla Exemplo Dias", "39053344705", "11987654321",
         "carla@email.com", "Vendedor(a) / Consultor(a) de Vendas", "Primeiro acesso (não tenho usuário e senha)"),
        ("1002", "Loja Shopping", "45723174000110", "Diego Exemplo Rocha", "52998224725", "11912345678",
         "diego@email.com", "Gerente / Gerente de Loja", "Primeiro acesso (não tenho usuário e senha)"),
        ("1003", "Loja Norte", "19131243000197", "Elisa Exemplo Prado", "12345678900", "31988887777",
         "elisa@email.com", "Caixa / Operador(a) de Caixa", "Primeiro acesso (não tenho usuário e senha)"),
        ("1004", "Loja Centro", "11222333000181", "Bruno Exemplo Lima", "11144477735", "11955554444",
         "bruno@email.com", "Vendedor(a) / Consultor(a) de Vendas", "Esqueci minha senha"),
    ]
    df = pd.DataFrame(
        linhas,
        columns=["id", "loja_informada", "cnpj", "nome", "cpf", "telefone", "email", "cargo", "motivo"],
    )
    df["concluido_em"] = [agora - pd.Timedelta(hours=h) for h in (1, 3, 20, 26)]
    df["lgpd"] = ""
    return df
