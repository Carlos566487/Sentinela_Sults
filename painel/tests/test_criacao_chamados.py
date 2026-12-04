"""Análise dos chamados de criação de usuário no painel (sem robô, sem SULTS; dados fictícios)."""
import pandas as pd

import config
from core import criacao_chamados as cc

CPF_NOVO, CPF_BASE = "52998224725", "11144477735"
BASE = pd.DataFrame([{"cpf": CPF_BASE, "nome": "Ciclano Silva", "login": "ciclano.silva", "cnpj": "45723174000110"}])
REGRAS = pd.DataFrame([{"cargo": "Vendedora", "visao": "x", "qualificacao": "Funcionário"}])


def chamado(**extra):
    return {"chamado": "3141", "onde": "fila", "status": "NEW", "leitura": "ok", "nome": "Fulano de Tal",
            "cpf": CPF_NOVO, "telefone": "(11) 98765-4321", "cargo": "Vendedora", "diretor": "Beltrano",
            "cnpj": "11222333000181", "visao": "Módulo Universidade Diniz"} | extra


def analisar(*chamados, ocupados=None, caixas=None):
    return cc.analisar(list(chamados), BASE, REGRAS, set(ocupados or ()), set(caixas or ()))


def test_novo_recebe_login_senha_de_5_letras_e_visao():
    a = analisar(chamado())[0]
    assert a["caminho"] == cc.NOVO
    assert a["login"] and a["senha"].endswith("#fulan") and a["visao"] == config.VISAO_PADRAO
    assert cc.item_para_robo(a)["celular"] == "11987654321"


def test_logins_nao_se_repetem_entre_chamados():
    a, b = analisar(chamado(), chamado(chamado="3142", cpf=CPF_BASE[:0] + "39053344705", nome="Fulano de Tal"))
    assert a["login"] != b["login"]


def test_cpf_invalido_vai_para_devolver_com_mensagem():
    a = analisar(chamado(cpf="12345678900"))[0]
    assert a["caminho"] == cc.DEVOLVER and "CPF" in a["mensagem"]


def test_ja_cadastrado_em_outra_loja_e_sem_caixa():
    a = analisar(chamado(cpf=CPF_BASE))[0]
    assert a["caminho"] == cc.JA_CADASTRADO
    assert (a["login_base"], a["mesma_loja"], a["tem_caixa"]) == ("ciclano.silva", False, False)
    assert "troca do vínculo aguarda" in a["observacao"]
    b = analisar(chamado(cpf=CPF_BASE, cnpj="45723174000110"), caixas={"ciclano.silva"})[0]
    assert (b["mesma_loja"], b["tem_caixa"]) == (True, True) and "nova senha" in b["observacao"]
    c = analisar(chamado(cpf=CPF_BASE, cnpj="45723174000110"))[0]
    assert "criar a caixa" in c["observacao"]


def test_visao_sem_correspondencia_outro_responsavel_e_aguardando():
    assert analisar(chamado(visao="Módulo Marketing"))[0]["caminho"] == cc.CONFERIR
    assert analisar(chamado(onde="outro"))[0]["caminho"] == cc.OUTRO
    assert analisar(chamado(status="AWAITING_REQUESTER"))[0]["caminho"] == cc.AGUARDANDO


def test_cpf_repetido_em_dois_chamados():
    _a, b = analisar(chamado(), chamado(chamado="3142"))
    assert b["caminho"] == cc.CONFERIR and "3141" in b["observacao"]


def test_item_para_robo_marca_o_caminho_e_a_loja():
    novo = cc.item_para_robo(analisar(chamado())[0])
    ja = cc.item_para_robo(analisar(chamado(cpf=CPF_BASE, cnpj="45723174000110"))[0])
    assert (novo["caminho"], ja["caminho"], ja["mesma_loja"], ja["login"]) == ("novo", "existente", "1", "ciclano.silva")


def test_texto_whatsapp_com_a_mesma_senha(monkeypatch):
    env = {"MENSAGEM_ATENDENTE": "Atendente Exemplo", "MENSAGEM_TELEFONE_SUPORTE": "+55 11 90000-0000"}
    monkeypatch.setattr(cc.robo, "ler_env_robo", lambda: env)
    a = analisar(chamado())[0]
    texto, aviso = cc.texto_whatsapp(a, {"email": f"{a['login']}@{config.DOMINIO_EMAIL}"})
    assert aviso == "" and texto.count(f"• Senha: {a['senha']}") == 2 and f"• Login: {a['login']}" in texto
    assert cc.whatsapp_configurado() and cc.item_para_robo(a, "whatsapp")["mensagem"] == "whatsapp"
    monkeypatch.setattr(cc.robo, "ler_env_robo", lambda: {})
    assert not cc.whatsapp_configurado()
