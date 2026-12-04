# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Cliente da UAPI do cPanel (criar, suspender e excluir caixas de e-mail dos colaboradores em franquias.oticasdiniz.com.br).

    https://<servidor>:2083/execute/<Módulo>/<função>     Authorization: cpanel <usuário>:<TOKEN>

Garantias:
  - O token nunca aparece em log, print, exceção ou repr.
  - A senha vai no CORPO da requisição (POST), nunca na URL, e não aparece em log nem em exceção.
  - A decisão é pelo result.status (o cPanel responde HTTP 200 mesmo em falha).
  - Criar caixa NÃO é repetido em falha de rede/5XX (pode ter sido criada): levanta CpanelResultadoIncerto, e quem
    chama confere com caixa_existe() antes de qualquer nova tentativa.
"""
import logging
import re
import time

import requests

log = logging.getLogger(__name__)
QUOTA_ILIMITADA = 0


class CpanelErro(Exception):
    def __init__(self, mensagem: str, status: int | None = None):
        super().__init__(mensagem)
        self.status = status


class CpanelTokenInvalido(CpanelErro):
    pass


class CpanelIndisponivel(CpanelErro):
    pass


class CpanelResultadoIncerto(CpanelIndisponivel):
    """Falha de rede/5XX numa escrita: a caixa pode ter sido criada. Confira antes de repetir."""


class CpanelCaixaExistente(CpanelErro):
    pass


def login_valido(login: str) -> bool:
    """Parte local do e-mail aceita pelo painel: letras minúsculas, números, ponto, hífen e sublinhado."""
    return bool(re.fullmatch(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?", login or "")) and ".." not in login


class CpanelAPI:
    ESPERAS = (1, 2, 4)

    def __init__(self, url: str, usuario: str, token: str, dominio: str, timeout: float = 30, sessao=None,
                 dormir=time.sleep):
        if not (url and usuario and token and dominio):
            raise ValueError("cPanel não configurado: preencha CPANEL_FRANQUIAS_URL, _USUARIO, _TOKEN e _DOMINIO")
        self.base_url = url.rstrip("/") + "/execute"
        self.usuario = usuario
        self.dominio = dominio.lower()
        self.timeout = timeout
        self._dormir = dormir
        self._sessao = sessao or requests.Session()
        self._sessao.headers.update({"Authorization": f"cpanel {usuario}:{token}"})

    def __repr__(self) -> str:  # nunca mostra o token
        return f"CpanelAPI({self.base_url!r}, usuario={self.usuario!r}, dominio={self.dominio!r})"

    def _chamar(self, funcao: str, params: dict | None = None, escrever: bool = False):
        """GET (leitura) ou POST com o corpo em formulário (escrita: a senha nunca vai na URL)."""
        url = f"{self.base_url}/{funcao}"
        for tentativa in range(len(self.ESPERAS) + 1):
            status = None
            try:
                if escrever:
                    r = self._sessao.request("POST", url, data=params or {}, timeout=self.timeout)
                else:
                    r = self._sessao.request("GET", url, params=params or {}, timeout=self.timeout)
                status = r.status_code
            except requests.RequestException as erro:
                motivo = f"falha de rede ({type(erro).__name__})"
                if escrever:
                    raise CpanelResultadoIncerto(f"cPanel {funcao}: {motivo}; confira antes de repetir")
            else:
                if status in (401, 403):
                    raise CpanelTokenInvalido(f"cPanel {funcao}: HTTP {status} token inválido ou sem permissão", status)
                if 200 <= status < 300:
                    try:
                        corpo = r.json()
                        # /execute devolve {status, data, errors...}; a documentação mostra dentro de "result"
                        resultado = corpo.get("result", corpo) if isinstance(corpo, dict) else {}
                    except ValueError:
                        raise CpanelErro(f"cPanel {funcao}: resposta não é JSON (HTTP {status})", status)
                    if resultado.get("status") != 1:
                        erros = "; ".join(str(e) for e in (resultado.get("errors") or [])) or "falhou sem mensagem"
                        if "already exists" in erros.lower() or "já existe" in erros.lower()                                 or "existe" in erros.lower() and "conta" in erros.lower():
                            raise CpanelCaixaExistente(f"cPanel {funcao}: {erros}", status)
                        raise CpanelErro(f"cPanel {funcao}: {erros}", status)
                    return resultado.get("data")
                motivo = f"HTTP {status}"
                if status < 500:
                    raise CpanelErro(f"cPanel {funcao}: {motivo}", status)
                if escrever:
                    raise CpanelResultadoIncerto(f"cPanel {funcao}: {motivo}; confira antes de repetir", status)
            if tentativa < len(self.ESPERAS):
                log.warning("cPanel %s: %s; nova tentativa em %s s", funcao, motivo, self.ESPERAS[tentativa])
                self._dormir(self.ESPERAS[tentativa])
            else:
                raise CpanelIndisponivel(f"cPanel {funcao}: {motivo} após {len(self.ESPERAS) + 1} tentativas", status)

    # ------------------------------------------------------------------ leitura
    def listar_logins(self) -> set[str]:
        """Logins (parte antes do @) das caixas do domínio."""
        dados = self._chamar("Email/list_pops") or []
        sufixo = "@" + self.dominio
        return {c["email"][: -len(sufixo)].lower() for c in dados
                if str(c.get("email", "")).lower().endswith(sufixo)}

    def caixa_existe(self, login: str) -> bool:
        return login.lower() in self.listar_logins()

    def suspensao(self, login: str) -> dict | None:
        """{'login': bool, 'recebimento': bool} da caixa (Email/list_pops_with_disk), ou None se não existe."""
        email = f"{login.lower()}@{self.dominio}"
        for c in self._chamar("Email/list_pops_with_disk", {"domain": self.dominio}) or []:
            if str(c.get("email", "")).lower() == email:
                return {"login": bool(c.get("suspended_login")), "recebimento": bool(c.get("suspended_incoming"))}
        return None

    # ------------------------------------------------------------------ escrita
    def suspender_caixa(self, login: str) -> str:
        """INATIVA login@dominio sem apagar nada: bloqueia o acesso (suspend_login), o recebimento
        (suspend_incoming) e o envio (suspend_outgoing). Reversível pelo cPanel (unsuspend_*)."""
        login = (login or "").strip().lower()
        if not login_valido(login):
            raise ValueError(f"login de e-mail inválido: '{login}'")
        email = f"{login}@{self.dominio}"
        for funcao in ("Email/suspend_login", "Email/suspend_incoming", "Email/suspend_outgoing"):
            self._chamar(funcao, {"email": email}, escrever=True)
        return email

    def excluir_caixa(self, login: str) -> str:
        """Exclui login@dominio (POST /Email/delete_pop) SEM preservar as mensagens (sem flags=passwd).
        IRREVERSÍVEL. Quem chama confere antes que a caixa existe e é da pessoa certa, e depois que sumiu.
        Sem repetição em falha incerta (CpanelResultadoIncerto): confira com caixa_existe()."""
        login = (login or "").strip().lower()
        if not login_valido(login):
            raise ValueError(f"login de e-mail inválido: '{login}'")
        self._chamar("Email/delete_pop", {"email": login, "domain": self.dominio}, escrever=True)
        return f"{login}@{self.dominio}"

    def alterar_senha(self, login: str, senha: str) -> str:
        """Nova senha para login@dominio (Email/passwd_pop). POST: a senha vai no corpo, nunca na URL nem no log.
        Sem repetição em falha incerta (CpanelResultadoIncerto)."""
        login = (login or "").strip().lower()
        if not login_valido(login):
            raise ValueError(f"login de e-mail inválido: '{login}'")
        if len(senha or "") < 8:
            raise ValueError("senha provisória com menos de 8 caracteres")
        self._chamar("Email/passwd_pop", {"email": login, "domain": self.dominio, "password": senha}, escrever=True)
        return f"{login}@{self.dominio}"

    def criar_caixa(self, login: str, senha: str, quota=QUOTA_ILIMITADA) -> str:
        """Cria login@dominio (POST /Email/add_pop). Devolve o e-mail. Sem repetição em falha incerta."""
        login = (login or "").strip().lower()
        if not login_valido(login):
            raise ValueError(f"login de e-mail inválido: '{login}'")
        if len(senha or "") < 8:
            raise ValueError("senha provisória com menos de 8 caracteres")
        self._chamar("Email/add_pop", {"email": login, "domain": self.dominio, "password": senha,
                                       "quota": quota, "send_welcome_email": 0}, escrever=True)
        return f"{login}@{self.dominio}"
