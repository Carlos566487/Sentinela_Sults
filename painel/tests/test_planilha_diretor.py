"""Planilha 2 (planilha do chamado do diretor): recebimento, linhas como pedidos e senha provisória."""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import planilha_diretor as p2  # noqa: E402
from core import regras  # noqa: E402


def planilha_xlsx(linhas: list[list[str]]) -> bytes:
    """Mesmo layout da Planilha_para_Preenchimento_SULTS_Base.xlsx: título na linha 1, cabeçalho na linha 2."""
    cab = ["CPF", "NOME COLABORADOR", "CELULAR", "E-MAIL CORPORATIVO", "SENHA", " CNPJ LOJA", "QUALIFICAÇÃO", "CARGO",
           "SULTS USUARIO", "SENHA SULTS", "STATUS"]
    dados = [["CADASTRO DE COLABORADES DE UNIDADE"] + [""] * 10, cab] + linhas
    buf = io.BytesIO()
    pd.DataFrame(dados).to_excel(buf, header=False, index=False)
    return buf.getvalue()


LINHA_OK = ["100.200.300-88", "Fulano de Tal Exemplo", "(11) 98765-4321", "fulano.exemplo@franquias.oticasdiniz.com.br",
            "DF@2026#fula", "11.222.333/0001-81", "Funcionário", "Assistente de Loja", "fulano.exemplo",
            "DF@2026#fula", "PRONTO"]


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(p2, "PASTA", tmp_path / "planilhas_chamados")
    monkeypatch.setattr(p2, "ARQ_REGISTRO", tmp_path / "chamados_planilha.csv")
    return tmp_path


def test_ler_planilha_ignora_senhas_e_acha_o_cabecalho():
    df, tem_senha = p2.ler_planilha(io.BytesIO(planilha_xlsx([LINHA_OK, [""] * 11])))
    assert tem_senha
    assert len(df) == 1 and df.loc[0, "linha"] == 3  # linha 3 do Excel
    assert "senha" not in " ".join(df.columns).lower()
    assert (df.loc[0, "cnpj"], df.loc[0, "qualificacao"], df.loc[0, "login"]) == (
        "11.222.333/0001-81", "Funcionário", "fulano.exemplo")


def test_salvar_e_linhas_viram_pedidos_com_id_do_chamado(pasta):
    n, _ = p2.salvar("#4567", planilha_xlsx([LINHA_OK, ["390.533.447-05", "Beltrana Souza", "", "", "", "",
                                                         "Proprietário", "Gerente", "", "", ""]]), "Equipe TI")
    assert n == 2
    ped = p2.pedidos()
    assert list(ped["id"]) == ["CH4567-L3", "CH4567-L4"]
    assert set(ped["origem"]) == {"Planilha 2"} and set(ped["chamado_origem"]) == {"4567"}
    assert regras.grupo_motivo(ped.loc[0, "motivo"]) == "primeiro"
    assert ped.loc[0, "login_planilha"] == "fulano.exemplo"
    assert p2.origem_do_id("CH4567-L4") == ("4567", "4")
    assert (pasta / "planilhas_chamados" / "4567.xlsx").exists()


def test_concluida_sai_da_fila_e_nao_aceita_nova_planilha(pasta):
    p2.salvar("4567", planilha_xlsx([LINHA_OK]), "Equipe TI")
    p2.marcar_concluido("4567")
    assert p2.pedidos().empty
    assert len(p2.pedidos(incluir_concluidos=True)) == 1
    with pytest.raises(ValueError, match="já foi concluído"):
        p2.salvar("4567", planilha_xlsx([LINHA_OK]), "Equipe TI")


def test_validacoes_do_recebimento(pasta):
    with pytest.raises(ValueError, match="nº do chamado"):
        p2.salvar("abc", planilha_xlsx([LINHA_OK]), "Equipe TI")
    with pytest.raises(ValueError, match="nenhuma linha"):
        p2.salvar("1", planilha_xlsx([]), "Equipe TI")


def test_remover(pasta):
    p2.salvar("4567", planilha_xlsx([LINHA_OK]), "Equipe TI")
    p2.remover("4567")
    assert p2.pedidos().empty and p2.registro().empty


@pytest.mark.parametrize("nome, senha", [
    ("MARIA DA SILVA", "DF@2026#mari"),        # igual à fórmula da planilha
    ("Fulano de Tal Exemplo", "DF@2026#fula"),
    ("JOÃO CONCEIÇÃO", "DF@2026#joao"),        # a fórmula deixaria "joão"
    ("ÂNGELA SOUZA", "DF@2026#ange"),          # a fórmula deixaria "ânge"
    ("érica lima", "DF@2026#eric"),            # acento minúsculo: a fórmula não trata
    ("ANA LUCIA", "DF@2026#ana"),              # a fórmula deixaria "ana " (com espaço)
    ("  Bia   Prado ", "DF@2026#bia"),         # espaços sobrando
    ("D'ÁVILA MOTA", "DF@2026#davi"),
])
def test_senha_no_padrao_da_planilha(nome, senha):
    assert p2.gerar_senha(nome, ano=2026) == senha


def test_senha_usa_o_ano_corrente_por_padrao():
    from datetime import date
    assert p2.gerar_senha("Maria") == f"DF@{date.today().year}#mari"
