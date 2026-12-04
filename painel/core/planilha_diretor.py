"""Planilha 2: "Planilha para Preenchimento SULTS" enviada pelo diretor no chamado
"Solicitação de Criação de Acessos Via Planilha".

Cada planilha recebida fica guardada em dados/planilhas_chamados/<nº do chamado>.xlsx (pasta fora do git, tem CPFs)
e registrada em dados/chamados_planilha.csv. As linhas viram pedidos no mesmo formato dos pedidos do Forms
(Planilha 1), com id "CH<chamado>-L<linha>", para seguir o mesmo processo de cadastro e de chamados.
As colunas de SENHA da planilha são ignoradas: o painel recalcula a senha provisória pelo mesmo padrão da fórmula
(gerar_senha), sem os defeitos dela (acentos e espaço).
"""
from __future__ import annotations

import io
import re
from datetime import date

import pandas as pd

import config
from core import armazenamento as arm
from core import validacao as v

PASTA = config.DADOS / "planilhas_chamados"
ARQ_REGISTRO = config.DADOS / "chamados_planilha.csv"
COLS_REGISTRO = ["chamado", "arquivo", "recebido_em", "operador", "linhas", "situacao", "concluido_em"]
MOTIVO = "Primeiro acesso (não tenho usuário e senha)"
MAPA = {"CPF": "cpf", "NOME COLABORADOR": "nome", "CELULAR": "celular", "E-MAIL CORPORATIVO": "email",
        "CNPJ LOJA": "cnpj", "QUALIFICAÇÃO": "qualificacao", "CARGO": "cargo", "SULTS USUARIO": "login"}
RE_ID = re.compile(r"CH(\d+)-L(\d+)")


def id_da_linha(chamado, linha) -> str:
    return f"CH{chamado}-L{linha}"


def origem_do_id(id_pedido) -> tuple[str, str]:
    m = RE_ID.fullmatch(str(id_pedido or ""))
    return (m[1], m[2]) if m else ("", "")


def ler_planilha(arquivo) -> tuple[pd.DataFrame, bool]:
    """(linhas com cpf/nome/celular/email/cnpj/qualificacao/cargo/login + 'linha' do Excel, tem_senha)."""
    bruto = pd.read_excel(arquivo, header=None, dtype=str).fillna("")
    linha_cab = next((i for i, row in bruto.iterrows() if "CPF" in [str(x).strip().upper() for x in row]), None)
    if linha_cab is None:
        raise ValueError("Não encontrei a linha de cabeçalho com a coluna CPF.")
    cab = [str(x).strip().upper() for x in bruto.iloc[linha_cab]]
    df = bruto.iloc[linha_cab + 1:].copy()
    df.columns = cab
    tem_senha = any("SENHA" in c and (df[c].astype(str).str.strip() != "").any() for c in cab)
    df = df.rename(columns={c: MAPA[c] for c in cab if c in MAPA})
    for c in MAPA.values():
        if c not in df.columns:
            df[c] = ""
    df = df[list(MAPA.values())].apply(lambda s: s.astype(str).str.strip())
    df = df[(df["cpf"] != "") | (df["nome"] != "")]
    df.insert(0, "linha", df.index + 1)  # nº da linha no Excel
    return df.reset_index(drop=True), tem_senha


# ------------------------------------------------------------------ registro das planilhas recebidas
def registro() -> pd.DataFrame:
    return arm._ler(ARQ_REGISTRO, COLS_REGISTRO)


def salvar(chamado: str, conteudo: bytes, operador: str) -> tuple[int, bool]:
    """Guarda a planilha do chamado (substitui a anterior do mesmo chamado). Devolve (linhas, tem_senha)."""
    chamado = re.sub(r"\D", "", str(chamado or ""))
    if not chamado:
        raise ValueError("Informe o nº do chamado do diretor (só números).")
    linhas, tem_senha = ler_planilha(io.BytesIO(conteudo))
    if linhas.empty:
        raise ValueError("A planilha não tem nenhuma linha preenchida.")
    reg = registro()
    if ((reg["chamado"] == chamado) & (reg["situacao"] == "Concluído")).any():
        raise ValueError(f"O chamado #{chamado} já foi concluído; abra um novo chamado para novas linhas.")
    PASTA.mkdir(parents=True, exist_ok=True)
    (PASTA / f"{chamado}.xlsx").write_bytes(conteudo)
    reg = reg[reg["chamado"] != chamado]
    novo = {"chamado": chamado, "arquivo": f"{chamado}.xlsx", "recebido_em": arm.agora(), "operador": operador,
            "linhas": str(len(linhas)), "situacao": "Aberto", "concluido_em": ""}
    arm._gravar(pd.concat([reg, pd.DataFrame([novo])], ignore_index=True), ARQ_REGISTRO)
    return len(linhas), tem_senha


def marcar_concluido(chamado: str) -> None:
    reg = registro()
    reg.loc[reg["chamado"] == str(chamado), ["situacao", "concluido_em"]] = ["Concluído", arm.agora()]
    arm._gravar(reg, ARQ_REGISTRO)


def remover(chamado: str) -> None:
    """Tira a planilha da fila (ex.: enviada por engano). O status das linhas já tratadas continua no histórico."""
    reg = registro()
    arm._gravar(reg[reg["chamado"] != str(chamado)], ARQ_REGISTRO)
    (PASTA / f"{chamado}.xlsx").unlink(missing_ok=True)


def pedidos(incluir_concluidos: bool = False) -> pd.DataFrame:
    """Linhas das planilhas recebidas, no formato dos pedidos do Forms (fontes.COLUNAS_RESPOSTAS) + extras."""
    colunas = ["id", "concluido_em", "loja_informada", "cnpj", "nome", "cpf", "telefone", "email", "cargo", "motivo",
               "lgpd", "origem", "chamado_origem", "linha", "qualificacao", "login_planilha"]
    reg = registro()
    if not incluir_concluidos:
        reg = reg[reg["situacao"] != "Concluído"]
    partes = []
    for _, item in reg.iterrows():
        arquivo = PASTA / item["arquivo"]
        if not arquivo.exists():
            continue
        df, _ = ler_planilha(arquivo)
        partes.append(pd.DataFrame({
            "id": [id_da_linha(item["chamado"], n) for n in df["linha"]],
            "concluido_em": pd.to_datetime(item["recebido_em"], errors="coerce"),
            "loja_informada": "", "cnpj": df["cnpj"], "nome": df["nome"], "cpf": df["cpf"],
            "telefone": df["celular"], "email": df["email"], "cargo": df["cargo"], "motivo": MOTIVO, "lgpd": "",
            "origem": "Planilha 2", "chamado_origem": item["chamado"], "linha": df["linha"].astype(str),
            "qualificacao": df["qualificacao"],
            # login da planilha só se vier pronto (a fórmula da planilha devolve nome.sobrenome)
            "login_planilha": df["login"].str.lower().where(~df["login"].str.endswith("."), ""),
        }))
    if not partes:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in colunas})
    return pd.concat(partes, ignore_index=True)[colunas]


# ------------------------------------------------------------------ senha provisória
LETRAS_SENHA = 5  # letras do primeiro nome na senha provisória (v3.14; antes 4)


def gerar_senha(nome, ano: int | None = None) -> str:
    """Senha provisória no padrão da planilha do diretor (fórmula da coluna SENHA): config.SENHA_PREFIXO + as 5
    primeiras letras do PRIMEIRO nome, em minúsculas. Corrige a fórmula do Excel: tira todos os acentos (não só
    Á É Í Ó Ú maiúsculos) e nunca inclui espaço quando o primeiro nome é curto ("Ana Lucia" -> DF@2026#ana).
    Ex.: "MARIA DA SILVA" -> DF@2026#maria; "João Souza" -> DF@2026#joao. 5 letras desde a v3.14 (eram 4)."""
    primeiro = (v.sem_acento(str(nome or "")).strip().split() or [""])[0]
    letras = re.sub(r"[^a-z]", "", primeiro.lower())[:LETRAS_SENHA]
    return config.SENHA_PREFIXO.format(ano=ano or date.today().year) + letras
