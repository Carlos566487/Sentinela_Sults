"""Painel -> robô: cadastro real de colaboradores (sem acessar a SULTS)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import cadastro_colaboradores as cadastro  # noqa: E402
from core import fontes, regras, sults  # noqa: E402

DADOS = dict(id_pedido="38", nome="Fulano de Tal Exemplo", cpf="100.200.300-88", telefone="(11) 98765-4321",
             cnpj="11.222.333/0001-81", cargo="Vendedor(a) / Consultor(a) de Vendas", login="Fulano.Exemplo",
             email="pessoal@gmail.com", qualificacao="Funcionário", job_title_id="54")


def test_linha_usa_so_email_corporativo_e_codigo_da_loja():
    linha = cadastro.linha_do_cadastro(DADOS, {"11222333000181": "618"})
    assert set(linha) == set(cadastro.CAMPOS)
    assert linha["email"] == "fulano.exemplo@franquias.oticasdiniz.com.br"  # nunca o pessoal do Forms
    assert linha["unidade_id"] == "618"
    assert (linha["cpf"], linha["celular"], linha["cnpj"]) == ("10020030088", "11987654321", "11222333000181")
    assert (linha["job_title_id"], linha["tipo"]) == ("54", "Funcionário")


def test_linha_sem_codigo_da_loja_fica_vazia_para_o_robo_explicar():
    assert cadastro.linha_do_cadastro(DADOS, {})["unidade_id"] == ""


def test_codigo_do_cargo_vem_das_regras():
    r = pd.DataFrame([{"cargo": "Caixa / Operador(a) de Caixa", "visao": "", "qualificacao": "", "job_title_id": "60"}])
    assert regras.codigo_do_cargo("caixa / operador(a) de caixa", r) == "60"
    assert regras.codigo_do_cargo("Outro", r) == ""


def test_traducao_dos_resultados_do_robo():
    ok = sults._traduzir({"situacao": "criado", "colaborador_id": "846"})
    assert ok.ok and not ok.teste and ok.colaborador_id == "846"
    t = sults._traduzir({"situacao": "teste", "corpo": {"affiliation": {"companyId": 618, "jobTitleId": 54,
                                                                         "type": "EMPLOYEE"}}})
    assert t.ok and t.teste and "618" in t.mensagem
    ruim = sults._traduzir({"situacao": "invalido", "detalhe": "CPF inválido"})
    assert not ruim.ok and "CPF inválido" in ruim.mensagem


def test_codigos_unidades_le_listas_separadas_por_virgula(tmp_path, monkeypatch):
    arq = tmp_path / "Base.xlsx"
    pd.DataFrame({"Unidade ID": ["618", "700,701", "800"],
                  "CNPJ": ["11222333000181", "45723174000110,19131243000197", "11222333000181"]}).to_excel(arq,
                                                                                                         index=False)
    m = fontes._ler_codigos_unidades.__wrapped__(str(arq), 0)
    assert m == {"45723174000110": "700", "19131243000197": "701"}  # CNPJ com 2 códigos (618 e 800) é descartado


def test_email_configurado_e_logins_do_cpanel(tmp_path, monkeypatch):
    from core import abertura_chamados as abertura
    from core import robo_inativacao as robo
    monkeypatch.setattr(robo, "ler_env_robo", lambda: {"CPANEL_FRANQUIAS_URL": "https://x:2083",
                                                       "CPANEL_FRANQUIAS_USUARIO": "conta", "CPANEL_FRANQUIAS_TOKEN": ""})
    assert not abertura.email_configurado()
    monkeypatch.setattr(robo, "ler_env_robo", lambda: {"CPANEL_FRANQUIAS_URL": "https://x:2083",
                                                       "CPANEL_FRANQUIAS_USUARIO": "conta", "CPANEL_FRANQUIAS_TOKEN": "t"})
    assert abertura.email_configurado()
    arq = tmp_path / "logins.csv"
    monkeypatch.setattr(abertura, "ARQ_LOGINS_EMAIL", arq)
    assert abertura.logins_email() == set()
    arq.write_text("login\nAna.Souza\nbruno.lima\n", encoding="utf-8-sig")
    assert abertura.logins_email() == {"ana.souza", "bruno.lima"}
