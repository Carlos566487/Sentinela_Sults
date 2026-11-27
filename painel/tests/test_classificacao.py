# -*- coding: utf-8 -*-
"""Testes da classificação dos chamados (core/classificacao_chamados.py). Rodar: python -m unittest -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import classificacao_chamados as cc  # noqa: E402

TI = {"id": 16, "name": "Tecnologia"}


def chamado(n, categoria, responsavel=None, status="NEW", dep=TI, subject="", aberto="2026-11-20T10:00:00Z"):
    return {"id": n, "category": {"name": categoria} if categoria else None,
            "assigneeUser": {"id": responsavel, "name": f"Pessoa {responsavel}"} if responsavel else None,
            "status": status, "inboundDepartment": dep, "subject": subject, "openedAt": aberto}


class TestAssunto(unittest.TestCase):

    def test_nomes_da_sults_caem_nos_grupos_do_print(self):
        casos = {
            " Solicitação de Criação de Usuário": "Criação de Usuário",
            "Solicitação de Criação de Acessos Via Planilha": "Criação de Acessos Via Planilha",
            " Solicitação de inativação de Usuário": "Inativação de Usuário",
            "Alteração de dados cadastrais": "Alteração de dados cadastrais",
            "Suporte e Dúvidas – Plataforma Sults": "Suporte e Dúvidas – Plataforma Sults",
            "Suporte e Dúvidas - Plataforma Sults": "Suporte e Dúvidas – Plataforma Sults",   # hífen comum
            "Solicitação de Acesso - Plataforma de vendas: ABcomex": "Solicitação de Acesso – Plataforma de vendas: ABcomex",
            "Dataweb": "Dataweb",
            "Solicitação de Inativação de Grupo de Usuários": cc.OUTROS,   # outro assunto, não confundir
            "Solicitação de Estorno": cc.OUTROS,
        }
        for nome, grupo in casos.items():
            self.assertEqual(cc.assunto_do_chamado({"category": {"name": nome}})[0], grupo, nome)

    def test_sem_assunto_usa_o_titulo(self):
        c = {"category": None, "subject": "Solicitação:  Solicitação de Criação de Usuário"}
        self.assertEqual(cc.assunto_do_chamado(c)[0], "Criação de Usuário")


class TestClassificacao(unittest.TestCase):

    def setUp(self):
        self.lista = [
            chamado(1, " Solicitação de Criação de Usuário", 57),
            chamado(2, " Solicitação de Criação de Usuário", None, aberto="2026-11-19T10:00:00Z"),
            chamado(3, " Solicitação de inativação de Usuário", 99, status="AWAITING_REQUESTER"),
            chamado(4, "Dataweb", 57, status="RESOLVED"),                                   # fechado: fora
            chamado(5, "Solicitação de Estorno", None, dep={"id": 10, "name": "Marketing"}),  # outro depto
            chamado(6, "Assunto novo", None),
        ]

    def test_situacao_assunto_e_totais(self):
        r = cc.classificar_chamados(self.lista, usuario_id="57")
        self.assertEqual(r["totais"], {"total": 4, "nao_assumido": 2, "recebido": 1, "outro_responsavel": 1})
        sit = {c["chamado"]: c["situacao"] for c in r["chamados"]}
        self.assertEqual(sit, {"1": "recebido", "2": "nao_assumido", "3": "outro_responsavel", "6": "nao_assumido"})
        self.assertEqual([c["chamado"] for c in r["chamados"]][0], "2")      # do mais antigo para o mais novo
        grupos = {g["assunto"]: g for g in r["por_assunto"]}
        self.assertEqual(list(grupos)[:7], cc.ASSUNTOS)                          # todos os assuntos, na ordem do print
        self.assertEqual((grupos["Criação de Usuário"]["recebido"], grupos["Criação de Usuário"]["nao_assumido"]), (1, 1))
        self.assertEqual(grupos["Dataweb"]["total"], 0)
        self.assertEqual(grupos[cc.OUTROS]["chamados"], ["6"])
        self.assertEqual(r["chamados"][-1]["status_texto"] if r["chamados"][-1]["chamado"] == "3" else
                         next(c for c in r["chamados"] if c["chamado"] == "3")["status_texto"], "Aguardando solicitante")

    def test_todos_os_departamentos(self):
        r = cc.classificar_chamados(self.lista, usuario_id=57, departamento=None)
        self.assertEqual(r["totais"]["total"], 5)
        self.assertEqual(r["departamento"], "Todos")

    def test_sem_outros_assuntos_nao_cria_a_linha(self):
        r = cc.classificar_chamados(self.lista[:3], usuario_id="57")
        self.assertNotIn(cc.OUTROS, [g["assunto"] for g in r["por_assunto"]])


if __name__ == "__main__":
    unittest.main()
