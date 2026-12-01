"""Planilha única de cadastros executados: criação, atualização sem duplicar e planilha travada no Excel."""
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from core import planilha_cadastros as pc  # noqa: E402

REG = {"Pedido": "CH4567-L3", "Origem": "Planilha 2", "Referência": "Chamado 4567 · linha 3",
       "Chamado do colaborador": "5002", "Chamado do diretor": "4567", "Nome": "Fulano de Tal",
       "CPF": "100.200.300-88", "Login SULTS": "fulano.tal", "Senha provisória": "DF@2026#fula",
       "Operador": "Equipe TI"}


@pytest.fixture
def arq(tmp_path, monkeypatch):
    caminho = tmp_path / "Cadastros_SULTS.xlsx"
    monkeypatch.setattr(config, "PLANILHA_CADASTROS", caminho)
    return caminho


def test_cria_a_planilha_com_cabecalho(arq):
    ok, _ = pc.registrar([REG])
    assert ok and arq.exists()
    df = pc.ler()
    assert list(df.columns) == pc.COLUNAS
    assert df.loc[0, "Pedido"] == "CH4567-L3" and df.loc[0, "Senha provisória"] == "DF@2026#fula"
    assert df.loc[0, "Chamado do colaborador"] == "5002" and df.loc[0, "Cadastrado em"]


def test_repetir_atualiza_sem_duplicar_e_mantem_data(arq):
    pc.registrar([REG])
    primeira = pc.ler().loc[0, "Cadastrado em"]
    pc.registrar([REG | {"Login SULTS": "fulano.tal2", "Cadastrado em": "outra"}, REG | {"Pedido": "38"}])
    df = pc.ler()
    assert len(df) == 2
    linha = df[df["Pedido"] == "CH4567-L3"].iloc[0]
    assert linha["Login SULTS"] == "fulano.tal2" and linha["Cadastrado em"] == primeira


def test_preserva_colunas_e_formatacao_da_equipe(arq):
    pc.registrar([REG])
    wb = load_workbook(arq)
    ws = wb[pc.ABA]
    ws.cell(row=1, column=len(pc.COLUNAS) + 1, value="Observação da equipe")
    ws.cell(row=2, column=len(pc.COLUNAS) + 1, value="conferido")
    wb.save(arq)
    pc.registrar([REG | {"Pedido": "38"}])
    ws = load_workbook(arq)[pc.ABA]
    assert ws.cell(row=2, column=len(pc.COLUNAS) + 1).value == "conferido"
    assert ws.max_row == 3


def test_planilha_travada_guarda_pendentes_e_grava_depois(arq, monkeypatch):
    pc.registrar([REG])
    original = pc._substituir

    def travado(*_a, **_k):
        raise PermissionError("aberto no Excel")

    monkeypatch.setattr(pc, "_substituir", travado)
    ok, texto = pc.registrar([REG | {"Pedido": "38"}])
    assert not ok and "aberta no Excel" in texto
    assert [p["Pedido"] for p in pc.pendentes()] == ["38"]
    assert len(pc.ler()) == 1
    assert not list(arq.parent.glob("*.tmp.xlsx"))  # não deixa arquivo temporário
    monkeypatch.setattr(pc, "_substituir", original)
    ok, _ = pc.gravar_pendentes()
    assert ok and pc.pendentes() == [] and len(pc.ler()) == 2


def test_sem_registros_nao_cria_arquivo(arq):
    assert pc.registrar([]) == (True, "")
    assert not arq.exists()
