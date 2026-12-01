"""Ponte entre o painel e o SULTS.

Modos do cadastro (escolhidos na página Cadastro de colaboradores):
- "simulacao" (rótulo "Manual"): ClienteSimulado. A pessoa e o login são criados na tela da SULTS pela equipe; o
  painel só registra o atendimento (e, ao concluir o cadastro, encerra os chamados pelo robô).
- "teste":     ClienteRobo(modo_teste=True). O robô valida cada linha e resolve unidade e cargo, sem criar nada.
- "producao":  ClienteRobo(modo_teste=False). Cadastro REAL da pessoa pela API v2 (POST /empresa/user/add).

Meio do cadastro (Teste/Produção), v3.8:
- "tela": ClienteTela. O robô abre o Edge e cadastra pela tela da SULTS: pessoa, vínculo, login, senha e visão
          (robo/cadastro_tela.py), mapeado em 29/11/2026. CPF que já existe na SULTS não é alterado.
- "api":  ClienteRobo. Só a PESSOA (o login e a visão de acesso não fazem parte do endpoint da API). Depende do
          módulo Empresas liberado no token (hoje responde 502/404).
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

import streamlit as st

from core import cadastro_colaboradores as cadastro
from core import cadastro_tela
from core import fontes
from core import validacao as v

MODOS = {"simulacao": "Manual", "teste": "Teste", "producao": "Produção"}
MEIOS = {"tela": "Pela tela", "api": "Pela API"}


@dataclass
class Resultado:
    ok: bool
    mensagem: str
    teste: bool = False          # True = validado sem criar nada (não muda o status do pedido)
    colaborador_id: str = ""     # id do colaborador na SULTS, quando cadastrado


class ClienteSimulado:
    nome = "Manual"

    def _pausa(self):
        time.sleep(random.uniform(0.15, 0.4))

    def criar_usuario(self, dados: dict) -> Resultado:
        self._pausa()
        if not dados.get("login"):
            return Resultado(False, "Login vazio")
        return Resultado(True, f"Usuário {dados['login']} registrado (feito na tela da SULTS)")

    def criar_usuarios(self, lista: list[dict], ao_resultado=None) -> list[Resultado]:
        saida = []
        for d in lista:
            saida.append(self.criar_usuario(d))
            if ao_resultado:
                ao_resultado(d, saida[-1])
        return saida

    def inativar_usuario(self, login: str) -> Resultado:
        self._pausa()
        if not login:
            return Resultado(False, "Usuário não localizado no SULTS")
        return Resultado(True, f"Usuário {login} inativado (registrado; feito na tela da SULTS)")

    def redefinir_senha(self, login: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Senha de {login} redefinida (registrado; feito na tela da SULTS)")

    def desbloquear(self, login: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Usuário {login} desbloqueado (registrado; feito na tela da SULTS)")

    def atualizar_vinculo(self, login: str, cnpj: str, cargo: str) -> Resultado:
        self._pausa()
        return Resultado(True, f"Unidade/cargo de {login} atualizados (registrado; feito na tela da SULTS)")


def _traduzir(r: dict) -> Resultado:
    """Resultado do robô (cadastro_colaboradores.py) -> Resultado do painel."""
    sit, ident, det = r.get("situacao"), r.get("colaborador_id", ""), r.get("detalhe", "")
    if sit == "criado":
        return Resultado(True, f"Colaborador cadastrado na SULTS (id {ident}). Login e visão de acesso: "
                               "configure na SULTS.", colaborador_id=ident)
    if sit == "ja_criado":
        return Resultado(True, f"Já estava cadastrado na SULTS (id {ident}): {det}", colaborador_id=ident)
    if sit == "teste":
        afil = (r.get("corpo") or {}).get("affiliation", {})
        return Resultado(True, f"Teste OK: cadastro validado (unidade {afil.get('companyId')}, cargo "
                               f"{afil.get('jobTitleId')}, vínculo {afil.get('type')}). Nada foi criado.", teste=True)
    rotulo = {"invalido": "Dados a corrigir", "incerto": "Sem resposta da SULTS (conferir antes de repetir)",
              "erro": "Recusado pela SULTS"}.get(sit, sit or "Falha")
    return Resultado(False, f"{rotulo}: {det}")


class ClienteRobo:
    """Cadastro real (ou Teste) pelo robô do projeto, via API v2 do SULTS."""

    def __init__(self, modo_teste: bool):
        self.modo_teste = modo_teste
        self.nome = "Robô SULTS (teste)" if modo_teste else "Robô SULTS"

    def criar_usuarios(self, lista: list[dict], ao_resultado=None) -> list[Resultado]:
        """Uma única execução do robô para a lista toda. Devolve um Resultado por item, na mesma ordem."""
        ok, motivo = cadastro.disponivel()
        if not ok:
            return [Resultado(False, f"Cadastro real indisponível: {motivo}") for _ in lista]
        por_cpf = {}

        def ao_res(r):
            if r.get("cpf"):
                por_cpf.setdefault(r["cpf"], _traduzir(r))
                if ao_resultado:
                    dados = next((d for d in lista if v.so_digitos(d.get("cpf")) == r["cpf"]), {})
                    ao_resultado(dados, por_cpf[r["cpf"]])

        _log, res, fim = cadastro.cadastrar(lista, self.modo_teste, ao_res, fontes.codigos_unidades())
        falha_geral = next((r.get("motivo") for r in res if r.get("ok") is False and r.get("motivo")), "")
        padrao = Resultado(False, falha_geral or fim.get("mensagem") or "sem resposta do robô")
        return [por_cpf.get(v.so_digitos(d.get("cpf")), padrao) for d in lista]

    def criar_usuario(self, dados: dict) -> Resultado:
        return self.criar_usuarios([dados])[0]

    def inativar_usuario(self, login: str) -> Resultado:
        raise NotImplementedError("a inativação é feita na página Inativação de usuário")

    def redefinir_senha(self, login: str) -> Resultado:
        raise NotImplementedError("redefinição de senha ainda é feita na SULTS")

    def desbloquear(self, login: str) -> Resultado:
        raise NotImplementedError("desbloqueio ainda é feito na SULTS")

    def atualizar_vinculo(self, login: str, cnpj: str, cargo: str) -> Resultado:
        raise NotImplementedError("mudança de loja/cargo ainda é feita na SULTS")


def _traduzir_tela(r: dict) -> Resultado:
    """Resultado do robô de tela (cadastro_tela.py) -> Resultado do painel."""
    sit, det = r.get("situacao"), r.get("detalhe", "")
    if sit == "criado":
        return Resultado(True, "Pessoa e login criados pela tela da SULTS"
                         + (f" (id {r['pessoa_id']})" if r.get("pessoa_id") else "") + ".",
                         colaborador_id=r.get("pessoa_id") or "tela")
    if sit == "ja_existe":
        if r.get("origem") == "sults":  # a pessoa já estava na SULTS: o robô não mexe, a equipe confere
            return Resultado(False, f"CPF já cadastrado na SULTS: {det}")
        return Resultado(True, f"Já cadastrado pelo robô: {det}", colaborador_id=r.get("pessoa_id") or "tela")
    if sit == "teste":
        return Resultado(True, f"Teste OK: {det}", teste=True)
    rotulo = {"invalido": "Dados a corrigir", "nao_mapeado": "Cadastro pela tela em mapeamento",
              "erro": "Erro na tela da SULTS"}.get(sit, sit or "Falha")
    return Resultado(False, f"{rotulo}: {det}")


class ClienteTela(ClienteRobo):
    """Cadastro pela tela da SULTS: o robô abre o Edge e faz pessoa, vínculo, login, senha e visão."""

    def __init__(self, modo_teste: bool):
        super().__init__(modo_teste)
        self.nome = "Robô na tela da SULTS" + (" (teste)" if modo_teste else "")

    def criar_usuarios(self, lista: list[dict], ao_resultado=None) -> list[Resultado]:
        ok, motivo = cadastro_tela.disponivel()
        if not ok:
            return [Resultado(False, f"Cadastro pela tela indisponível: {motivo}") for _ in lista]
        por_cpf = {}

        def ao_res(r):
            if r.get("cpf"):
                por_cpf.setdefault(r["cpf"], _traduzir_tela(r))
                if ao_resultado:
                    dados = next((d for d in lista if v.so_digitos(d.get("cpf")) == r["cpf"]), {})
                    ao_resultado(dados, por_cpf[r["cpf"]])

        _log, res, fim = cadastro_tela.cadastrar(lista, self.modo_teste, ao_res)
        falha_geral = next((r.get("motivo") for r in res if r.get("ok") is False and r.get("motivo")), "")
        padrao = Resultado(False, falha_geral or fim.get("mensagem") or "sem resposta do robô")
        return [por_cpf.get(v.so_digitos(d.get("cpf")), padrao) for d in lista]


@st.cache_resource
def cliente(modo: str = "simulacao", meio: str = "tela"):
    if modo in ("producao", "teste"):
        return (ClienteTela if meio == "tela" else ClienteRobo)(modo_teste=modo == "teste")
    return ClienteSimulado()


def modo_padrao() -> str:
    return "teste" if cadastro_tela.disponivel()[0] or cadastro.disponivel()[0] else "simulacao"


def meio_atual() -> str:
    return st.session_state.get("cad_meio_w") or "tela"


def escolher_modo(chave: str = "cad_modo_w"):
    """Controle do cadastro da pessoa: modo (Manual / Teste / Produção) e, fora do Manual, o meio (tela ou API)."""
    st.session_state.setdefault("cad_modo", modo_padrao())
    modo = st.segmented_control(
        "Cadastro da pessoa na SULTS", list(MODOS), format_func=MODOS.get, key=chave,
        default=st.session_state.cad_modo,
        help="Manual: a equipe cria a pessoa e o login na tela da SULTS. Teste: o robô confere cada linha sem criar "
             "nada. Produção: o robô cadastra de verdade, pela tela da SULTS ou pela API."
    ) or st.session_state.cad_modo
    meio = "tela"
    if modo != "simulacao":
        meio = st.segmented_control(
            "Cadastrar", list(MEIOS), format_func=MEIOS.get, key="cad_meio_w", default="tela",
            help="Pela tela: o robô abre o Edge e faz pessoa, loja, cargo, login, senha e visão. "
                 "Pela API: só a pessoa; depende do módulo Empresas liberado no token.") or "tela"
        ok, motivo = (cadastro_tela if meio == "tela" else cadastro).disponivel()
        if not ok:
            st.caption(f":red[:material/link_off: {MEIOS[meio]} indisponível: {motivo}. Seguindo no Manual.]")
            modo = "simulacao"
        elif meio == "tela":
            st.caption(":material/desktop_windows: **Pela tela:** o robô abre o Edge e preenche o cadastro rápido "
                       "da SULTS com os dados da planilha. Não mexa na janela enquanto ele trabalha.")
        else:
            st.caption(":orange[:material/cloud_off: **Pela API:** o módulo Empresas ainda não está liberado no "
                       "token; o cadastro pode falhar. Cria só a pessoa (login e senha na SULTS).]")
    if modo == "producao":
        st.caption(":red[:material/warning: **Produção:** cria de verdade na SULTS.]")
    elif modo == "teste":
        st.caption(":blue[:material/science: **Teste:** confere e, pela tela, preenche sem salvar.]")
    else:
        st.caption(":material/edit_note: **Manual:** a equipe cria na tela da SULTS; o painel registra e encerra.")
    st.session_state.cad_modo = modo
    return modo, cliente(modo, meio)


def executar(funcao, *args) -> Resultado:
    try:
        return funcao(*args)
    except NotImplementedError as erro:
        return Resultado(False, f"Ainda não automatizado: {erro}")
    except Exception as erro:  # falha do robô não pode derrubar o painel
        return Resultado(False, f"Erro do robô: {erro}")
