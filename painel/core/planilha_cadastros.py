"""Planilha única de cadastros executados pelo sistema (config.PLANILHA_CADASTROS).

Base de cadastro e rastreabilidade: uma linha por colaborador cadastrado (chave = id do pedido: "38" no Forms,
"CH4567-L3" na Planilha 2), com login, e-mail, senha provisória, chamados e quem executou. É atualizada pelo painel
toda vez que um cadastro é concluído em Produção; repetir a conclusão do mesmo pedido atualiza a linha, não duplica.

- Tem CPF e senha provisória: o arquivo fica em painel/dados/ (fora do git).
- Edição no lugar (openpyxl): formatação, filtros e colunas extras que a equipe criar na planilha são preservados.
- Se a planilha estiver aberta no Excel (arquivo travado), as linhas ficam em dados/cadastros_pendentes.json e são
  gravadas na próxima tentativa (automática ao abrir a página ou pelo botão).
"""
from __future__ import annotations

import json
import os

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

import config
from core import armazenamento as arm

ABA = "Cadastros"
CHAVE = "Pedido"
COLUNAS = ["Pedido", "Origem", "Referência", "Chamado do colaborador", "Chamado do diretor", "Nome", "CPF",
           "Celular", "CNPJ da loja", "Unidade", "Cargo", "Login SULTS", "E-mail corporativo", "Senha provisória",
           "E-mail no cPanel", "Cadastrado em", "Atualizado em", "Operador"]
TEXTO = {"Pedido", "Chamado do colaborador", "Chamado do diretor", "CPF", "Celular", "CNPJ da loja"}  # sem virar número
LARGURA = {"Nome": 34, "Unidade": 30, "Cargo": 26, "E-mail corporativo": 40, "Referência": 22, "Login SULTS": 22}


def caminho():
    return config.PLANILHA_CADASTROS


def _arq_pendentes():
    return caminho().parent / "cadastros_pendentes.json"


# ------------------------------------------------------------------ pendentes (planilha travada)
def pendentes() -> list[dict]:
    arq = _arq_pendentes()
    if not arq.exists():
        return []
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar_pendentes(registros: list[dict]) -> None:
    arq = _arq_pendentes()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(registros, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _juntar(registros: list[dict]) -> list[dict]:
    """Um registro por pedido (o último vence), mantendo a ordem de chegada."""
    por_chave: dict[str, dict] = {}
    for reg in registros:
        por_chave[str(reg[CHAVE])] = {**por_chave.get(str(reg[CHAVE]), {}), **reg}
    return list(por_chave.values())


# ------------------------------------------------------------------ gravação
def _novo_livro() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = ABA
    ws.append(COLUNAS)
    for i, nome in enumerate(COLUNAS, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
        ws.column_dimensions[c.column_letter].width = LARGURA.get(nome, max(14, len(nome) + 2))
    ws.freeze_panes = "B2"
    return wb


def _substituir(tmp, arq) -> None:
    os.replace(tmp, arq)  # PermissionError se o Excel estiver com o arquivo aberto


def _gravar_no_arquivo(registros: list[dict]) -> None:
    arq = caminho()
    arq.parent.mkdir(parents=True, exist_ok=True)
    wb = load_workbook(arq) if arq.exists() else _novo_livro()
    ws = wb[ABA] if ABA in wb.sheetnames else wb.create_sheet(ABA)
    if ws.max_row < 1 or ws.cell(row=1, column=1).value is None:
        for i, nome in enumerate(COLUNAS, start=1):
            ws.cell(row=1, column=i, value=nome).font = Font(bold=True)
    col = {str(c.value).strip(): c.column for c in ws[1] if c.value is not None}
    for nome in COLUNAS:  # coluna nova numa versão futura entra no fim, sem mexer nas da equipe
        if nome not in col:
            col[nome] = ws.max_column + 1
            ws.cell(row=1, column=col[nome], value=nome).font = Font(bold=True)
    linha_de = {str(ws.cell(row=n, column=col[CHAVE]).value): n for n in range(2, ws.max_row + 1)
                if ws.cell(row=n, column=col[CHAVE]).value not in (None, "")}
    for reg in registros:
        n = linha_de.get(str(reg[CHAVE]))
        if n is None:
            n = ws.max_row + 1
            linha_de[str(reg[CHAVE])] = n
        elif ws.cell(row=n, column=col["Cadastrado em"]).value:
            reg = {k: x for k, x in reg.items() if k != "Cadastrado em"}  # mantém a data do primeiro cadastro
        for nome, valor in reg.items():
            if nome not in col:
                continue
            cel = ws.cell(row=n, column=col[nome], value="" if valor is None else str(valor))
            if nome in TEXTO:
                cel.number_format = "@"
    ws.auto_filter.ref = ws.dimensions
    tmp = arq.with_name(arq.stem + ".tmp.xlsx")
    try:
        wb.save(tmp)
        _substituir(tmp, arq)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def registrar(registros: list[dict]) -> tuple[bool, str]:
    """Grava/atualiza os cadastros (e os pendentes de antes). Devolve (gravado, mensagem). Nunca lança erro:
    a conclusão do cadastro já aconteceu e não pode ser perdida por causa da planilha."""
    agora = arm.agora()
    novos = [{c: "" for c in COLUNAS} | {k: x for k, x in r.items() if x is not None}
             | {"Atualizado em": agora} | ({} if r.get("Cadastrado em") else {"Cadastrado em": agora})
             for r in registros]
    todos = _juntar(pendentes() + novos)
    if not todos:
        return True, ""
    try:
        _gravar_no_arquivo(todos)
    except PermissionError:
        _salvar_pendentes(todos)
        return False, (f"A planilha {caminho().name} está aberta no Excel: {len(todos)} cadastro(s) ficaram "
                       "guardados e serão gravados quando ela for fechada (botão Gravar pendentes ou ao reabrir a "
                       "página).")
    except Exception as erro:  # noqa: BLE001
        _salvar_pendentes(todos)
        return False, f"Não consegui gravar a planilha de cadastros ({type(erro).__name__}): {len(todos)} pendente(s)."
    _arq_pendentes().unlink(missing_ok=True)
    return True, f"Planilha de cadastros atualizada ({len(todos)} linha(s)): {caminho().name}."


def gravar_pendentes() -> tuple[bool, str]:
    return registrar([]) if pendentes() else (True, "")


def ler() -> pd.DataFrame:
    """Conteúdo atual da planilha (só a aba Cadastros), como texto."""
    if not caminho().exists():
        return pd.DataFrame(columns=COLUNAS)
    return pd.read_excel(caminho(), sheet_name=ABA, dtype=str).fillna("")


def conteudo() -> bytes:
    return caminho().read_bytes() if caminho().exists() else b""
