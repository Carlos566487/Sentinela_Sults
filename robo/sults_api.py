# -*- coding: utf-8 -*-
"""
Cliente da API v2 do SULTS (Chamados) usado pelo Sentinela_Sults (agente de inativação).

O que este módulo faz (detalhes em docs/API_SULTS.md):
  - listar_chamados(**filtros)  -> GET  /api/v2/chamados/ticket/list (já percorre todas as páginas)
  - timeline(ticket_id)         -> GET  /api/v2/chamados/ticket/timeline-event/list
  - adicionar_interacao(...)    -> POST /api/v2/chamados/ticket/comment/add
  - concluir(ticket_id)         -> PUT  /api/v2/chamados/ticket/conclude

Regras da API respeitadas aqui:
  - Cabeçalho "Authorization: <token v2>" SEM a palavra "Bearer".
  - Limite de 2 requisições/s por IP: pausa mínima de 0,5 s entre chamadas.
  - 429 (corpo em HTML, sem Retry-After) e 5XX: espera 1 s, 2 s, 4 s e 8 s e tenta de novo.
  - 400, 401 e 404: NUNCA repete (o erro não se resolve sozinho).
  - A decisão é sempre pelo status HTTP, nunca pelo texto da mensagem de erro.

SEGURANÇA: o token fica apenas no cabeçalho da sessão HTTP. Ele nunca é escrito em log, print,
mensagem de exceção ou repr() deste objeto.
"""

import html
import json
import logging
import re
import time
import unicodedata

import requests

log = logging.getLogger("sentinela-sults.api")

URL_PADRAO = "https://api.sults.com.br"
STATUS_INTERACAO = {"NEW", "IN_PROGRESS", "AWAITING_REQUESTER", "AWAITING_ASSIGNEE", "RESOLVED"}  # CLOSED não é aceito


# ---------------------------------------------------------------------------
# Exceções
# ---------------------------------------------------------------------------
class ApiErro(Exception):
    """Erro genérico da API. Guarda o status HTTP e a rota (nunca o token)."""

    def __init__(self, mensagem: str, status: int | None = None, rota: str = ""):
        super().__init__(mensagem)
        self.status = status
        self.rota = rota


class ApiTokenInvalido(ApiErro):
    """401: token v2 ausente, inválido ou de outra versão (v1)."""


class ApiErroValidacao(ApiErro):
    """400: algum campo enviado é inválido (a API aponta um campo por vez)."""


class ApiNaoEncontrado(ApiErro):
    """404: recurso inexistente ou desabilitado."""


class ApiIndisponivel(ApiErro):
    """429/5XX (ou falha de rede) mesmo depois de todas as tentativas."""


# ---------------------------------------------------------------------------
# Cliente
# ---------------------------------------------------------------------------
class SultsAPI:
    ESPERAS = (1, 2, 4, 8)  # segundos de espera entre as tentativas no 429/5XX
    POR_PAGINA = 100        # a v2 devolve no máximo 100 itens por página

    def __init__(self, token: str, usuario_id, base_url: str = URL_PADRAO, intervalo: float = 0.5,
                 timeout: float = 30, sessao=None, dormir=time.sleep, relogio=time.monotonic):
        if not token:
            raise ValueError("Token da API vazio: preencha SULTS_API_TOKEN no .env")
        self.base_url = (base_url or URL_PADRAO).rstrip("/")
        self.usuario_id = int(usuario_id)
        self.intervalo = intervalo
        self.timeout = timeout
        self._dormir = dormir
        self._relogio = relogio
        self._ultima = None  # momento da última requisição (controle de ritmo)
        self._sessao = sessao or requests.Session()
        self._sessao.headers.update({"Authorization": token, "Accept": "application/json"})

    def __repr__(self) -> str:  # nunca mostra o token
        return f"SultsAPI(base_url={self.base_url!r}, usuario_id={self.usuario_id}, token=***)"

    # ------------------------------------------------------------------ infraestrutura
    def _respeitar_ritmo(self) -> None:
        """Garante pelo menos `intervalo` segundos entre duas requisições (limite de 2 req/s)."""
        if self._ultima is not None:
            falta = self.intervalo - (self._relogio() - self._ultima)
            if falta > 0:
                self._dormir(falta)
        self._ultima = self._relogio()

    @staticmethod
    def _mensagem_erro(resposta) -> str:
        """Texto de {"error": "..."} para o log (só informativo; a decisão é pelo status)."""
        try:
            dados = resposta.json()
            return str(dados.get("error", ""))[:200] if isinstance(dados, dict) else ""
        except ValueError:
            return ""  # 429 vem em HTML: não faz parse

    def _requisitar(self, metodo: str, rota: str, params: dict | None = None, corpo: dict | None = None):
        url = f"{self.base_url}{rota}"
        cabecalhos, dados = {}, None
        if corpo is not None:
            cabecalhos["Content-Type"] = "application/json;charset=UTF-8"
            dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        descricao = f"{metodo} {rota}"  # o que aparece em logs e erros (sem token, sem query)

        for tentativa in range(len(self.ESPERAS) + 1):
            self._respeitar_ritmo()
            status = None
            try:
                resposta = self._sessao.request(metodo, url, params=params, data=dados, headers=cabecalhos,
                                                timeout=self.timeout)
                status = resposta.status_code
            except requests.RequestException as erro:
                motivo = f"falha de rede ({type(erro).__name__})"
            else:
                if 200 <= status < 300:
                    return resposta
                if status == 401:
                    raise ApiTokenInvalido(f"{descricao}: 401 token v2 inválido ou ausente", 401, rota)
                if status == 400:
                    raise ApiErroValidacao(f"{descricao}: 400 {self._mensagem_erro(resposta)}".strip(), 400, rota)
                if status == 404:
                    raise ApiNaoEncontrado(f"{descricao}: 404 recurso não encontrado", 404, rota)
                if status != 429 and status < 500:
                    raise ApiErro(f"{descricao}: HTTP {status} {self._mensagem_erro(resposta)}".strip(), status, rota)
                motivo = "429 limite de requisições" if status == 429 else f"HTTP {status}"

            if tentativa < len(self.ESPERAS):
                espera = self.ESPERAS[tentativa]
                log.warning("API %s: %s; nova tentativa em %s s", descricao, motivo, espera)
                self._dormir(espera)
            else:
                raise ApiIndisponivel(f"{descricao}: {motivo} após {len(self.ESPERAS) + 1} tentativas", status, rota)
        raise ApiIndisponivel(f"{descricao}: sem resposta", None, rota)  # (não deve chegar aqui)

    # ------------------------------------------------------------------ chamados
    @staticmethod
    def montar_filtros(**filtros) -> dict:
        """Monta os parâmetros da listagem: ignora vazios e junta listas com vírgula.
        Ex.: status=["NEW", "IN_PROGRESS"] -> {"status": "NEW,IN_PROGRESS"}"""
        params = {}
        for chave, valor in filtros.items():
            if valor is None or valor == "" or valor == [] or valor == ():
                continue
            if isinstance(valor, (list, tuple, set)):
                valor = ",".join(str(v) for v in valor)
            params[chave] = valor
        return params

    def listar_chamados(self, **filtros) -> list[dict]:
        """Lista chamados percorrendo as páginas (page=0, 1, 2...) até a resposta vir vazia."""
        params = self.montar_filtros(**filtros)
        params.pop("page", None)
        todos, pagina = [], 0
        while True:
            resposta = self._requisitar("GET", "/api/v2/chamados/ticket/list", params=params | {"page": pagina})
            itens = resposta.json() or []
            if not itens:
                break
            todos.extend(itens)
            if len(itens) < self.POR_PAGINA:  # última página incompleta: não precisa pedir a próxima
                break
            pagina += 1
        log.info("API: %d chamado(s) listados (%d página(s))", len(todos), pagina + 1)
        return todos

    def obter_chamado(self, ticket_id) -> dict | None:
        """Um chamado pelo nº (ou None se não estiver entre os abertos)."""
        itens = self.listar_chamados(id=int(ticket_id))
        return itens[0] if itens else None

    def timeline(self, ticket_id) -> list[dict]:
        resposta = self._requisitar("GET", "/api/v2/chamados/ticket/timeline-event/list",
                                    params={"ticketId": int(ticket_id)})
        return resposta.json() or []

    def adicionar_interacao(self, ticket_id, html_mensagem: str, privada: bool, status: str | None = None):
        """Registra uma interação no chamado. Devolve o id da interação."""
        corpo = {"ticketId": int(ticket_id), "actionUserId": self.usuario_id, "messageHtml": html_mensagem,
                 "private": bool(privada)}
        if status:
            if status not in STATUS_INTERACAO:
                raise ValueError(f"status '{status}' não é aceito em comment/add (use {sorted(STATUS_INTERACAO)})")
            corpo["status"] = status
        resposta = self._requisitar("POST", "/api/v2/chamados/ticket/comment/add", corpo=corpo)
        try:
            return (resposta.json() or {}).get("id")
        except ValueError:
            return None

    def concluir(self, ticket_id) -> None:
        self._requisitar("PUT", "/api/v2/chamados/ticket/conclude",
                         corpo={"ticketId": int(ticket_id), "actionUserId": self.usuario_id})


# ---------------------------------------------------------------------------
# Leitura do formulário do chamado a partir do messageHtml
# ---------------------------------------------------------------------------
def html_para_texto(conteudo: str) -> str:
    """Remove as tags HTML mantendo as quebras de linha (<br>, </p>, </div>...)."""
    texto = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|b|strong)>", "\n", conteudo or "")
    texto = re.sub(r"<[^>]+>", "", texto)
    texto = html.unescape(texto).replace("\xa0", " ")
    return "\n".join(l.strip() for l in texto.splitlines() if l.strip())


def _chave(texto: str) -> str:
    """Minúsculas, sem acentos, sem ':' no fim e espaços simples (para comparar rótulos)."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().rstrip(":").strip().lower()


def extrair_campo(conteudo_html: str, rotulo: str) -> str:
    """Valor logo depois do rótulo. Ex.: '<b>CPF do colaborador</b><br>10020030088' -> '10020030088'.
    Aceita também 'CPF do colaborador: 10020030088' na mesma linha."""
    alvo = _chave(rotulo)
    linhas = html_para_texto(conteudo_html).splitlines()
    for i, linha in enumerate(linhas):
        if _chave(linha) == alvo:
            return linhas[i + 1].strip() if i + 1 < len(linhas) else ""
        if _chave(linha).startswith(alvo + ":") or _chave(linha).startswith(alvo + " :"):
            return linha.split(":", 1)[1].strip()
    return ""


def extrair_dados_formulario(eventos: list[dict]) -> list[dict]:
    """Procura, nas interações da timeline (da mais antiga para a mais nova), as que têm
    'CPF do colaborador'. Devolve [{cpf, nome, cnpj}] com os valores brutos encontrados."""
    achados = []
    for ev in sorted(eventos or [], key=lambda e: e.get("createdAt") or ""):
        mensagem = ((ev.get("comment") or {}).get("messageHtml")) or ""
        cpf = extrair_campo(mensagem, "CPF do colaborador")
        if cpf:
            achados.append({
                "cpf": cpf,
                "nome": extrair_campo(mensagem, "Nome completo do colaborador"),
                "cnpj": extrair_campo(mensagem, "CNPJ da loja"),
            })
    return achados
