"""Cadastro pela tela no painel: tradução dos resultados do robô e linha do CSV (sem abrir navegador)."""
from core import cadastro_tela, sults


def test_traducao_dos_resultados():
    ok = sults._traduzir_tela({"situacao": "criado", "pessoa_id": "77"})
    assert ok.ok and ok.colaborador_id == "77"
    sem_id = sults._traduzir_tela({"situacao": "criado"})
    assert sem_id.colaborador_id == "tela"
    teste = sults._traduzir_tela({"situacao": "teste", "detalhe": "nada salvo"})
    assert teste.ok and teste.teste
    mapa = sults._traduzir_tela({"situacao": "nao_mapeado", "detalhe": "passo X"})
    assert not mapa.ok and "mapeamento" in mapa.mensagem
    na_sults = sults._traduzir_tela({"situacao": "ja_existe", "origem": "sults", "pessoa_id": "7902",
                                     "detalhe": "código 7902"})
    assert not na_sults.ok and "7902" in na_sults.mensagem and not na_sults.colaborador_id
    pelo_robo = sults._traduzir_tela({"situacao": "ja_existe", "origem": "registro", "pessoa_id": "77"})
    assert pelo_robo.ok and pelo_robo.colaborador_id == "77"


def test_linha_do_csv_leva_senha_e_unidade():
    linha = cadastro_tela.linha({"id_pedido": "CH1-L2", "nome": "A B", "cpf": "529.982.247-25",
                                 "telefone": "(11) 98765-4321", "cnpj": "11.222.333/0001-81", "unidade": "Loja",
                                 "cargo": "Gerente", "visao": "Gestor", "login": "A.B", "senha": "DF@2026#abcd",
                                 "qualificacao": "Funcionário"})
    assert linha["cpf"] == "52998224725" and linha["celular"] == "11987654321"
    assert linha["login"] == "a.b" and linha["email"].startswith("a.b@") and linha["senha"] == "DF@2026#abcd"
    assert set(linha) == set(cadastro_tela.CAMPOS)
