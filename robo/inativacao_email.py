# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Depois da inativação (garantia do 29.1): inativação (suspensão) ou exclusão do e-mail do
colaborador no cPanel e
PLANILHA DEFINITIVA de inativações (uma linha por pessoa inativada em Produção).

Não altera os passos 15 a 29: só LÊ a página da pessoa que o 29.1 deixou aberta (CPF, nome, e-mails e login) e age
depois dela.

    EMAIL_INATIVACAO=nao | suspender | excluir      (o painel define por execução)
    PLANILHA_INATIVACOES=historico/Inativacoes_SULTS.xlsx

  suspender: INATIVA a caixa sem apagar nada (bloqueia acesso, recebimento e envio). Reversível no cPanel.
  excluir:   apaga a caixa e as mensagens. IRREVERSÍVEL.

Travas (valem para as duas ações):
  - só depois da garantia do 29.1 e fora do MODO_TESTE (no Teste: "seria inativada/excluída", nada muda);
  - o CPF da página da pessoa tem de ser o mesmo do chamado;
  - o e-mail vem do cadastro daquela pessoa na SULTS (nunca deduzido do nome);
  - só caixas do domínio do cPanel (CPANEL_FRANQUIAS_DOMINIO); mais de uma caixa desse domínio = nada é feito;
  - a caixa precisa existir antes; depois, conferimos no cPanel que ficou suspensa (acesso e recebimento) ou que
    deixou de existir (senão: erro, com o motivo na planilha).
Nada aqui interrompe o processo: a pessoa já está inativa; falhas viram a situação do e-mail na planilha e no log.
"""
import csv
import os
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
OPCOES_EMAIL = ("nao", "suspender", "excluir")
ACOES = {"nao": "", "suspender": "Inativar (suspender)", "excluir": "Excluir"}
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

COLUNAS = [
    "Registrado em", "Chamado", "Data da inativação", "Ação no e-mail", "Data da ação no e-mail",
    "Situação do e-mail", "E-mail tratado", "Colaborador", "CPF", "Login SULTS", "E-mails na SULTS", "CNPJ da loja",
    "Solicitante", "Id do solicitante", "Unidade do solicitante", "Chamado aberto em", "Assunto do chamado",
    "Modo", "Operador", "Id de rastreio", "Observação",
]
# colunas renomeadas na v3.13 (planilhas antigas são migradas na próxima gravação)
COLUNAS_ANTIGAS = {"Data da exclusão do e-mail": "Data da ação no e-mail", "E-mail excluído": "E-mail tratado"}
SITUACOES = {
    "excluido": "Excluído",
    "suspenso": "Inativado (suspenso)",
    "teste": "Teste: nada alterado",
    "nao_solicitado": "Mantido (nenhuma ação pedida)",
    "sem_email": "Sem e-mail do domínio",
    "varios_emails": "Mais de um e-mail do domínio: nada feito",
    "caixa_inexistente": "Caixa não existe no cPanel",
    "cpf_diferente": "CPF da tela diferente do chamado: nada feito",
    "sem_tela": "Página da pessoa não lida: nada feito",
    "cpanel_nao_configurado": "cPanel não configurado",
    "erro": "Erro no cPanel",
}
FEITO = ("excluido", "suspenso")


def opcao_email() -> str:
    op = os.getenv("EMAIL_INATIVACAO", "nao").strip().lower()
    return op if op in OPCOES_EMAIL else "nao"


def arquivo_planilha() -> Path:
    p = Path(os.getenv("PLANILHA_INATIVACOES", "historico/Inativacoes_SULTS.xlsx"))
    return p if p.is_absolute() else BASE / p


def _so_digitos(t) -> str:
    return re.sub(r"\D", "", str(t or ""))


# ---------------------------------------------------------------------------- leitura da página da pessoa
_JS_PESSOA = r"""() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const inputs = [...document.querySelectorAll('input')].filter(vis);
  const rotulo = e => {
    let n = e;
    for (let i = 0; i < 6 && n; i++, n = n.parentElement) {
      const l = n.querySelector && n.querySelector('label');
      if (l && l.innerText.trim()) return l.innerText.trim();
    }
    return '';
  };
  return {
    url: location.href,
    ativar: [...document.querySelectorAll('button, a, span')].some(b => vis(b) && b.innerText.trim() === 'Ativar Pessoa'),
    campos: inputs.map(e => ({id: e.id || '', valor: (e.value || '').trim(), ph: e.placeholder || '',
                              rotulo: rotulo(e)})),
  };
}"""


def interpretar_pessoa(bruto: dict) -> dict:
    """Campos da página -> {cpf, nome, emails, login}. Separado da leitura para ser testável."""
    campos = bruto.get("campos") or []
    cpf = next((_so_digitos(c["valor"]) for c in campos
                if re.fullmatch(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}", c["valor"] or "")), "")
    emails = list(dict.fromkeys(c["valor"].lower() for c in campos if _EMAIL.fullmatch(c["valor"] or "")))
    nome = next((c["valor"] for c in campos if re.search(r"pessoa-nome|:nome", c["id"], re.I) and c["valor"]), "")
    login = next((c["valor"] for c in campos if (re.search(r"login|usuario", c["id"], re.I)
                                                  or c["ph"] == "Nome do usuário") and c["valor"]
                  and "@" not in c["valor"]), "")
    return {"cpf": cpf, "nome": nome, "emails": emails, "login": login, "ativar_pessoa": bool(bruto.get("ativar"))}


def ler_pessoa_na_tela(contexto, log=None) -> dict | None:
    """Página da pessoa deixada aberta pelo 29.1 (a guia mais recente com 'Ativar Pessoa'). Só leitura."""
    for page in reversed(list(contexto.pages)):
        try:
            bruto = page.evaluate(_JS_PESSOA)
        except Exception:  # noqa: BLE001
            continue
        pessoa = interpretar_pessoa(bruto)
        if pessoa["cpf"] and (pessoa["ativar_pessoa"] or pessoa["emails"]):
            return pessoa
    if log:
        log.warning("E-mail - página da pessoa não encontrada para ler o e-mail")
    return None


# ---------------------------------------------------------------------------- solicitante (API)
def solicitante_do_chamado(api, chamado: str, log=None) -> dict:
    vazio = {"nome": "", "id": "", "unidade": "", "aberto_em": "", "assunto": ""}
    if api is None or not str(chamado).isdigit():
        return vazio
    try:
        c = api.obter_chamado(chamado) or {}
    except Exception as erro:  # noqa: BLE001
        if log:
            log.warning("Planilha - solicitante do chamado #%s não lido (%s)", chamado, type(erro).__name__)
        return vazio
    req = c.get("requesterUser") or {}
    return {"nome": req.get("name") or "", "id": str(req.get("id") or ""),
            "unidade": (c.get("company") or {}).get("name") or "", "aberto_em": c.get("openedAt") or "",
            "assunto": c.get("subject") or ""}


# ---------------------------------------------------------------------------- inativação / exclusão no cPanel
def criar_cpanel():
    url, usuario, token = (os.getenv("CPANEL_FRANQUIAS_URL", "").strip(), os.getenv("CPANEL_FRANQUIAS_USUARIO", "").strip(),
                           os.getenv("CPANEL_FRANQUIAS_TOKEN", "").strip())
    dominio = os.getenv("CPANEL_FRANQUIAS_DOMINIO", "franquias.oticasdiniz.com.br").strip()
    if not (url and usuario and token and dominio):
        return None
    import cpanel_api
    return cpanel_api.CpanelAPI(url, usuario, token, dominio)


def tratar_email(cpanel, pessoa: dict | None, cpf_chamado: str, modo_teste: bool, opcao: str, log) -> dict:
    """opcao 'suspender' ou 'excluir'. Devolve {situacao, email, detalhe}. Nunca levanta exceção."""
    r = {"situacao": "nao_solicitado", "email": "", "detalhe": ""}
    if opcao not in ("suspender", "excluir"):
        return r
    if pessoa is None:
        return r | {"situacao": "sem_tela", "detalhe": "página da pessoa não lida"}
    if _so_digitos(pessoa.get("cpf")) != _so_digitos(cpf_chamado):
        return r | {"situacao": "cpf_diferente", "detalhe": "o CPF da página não é o do chamado"}
    if cpanel is None:
        return r | {"situacao": "cpanel_nao_configurado", "detalhe": "CPANEL_FRANQUIAS_* vazios no .env"}
    sufixo = "@" + cpanel.dominio
    do_dominio = [e for e in pessoa.get("emails") or [] if e.lower().endswith(sufixo)]
    if not do_dominio:
        return r | {"situacao": "sem_email", "detalhe": f"nenhum e-mail {sufixo} no cadastro"}
    if len(do_dominio) > 1:
        return r | {"situacao": "varios_emails", "detalhe": ", ".join(do_dominio)}
    email = do_dominio[0]
    login = email[: -len(sufixo)]
    r["email"] = email
    try:
        if not cpanel.caixa_existe(login):
            return r | {"situacao": "caixa_inexistente", "detalhe": "a caixa não existe no cPanel"}
        verbo = "excluída" if opcao == "excluir" else "inativada (suspensa)"
        if modo_teste:
            log.info("E-mail - MODO_TESTE: a caixa %s seria %s (nada foi alterado)", email, verbo)
            return r | {"situacao": "teste", "detalhe": f"seria {verbo}"}
        if opcao == "suspender":
            return _suspender(cpanel, login, r, log)
        log.info("E-mail - Excluindo a caixa %s no cPanel (sem guardar as mensagens)", email)
        try:
            cpanel.excluir_caixa(login)
        except Exception as erro:  # noqa: BLE001  (falha incerta: a conferência abaixo decide)
            log.warning("E-mail - cPanel respondeu com erro ao excluir (%s); conferindo", erro)
        if cpanel.caixa_existe(login):
            return r | {"situacao": "erro", "detalhe": "a caixa continua no cPanel depois da exclusão"}
        log.info("E-mail - Caixa %s excluída e conferida", email)
        return r | {"situacao": "excluido"}
    except Exception as erro:  # noqa: BLE001
        log.error("E-mail - falha no cPanel: %s", erro)
        return r | {"situacao": "erro", "detalhe": str(erro)[:200]}


excluir_email = tratar_email  # nome da v3.12


def _suspender(cpanel, login: str, r: dict, log) -> dict:
    email = r["email"]
    antes = cpanel.suspensao(login) or {}
    if antes.get("login") and antes.get("recebimento"):
        log.info("E-mail - A caixa %s já estava suspensa", email)
        return r | {"situacao": "suspenso", "detalhe": "já estava suspensa"}
    log.info("E-mail - Inativando (suspendendo) a caixa %s no cPanel: acesso, recebimento e envio", email)
    try:
        cpanel.suspender_caixa(login)
    except Exception as erro:  # noqa: BLE001  (falha incerta: a conferência abaixo decide)
        log.warning("E-mail - cPanel respondeu com erro ao suspender (%s); conferindo", erro)
    depois = cpanel.suspensao(login) or {}
    if not (depois.get("login") and depois.get("recebimento")):
        return r | {"situacao": "erro", "detalhe": "a caixa não ficou suspensa (acesso=%s, recebimento=%s)"
                    % (bool(depois.get("login")), bool(depois.get("recebimento")))}
    log.info("E-mail - Caixa %s inativada (suspensa) e conferida", email)
    return r | {"situacao": "suspenso"}


# ---------------------------------------------------------------------------- planilha definitiva
def gravar_planilha(linha: dict, log, arquivo: Path | None = None) -> bool:
    """Acrescenta a linha à planilha definitiva. Se o Excel estiver com o arquivo aberto, guarda a linha em
    <planilha>.pendentes.csv e a junta na próxima gravação (nenhuma linha se perde)."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill

    arquivo = arquivo or arquivo_planilha()
    pendentes = arquivo.with_suffix(".pendentes.csv")
    linhas = []
    if pendentes.exists():
        with pendentes.open(encoding="utf-8-sig", newline="") as f:
            linhas = list(csv.DictReader(f, delimiter=";"))
    linhas.append({c: str(linha.get(c, "") or "") for c in COLUNAS})
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if arquivo.exists():
            wb = load_workbook(arquivo)
            ws = wb["Inativações"] if "Inativações" in wb.sheetnames else wb.active
            _migrar_colunas(ws)
        else:
            wb = Workbook()
            ws = wb.active
            ws.title = "Inativações"
            ws.append(COLUNAS)
            for celula in ws[1]:
                celula.font = Font(bold=True, color="FFFFFF")
                celula.fill = PatternFill("solid", fgColor="B7002B")
            ws.freeze_panes = "A2"
            for i, c in enumerate(COLUNAS, start=1):
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(14, min(len(c) + 4, 40))
        for l in linhas:
            ws.append([l.get(c, "") for c in COLUNAS])
        ws.auto_filter.ref = ws.dimensions
        tmp = arquivo.with_name(arquivo.stem + ".tmp.xlsx")
        wb.save(tmp)
        tmp.replace(arquivo)
        pendentes.unlink(missing_ok=True)
        log.info("Planilha - inativação registrada em %s (%d linha(s))", arquivo.name, len(linhas))
        return True
    except Exception as erro:  # noqa: BLE001  (ex.: arquivo aberto no Excel)
        with pendentes.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUNAS, delimiter=";")
            w.writeheader()
            w.writerows(linhas)
        log.warning("Planilha - %s não gravada (%s): linha guardada em %s e será juntada na próxima vez",
                    arquivo.name, type(erro).__name__, pendentes.name)
        return False


def _migrar_colunas(ws) -> None:
    """Planilha com cabeçalho antigo: regrava as linhas na ordem de COLUNAS (casando pelo nome da coluna)."""
    cab = [COLUNAS_ANTIGAS.get(str(c.value or ""), str(c.value or "")) for c in ws[1]]
    if cab == COLUNAS:
        return
    antigas = [dict(zip(cab, linha)) for linha in ws.iter_rows(min_row=2, values_only=True)]
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)
    estilo = ws.cell(row=1, column=1)._style
    for i, c in enumerate(COLUNAS, start=1):
        celula = ws.cell(row=1, column=i, value=c)
        celula._style = estilo
        ws.column_dimensions[celula.column_letter].width = max(14, min(len(c) + 4, 40))
    for d in antigas:
        if "Ação no e-mail" not in cab and d.get("Data da ação no e-mail"):
            d["Ação no e-mail"] = "Excluir"
        ws.append([d.get(c, "") for c in COLUNAS])


# ---------------------------------------------------------------------------- ponto único usado pelos fluxos
def apos_inativar(ag, api, chamado: str, dados: dict, pessoa: dict | None, estado: str, id_trat: str = "",
                  modo: str = "", log=None) -> dict:
    """Chamado depois de inativar_pessoa (só age em 'ok' e 'teste'). Inativa ou exclui o e-mail (se pedido) e, em Produção
    com 'ok', grava a planilha definitiva. Devolve {situacao, email, detalhe, texto} para o resultado."""
    log = log or ag.log
    vazio = {"situacao": "", "email": "", "detalhe": "", "texto": ""}
    if estado not in ("ok", "teste"):
        return vazio
    try:
        opcao = opcao_email()
        cpanel = criar_cpanel() if opcao != "nao" else None
        r = tratar_email(cpanel, pessoa, dados.get("cpf", ""), ag.MODO_TESTE or estado == "teste", opcao, log)
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        if estado == "ok" and not ag.MODO_TESTE:
            sol = solicitante_do_chamado(api, chamado, log)
            p = pessoa or {}
            gravar_planilha({
                "Registrado em": agora, "Chamado": chamado, "Data da inativação": agora,
                "Ação no e-mail": ACOES[opcao], "Data da ação no e-mail": agora if r["situacao"] in FEITO else "",
                "Situação do e-mail": SITUACOES.get(r["situacao"], r["situacao"]),
                "E-mail tratado": r["email"] if r["situacao"] in FEITO else "",
                "Colaborador": p.get("nome") or dados.get("nome", ""), "CPF": dados.get("cpf_formatado") or dados.get("cpf", ""),
                "Login SULTS": p.get("login", ""), "E-mails na SULTS": ", ".join(p.get("emails") or []),
                "CNPJ da loja": dados.get("cnpj", ""), "Solicitante": sol["nome"], "Id do solicitante": sol["id"],
                "Unidade do solicitante": sol["unidade"], "Chamado aberto em": sol["aberto_em"],
                "Assunto do chamado": sol["assunto"], "Modo": modo, "Operador": os.getenv("SENTINELA_OPERADOR", ""),
                "Id de rastreio": id_trat, "Observação": r["detalhe"],
            }, log)
        situacao = r["detalhe"] if r["situacao"] == "teste" else SITUACOES.get(r["situacao"], r["situacao"]).lower()
        texto = "" if r["situacao"] == "nao_solicitado" else \
            f"e-mail: {situacao}" + (f" ({r['email']})" if r["email"] else "")
        return r | {"texto": texto}
    except Exception as erro:  # noqa: BLE001  (a pessoa já está inativa: nunca interrompe o fluxo)
        log.exception("Pós-inativação (e-mail/planilha) falhou: %s", erro)
        return vazio | {"situacao": "erro", "detalhe": str(erro)[:200], "texto": "e-mail/planilha: erro (ver log)"}
