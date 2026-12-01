# -*- coding: utf-8 -*-
"""
Testes do cadastro pela tela da SULTS (cadastro_tela.py). Nenhum teste abre o navegador nem acessa a SULTS.

    ..\\.venv\\Scripts\\python -m unittest tests.test_cadastro_tela -v
"""
import io
import logging
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest import mock

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

import cadastro_tela as ct  # noqa: E402

for _h in list(logging.getLogger().handlers):
    if isinstance(_h, logging.FileHandler):
        logging.getLogger().removeHandler(_h)

SENHA = "DF@2026#fula-X"
ITEM = {"id_pedido": "CH4567-L3", "nome": "Fulano de Tal", "cpf": "529.982.247-25", "celular": "11987654321",
        "email": "fulano.tal@franquias.oticasdiniz.com.br", "cnpj": "11222333000181", "unidade": "Loja A",
        "cargo": "Auxiliar de Loja", "visao": "Colaborador", "login": "fulano.tal", "senha": SENHA}


def sessao_falsa(abertas: list):
    @contextmanager
    def abrir():
        abertas.append(1)
        yield object()
    return abrir


def passos_mapeados(buscar="", falhar_em=None, chamados=None):
    """Substitui os passos por versões 'mapeadas' que só anotam a ordem."""
    chamados = [] if chamados is None else chamados

    def fazer(nome):
        def f(page, item):
            chamados.append(nome)
            if nome == falhar_em:
                raise RuntimeError(f"elemento não encontrado (senha {item['senha']})")
            if nome == "buscar_cpf":
                return buscar
            if nome == "confirmar":
                return "9876"
        return f
    return [(n, d, fazer(n)) for n, d, _f in ct.PASSOS], chamados


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(ct, "ARQ_CRIADOS", Path(self.tmp.name) / "c.csv"),
                  mock.patch.object(ct.ag, "print_tela")]
        for x in self.p:
            x.start()
        self.saida = io.StringIO()
        self.r = redirect_stdout(self.saida)
        self.r.__enter__()
        self.logs = []
        self.l = mock.patch.object(ct.log, "info", side_effect=lambda *a: self.logs.append(a[0] % a[1:]))
        self.l.start()

    def tearDown(self):
        self.l.stop()
        self.r.__exit__(None, None, None)
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def sem_senha(self):
        self.assertNotIn(SENHA, self.saida.getvalue())
        self.assertNotIn(SENHA, "\n".join(self.logs))
        if ct.ARQ_CRIADOS.exists():
            self.assertNotIn(SENHA, ct.ARQ_CRIADOS.read_text(encoding="utf-8-sig"))


class TestEmMapeamento(Base):
    def test_passo_nao_mapeado_vale_para_todos_e_nada_e_criado(self):
        abertas = []

        def nao_mapeado(page, item):
            raise ct.PassoNaoMapeado("abrir_cadastro")
        passos = [(n, d, nao_mapeado if n == "abrir_cadastro" else f) for n, d, f in ct.PASSOS]
        with mock.patch.object(ct, "PASSOS", passos):
            res = ct.cadastrar([ITEM, ITEM | {"id_pedido": "CH4567-L4", "cpf": "390.533.447-05"}], False,
                               sessao_falsa(abertas))
        self.assertEqual([r["situacao"] for r in res], ["nao_mapeado", "nao_mapeado"])
        self.assertIn("Abrir a tela de cadastro", res[0]["detalhe"])
        self.assertEqual(abertas, [1])  # o login no navegador foi feito (sessão aberta)
        self.assertFalse(ct.ARQ_CRIADOS.exists())
        self.sem_senha()

    def test_invalido_nao_abre_o_navegador(self):
        abertas = []
        res = ct.cadastrar([ITEM | {"nome": "Fulano", "senha": "curta"}], False, sessao_falsa(abertas))
        self.assertEqual(res[0]["situacao"], "invalido")
        self.assertIn("nome completo", res[0]["detalhe"])
        self.assertIn("senha", res[0]["detalhe"])
        self.assertEqual(abertas, [])


class TestMapeado(Base):
    def test_producao_cria_e_registra_sem_senha(self):
        passos, ordem = passos_mapeados()
        with mock.patch.object(ct, "PASSOS", passos):
            [r] = ct.cadastrar([ITEM], False, sessao_falsa([]))
        self.assertEqual((r["situacao"], r["pessoa_id"]), ("criado", "9876"))
        self.assertEqual(ordem[-2:], ["salvar", "confirmar"])
        self.assertEqual(ct.ja_criado("52998224725")["login"], "fulano.tal")
        self.sem_senha()

    def test_teste_nao_salva(self):
        passos, ordem = passos_mapeados()
        with mock.patch.object(ct, "PASSOS", passos):
            [r] = ct.cadastrar([ITEM], True, sessao_falsa([]))
        self.assertEqual(r["situacao"], "teste")
        self.assertNotIn("salvar", ordem)
        self.assertFalse(ct.ARQ_CRIADOS.exists())

    def test_cpf_existente_nao_duplica(self):
        passos, ordem = passos_mapeados(buscar="fulano.antigo")
        with mock.patch.object(ct, "PASSOS", passos):
            [r] = ct.cadastrar([ITEM], False, sessao_falsa([]))
        self.assertEqual(r["situacao"], "ja_existe")
        self.assertIn("fulano.antigo", r["detalhe"])
        self.assertNotIn("preencher_pessoa", ordem)

    def test_cpf_existente_na_sults_informa_nome_e_codigo(self):
        passos, ordem = passos_mapeados(buscar={"nome": "Fulano de Tal", "codigo": "7902"})
        with mock.patch.object(ct, "PASSOS", passos):
            [r] = ct.cadastrar([ITEM], False, sessao_falsa([]))
        self.assertEqual((r["situacao"], r["pessoa_id"], r["origem"]), ("ja_existe", "7902", "sults"))
        self.assertIn("código 7902", r["detalhe"])
        self.assertEqual(ordem, ["abrir_cadastro", "buscar_cpf"])
        self.assertFalse(ct.ARQ_CRIADOS.exists())

    def test_dado_invalido_na_tela_nao_salva_e_segue(self):
        chamados = []

        def cargo_ruim(page, item):
            chamados.append(item["id_pedido"])
            if item["id_pedido"] == "CH4567-L3":
                raise ct.DadoInvalido("cargo 'Astronauta' não encontrado")
        passos, ordem = passos_mapeados()
        passos = [(n, d, cargo_ruim if n == "vincular_unidade" else f) for n, d, f in passos]
        outro = ITEM | {"id_pedido": "CH4567-L4", "cpf": "390.533.447-05"}
        with mock.patch.object(ct, "PASSOS", passos):
            res = ct.cadastrar([ITEM, outro], False, sessao_falsa([]))
        self.assertEqual([r["situacao"] for r in res], ["invalido", "criado"])
        self.assertIn("Astronauta", res[0]["detalhe"])
        self.assertEqual(ordem.count("salvar"), 1)

    def test_repetir_nao_abre_de_novo(self):
        passos, _ = passos_mapeados()
        with mock.patch.object(ct, "PASSOS", passos):
            ct.cadastrar([ITEM], False, sessao_falsa([]))
            abertas = []
            [r] = ct.cadastrar([ITEM], False, sessao_falsa(abertas))
        self.assertEqual(r["situacao"], "ja_existe")
        self.assertEqual(abertas, [])

    def test_erro_num_item_segue_para_o_proximo_sem_senha(self):
        passos, _ = passos_mapeados(falhar_em="criar_login")
        outro = ITEM | {"id_pedido": "CH4567-L4", "cpf": "390.533.447-05"}
        with mock.patch.object(ct, "PASSOS", passos):
            res = ct.cadastrar([ITEM, outro], False, sessao_falsa([]))
        self.assertEqual([r["situacao"] for r in res], ["erro", "erro"])
        self.sem_senha()


class TestDadosDaPlanilha(unittest.TestCase):
    OPCOES = ["Selecione um cargo", "Vendedor (a)", "Gerente", "Gerente Regional", "Auxiliar administrativo",
              "Auxiliar de Loja", "Motorista", "Laboratório"]

    def test_cargo_da_planilha_vira_cargo_da_sults(self):
        casos = {"Vendedora": "Vendedor (a)", "VENDEDOR": "Vendedor (a)",
                 "Vendedor(a) / Consultor(a) de Vendas": "Vendedor (a)", "Gerente / Gerente de Loja": "Gerente",
                 "Auxiliar de loja": "Auxiliar de Loja", "laboratorio": "Laboratório"}
        for planilha, sults in casos.items():
            self.assertEqual(ct.escolher_cargo(planilha, self.OPCOES), sults, planilha)

    def test_cargo_inexistente_ou_ambiguo_para(self):
        with self.assertRaises(ct.DadoInvalido) as e:
            ct.escolher_cargo("Astronauta", self.OPCOES)
        self.assertIn("Astronauta", str(e.exception))
        with self.assertRaises(ct.DadoInvalido) as e:
            ct.escolher_cargo("Auxiliar", self.OPCOES)
        self.assertIn("Auxiliar de Loja", str(e.exception))

    def test_celular_e_email_obrigatorios(self):
        erros = ct.problemas(ITEM | {"celular": "1234", "email": ""})
        self.assertIn("celular inválido (DDD + número)", erros)
        self.assertIn("e-mail vazio", erros)
        self.assertEqual(ct.problemas(ITEM), [])

    def test_cnpj_formatado(self):
        self.assertEqual(ct.formatar_cnpj("11222333000181"), "11.222.333/0001-81")


if __name__ == "__main__":
    unittest.main()
