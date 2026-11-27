"""Painel -> robô: linhas do CSV de abertura de chamados (sem acessar a SULTS)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import abertura_chamados as abertura  # noqa: E402


def test_linhas_para_robo_usa_dados_normalizados_e_visao_do_cargo():
    pedidos = pd.DataFrame([{
        "id": "38", "nome": "  fulano   de tal exemplo ", "cpf_d": "10020030088", "telefone": "(11) 98765-4321",
        "cargo": "Vendedor(a) / Consultor(a) de Vendas", "cnpj_d": "11222333000181", "diretor": "Diretor Exemplo",
    }])
    regras_cargo = pd.DataFrame([{"cargo": "Vendedor(a) / Consultor(a) de Vendas",
                                  "visao": "Colaborador - Universidade Diniz", "qualificacao": "Funcionário"}])
    [linha] = abertura.linhas_para_robo(pedidos, regras_cargo)
    assert set(linha) == set(abertura.CAMPOS)
    assert linha["id_pedido"] == "38"
    assert linha["nome"] == "Fulano de Tal Exemplo"
    assert linha["telefone"] == "11987654321"
    assert linha["visao"] == "Colaborador - Universidade Diniz"


def test_chamado_por_pedido_so_considera_abertos(tmp_path, monkeypatch):
    arq = tmp_path / "chamados_abertos.csv"
    arq.write_text("data;id_pedido;chamado;situacao\n1;38;5000;aberto\n2;39;;incerto\n3;40;;erro\n",
                   encoding="utf-8-sig")
    monkeypatch.setattr(abertura, "ARQ_ABERTOS", arq)
    assert abertura.chamado_por_pedido() == {"38": "5000"}
