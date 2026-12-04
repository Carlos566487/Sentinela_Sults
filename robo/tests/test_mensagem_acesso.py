# -*- coding: utf-8 -*-
"""Modelo "mensagem-de-fechamento-de-chamado" (WhatsApp): regras do padrão, com dados fictícios."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import criacao_usuario as cu  # noqa: E402
import mensagem_acesso as m  # noqa: E402

ENV = {"MENSAGEM_ATENDENTE": "Atendente Exemplo", "MENSAGEM_TELEFONE_SUPORTE": "+55 11 90000-0000"}
SENHA = "DF@2026#fulan"


def gerar(**troca):
    dados = {"nome": "Fulano de Tal", "email": "fulano.tal@franquias.exemplo.com.br", "senha_email": SENHA,
             "usuario_sults": "fulano.tal", "senha_sults": SENHA} | troca
    return m.gerar(env=ENV, **dados)


class TestModelo(unittest.TestCase):
    def test_linhas_do_modelo_e_credenciais_intactas(self):
        texto, aviso = gerar()
        self.assertEqual(aviso, "")
        linhas = texto.splitlines()
        self.assertEqual(linhas[0], "👋 Olá, *Fulano de Tal*! Tudo bem?")
        self.assertIn("Sou Atendente Exemplo, do time de TI da Diniz Franchising.", texto)
        for item in ("• E-mail: fulano.tal@franquias.exemplo.com.br", f"• Senha: {SENHA}", "• Login: fulano.tal",
                     f"• Acesse: {m.URL_WEBMAIL}", f"• Acesse: {m.URL_SULTS}"):
            self.assertIn(item, linhas)                         # cada item na própria linha, começando com "• "
        self.assertEqual(sum(l == f"• Senha: {SENHA}" for l in linhas), 2)
        self.assertTrue(linhas[-1].endswith("pelo telefone +55 11 90000-0000."))
        self.assertTrue(all(l == l.rstrip() for l in linhas))   # sem espaço no fim das linhas
        self.assertNotRegex(texto, r"\{[A-Z_]+\}")             # nenhum campo do modelo ficou sem trocar

    def test_cada_url_uma_vez_em_texto_simples(self):
        texto, _ = gerar()
        for url in (m.URL_WEBMAIL, m.URL_SULTS, m.URL_TUTORIAL):
            self.assertEqual(texto.count(url), 1)
        self.assertEqual(texto.count("http"), 3)
        self.assertNotIn("](", texto)

    def test_senha_com_chaves_nao_quebra(self):
        texto, _ = gerar(senha_email="a{NOME}b", senha_sults="a{NOME}b")
        self.assertIn("• Senha: a{NOME}b", texto)

    def test_dado_ausente_nao_gera(self):
        texto, aviso = gerar(senha_sults="", usuario_sults=" ")
        self.assertEqual(texto, "")
        self.assertEqual(aviso, "⚠️ Mensagem não gerada para Fulano de Tal: falta USUARIO_SULTS, SENHA_SULTS.")
        self.assertIn("colaborador sem nome", gerar(nome="")[1])
        self.assertIn("MENSAGEM_TELEFONE_SUPORTE", m.gerar("A B", "e", "s", "u", "s", env={})[1])

    def test_sem_atendente_a_mensagem_sai_sem_nome(self):
        texto, aviso = m.gerar("Fulano de Tal", "e@x.com", "s3nha!", "fulano", "s3nha!",
                               env={"MENSAGEM_TELEFONE_SUPORTE": "+55 11 90000-0000"})
        self.assertEqual(aviso, "")
        self.assertIn("Sou do time de TI da Diniz Franchising. Vou te acompanhar", texto)
        self.assertNotIn("{ATENDENTE}", texto)

    def test_html_preserva_as_linhas(self):
        texto, _ = gerar()
        html = m.para_html(texto)
        self.assertEqual(html.count("<p>"), len(texto.splitlines()))
        self.assertIn("<p><br></p>", html)


class TestNoChamado(unittest.TestCase):
    ITEM = {"chamado": "3141", "nome": "Fulano de Tal", "login": "fulano.tal", "senha": SENHA, "mensagem": "whatsapp"}

    def test_resposta_do_chamado_usa_o_modelo(self):
        with mock.patch.dict("os.environ", ENV):
            html = cu.mensagem_criado(self.ITEM, "fulano.tal@franquias.exemplo.com.br")
            previa = cu.mensagem_criado(self.ITEM, "fulano.tal@franquias.exemplo.com.br", mascarar=True)
        self.assertIn("SEUS DADOS DE ACESSO", html)
        self.assertIn(f"• Senha: {SENHA}", html)
        self.assertNotIn(SENHA, previa)

    def test_sem_configuracao_volta_a_mensagem_padrao(self):
        with mock.patch.dict("os.environ", {"MENSAGEM_ATENDENTE": "", "MENSAGEM_TELEFONE_SUPORTE": ""}):
            html = cu.mensagem_criado(self.ITEM, "fulano.tal@franquias.exemplo.com.br")
        self.assertNotIn("SEUS DADOS DE ACESSO", html)
        self.assertIn("fulano.tal", html)


if __name__ == "__main__":
    unittest.main()
