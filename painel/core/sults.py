"""Ponte entre o painel e o SULTS.

- ClienteSimulado: usado no preview. Não acessa o SULTS, só devolve sucesso/falha plausível.
- ClienteRobo: ponto de encaixe do robô real (o mesmo script da inativação já em finalização).
  Substitua os NotImplementedError pelas chamadas do script atual.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

import streamlit as st

import config


@dataclass
class Resultado:
    ok: bool
    mensagem: str


class ClienteSimulado:
    nome = "Simulação"

    def _pausa(self):
        time.sleep(random.uniform(0.15, 0.4))

    def criar_usuario(self, dados: dict) -> Resultado:
        self._pausa()
        if not dados.get("login"):
            return Resultado(False, "Login vazio")
        return Resultado(True, f"Usuário {dados['login']} criado (simulação)")

    def inativar_usuario(self, login: str) -> Resultado:
        self._pausa()
        if not login:
            return Resultado(False, "Usuário não localizado no SULTS")
        return Resultado(True, f"Usuário {login} inativado (simulação)")

    def redefinir_senha(self, login: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Senha de {login} redefinida (simulação)")

    def desbloquear(self, login: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Usuário {login} desbloqueado (simulação)")

    def atualizar_vinculo(self, login: str, cnpj: str, cargo: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Unidade/cargo de {login} atualizados (simulação)")


class ClienteRobo:
    """Conectar aqui o script de automação existente (Selenium/Playwright/API)."""

    nome = "Robô SULTS"

    def criar_usuario(self, dados: dict) -> Resultado:
        raise NotImplementedError("Ligar ao robô de criação")

    def inativar_usuario(self, login: str) -> Resultado:
        raise NotImplementedError("Ligar ao robô de inativação existente")

    def redefinir_senha(self, login: str) -> Resultado:
        raise NotImplementedError

    def desbloquear(self, login: str) -> Resultado:
        raise NotImplementedError

    def atualizar_vinculo(self, login: str, cnpj: str, cargo: str) -> Resultado:
        raise NotImplementedError


@st.cache_resource
def cliente():
    return ClienteSimulado() if config.MODO_SIMULACAO else ClienteRobo()


def executar(funcao, *args) -> Resultado:
    try:
        return funcao(*args)
    except NotImplementedError as erro:
        return Resultado(False, f"Integração ainda não ligada: {erro}")
    except Exception as erro:  # falha do robô não pode derrubar o painel
        return Resultado(False, f"Erro do robô: {erro}")
