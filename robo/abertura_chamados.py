# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Chamados "Solicitação de Criação de Usuário" pela API v2 do SULTS (um por colaborador).

Origem dos pedidos (o painel exporta os escolhidos para um CSV e chama este módulo):
  - Planilha 1: pedidos do Forms (Controle_Acesso_SULTS.xlsx) -> id_pedido "38", título "... · Forms 38";
  - Planilha 2: planilha do chamado aberto pelo diretor -> id_pedido "CH4567-L3", título "... · Chamado 4567 L3".

    ..\\.venv\\Scripts\\python abertura_chamados.py abrir pedidos.csv          (respeita MODO_TESTE do .env)
    ..\\.venv\\Scripts\\python abertura_chamados.py encerrar concluidos.csv    (conclui o chamado do colaborador)
    ..\\.venv\\Scripts\\python abertura_chamados.py concluir-origem resumo.csv  (resumo + conclui o chamado do diretor)
    ..\\.venv\\Scripts\\python abertura_chamados.py aprender-unidades [qtd]     (CNPJ -> unidade/solicitante da SULTS)

CSV de entrada (separado por ";", UTF-8):
  abrir:           id_pedido;nome;cpf;telefone;cargo;cnpj;diretor;visao
  encerrar:        id_pedido;chamado;nome;cpf;login;email;senha;operador
  concluir-origem: chamado_origem;linha;nome;resultado;login;chamado

Encerrar (depois do cadastro): se o cPanel estiver configurado (CPANEL_FRANQUIAS_*), cria antes a caixa
login@franquias.oticasdiniz.com.br com a MESMA senha provisória da SULTS; depois, interação com login e e-mail +
RESOLVED + conclusão no chamado do colaborador. Na Planilha 2, publica no chamado do diretor (interação pública) nome,
login, senha provisória e o nº do chamado. A senha só vai ao cPanel (POST) e à interação ao diretor: nunca é gravada
em registro, log ou saída para o painel.

    ..\\.venv\\Scripts\\python abertura_chamados.py listar-caixas   (atualiza caixas_email_logins.csv: logins já usados)

Garantias:
  - MODO_TESTE=true: nada é criado; mostra o chamado que seria aberto.
  - Sem duplicar: o título leva o nº do pedido ("... · Forms 1234"). Antes de criar, confere o registro local
    (historico/chamados_abertos.csv) e os chamados do assunto abertos na SULTS nos últimos 30 dias.
  - Falha de rede/5XX na criação NÃO é repetida (o chamado pode ter sido criado): o pedido fica "incerto" e, na
    próxima execução, é conferido na SULTS antes de qualquer nova tentativa.
  - O token nunca é escrito em log, print ou exceção. CPF sempre mascarado no log.

Saída para o painel: linhas "@@RESULTADO {json}". Códigos de saída: 0 ok, 1 erro/incerto, 2 token/config.
"""
import csv
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))

import agente_inativacao_sults as ag  # noqa: E402  (carrega o .env, o log diário e o cliente da API)
import cpanel_api  # noqa: E402
import sults_api  # noqa: E402

log = ag.log
MARCA = "@@RESULTADO "

# ---------------------------------------------------------------------------- configuração (.env)
CATEGORIA_ID = os.getenv("CRIACAO_CATEGORIA_ID", "9").strip()        # "Solicitação de Criação de Usuário"
DEPARTAMENTO_ID = os.getenv("CRIACAO_DEPARTAMENTO_ID", "16").strip()  # Tecnologia
# COMPANY_TO_ADMIN (unidade -> administração), como todos os chamados reais do assunto 9: o departamento 16 recusa
# ADMIN_TO_ADMIN ("não é do tipo admin para admin", 29/11/2026). Exige o id da unidade (aprender-unidades).
DIRECAO = os.getenv("CRIACAO_DIRECAO", "COMPANY_TO_ADMIN").strip().upper()
SOLICITANTE_ID = os.getenv("CRIACAO_SOLICITANTE_ID", "").strip() or str(ag.SULTS_API_USUARIO_ID or "")
# Pedidos da planilha do diretor (id "CH<chamado>-L<linha>"): para manter histórico e rastreabilidade, o chamado é
# aberto em nome de um usuário diretor, na unidade administrativa "oticas diniz" -> Tecnologia -> Solicitação de
# Criação de Usuário (o mesmo caminho que o diretor.teste usa na tela). Só o id do usuário: a API abre o chamado em
# nome do solicitante, sem login/senha. Vazio = mesmo solicitante/unidade dos pedidos do Forms.
PLANILHA_SOLICITANTE_ID = os.getenv("CRIACAO_PLANILHA_SOLICITANTE_ID", "428").strip()  # 428 = diretor.teste
PLANILHA_UNIDADE_ID = os.getenv("CRIACAO_PLANILHA_UNIDADE_ID", "1080").strip()          # 1080 = "oticas diniz"
RESPONSAVEL_ID = os.getenv("CRIACAO_RESPONSAVEL_ID", "").strip()       # vazio = chamado vai para a Fila
PRAZO_HORAS = os.getenv("CRIACAO_PRAZO_HORAS", "").strip()             # vazio = prazo padrão da SULTS
TITULO_BASE = "Solicitação de Criação de Usuário"
STATUS_TODOS = ["NEW", "IN_PROGRESS", "AWAITING_REQUESTER", "AWAITING_ASSIGNEE", "RESOLVED", "CLOSED"]
PERGUNTA_VISAO = "Qual tipo de visualização o colaborador (a) vai ter acesso?"

ARQ_ABERTOS = ag.PASTA_HISTORICO / "chamados_abertos.csv"
ARQ_UNIDADES = BASE / "unidades_sults.csv"   # cnpj;unidade_id;solicitante_id (gerado por aprender-unidades)
# Exportação "Pessoas" da SULTS (colunas Unidade ID e CNPJ): fonte oficial do id da unidade por CNPJ
PASTA_BASE_SULTS = Path(os.getenv("SULTS_BASE_DIR", BASE.parent / "painel" / "dados" / "base_sults"))
CAMPOS_ABERTOS = ["data", "id_pedido", "chamado", "situacao", "cpf", "cpf_formatado", "colaborador", "cnpj_loja",
                  "titulo", "direcao", "id_execucao", "detalhe"]
CAMPOS_ENTRADA = ["id_pedido", "nome", "cpf", "telefone", "cargo", "cnpj", "diretor", "visao"]
ARQ_ORIGEM = ag.PASTA_HISTORICO / "chamados_origem.csv"   # avisos e conclusão dos chamados dos diretores
CAMPOS_ORIGEM = ["data", "chamado_origem", "id_pedido", "chamado", "situacao", "detalhe", "id_execucao"]
RE_PLANILHA = re.compile(r"CH(\d+)-L(\d+)")              # id_pedido das linhas da Planilha 2

# cPanel (caixas de e-mail dos colaboradores). Sem as 3 variáveis, o encerramento segue sem criar e-mail.
CPANEL_URL = os.getenv("CPANEL_FRANQUIAS_URL", "").strip()
CPANEL_USUARIO = os.getenv("CPANEL_FRANQUIAS_USUARIO", "").strip()
CPANEL_TOKEN = os.getenv("CPANEL_FRANQUIAS_TOKEN", "").strip()          # NUNCA escrever em log
CPANEL_DOMINIO = os.getenv("CPANEL_FRANQUIAS_DOMINIO", "franquias.oticasdiniz.com.br").strip().lower()
ARQ_CAIXAS = ag.PASTA_HISTORICO / "caixas_email.csv"      # caixas criadas pelo robô (sem senha)
CAMPOS_CAIXAS = ["data", "id_pedido", "email", "situacao", "detalhe", "id_execucao"]
ARQ_LOGINS_EMAIL = BASE / "caixas_email_logins.csv"        # logins já usados no cPanel (para o painel sugerir login)


def criar_cpanel():
    """Cliente do cPanel, ou None se não estiver configurado no .env."""
    if not (CPANEL_URL and CPANEL_USUARIO and CPANEL_TOKEN):
        return None
    return cpanel_api.CpanelAPI(CPANEL_URL, CPANEL_USUARIO, CPANEL_TOKEN, CPANEL_DOMINIO)


def caixa_criada_pelo_robo(id_pedido: str) -> str:
    """E-mail criado pelo robô para o pedido ('' se nenhum)."""
    if not ARQ_CAIXAS.exists():
        return ""
    with open(ARQ_CAIXAS, newline="", encoding="utf-8-sig") as f:
        linhas = [l for l in csv.DictReader(f, delimiter=";") if l.get("id_pedido") == id_pedido
                  and l.get("situacao") == "criada"]
    return linhas[-1]["email"] if linhas else ""


def registrar_caixa(id_pedido: str, email: str, situacao: str, detalhe="") -> None:
    _anexar(ARQ_CAIXAS, CAMPOS_CAIXAS, {"data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "id_pedido": id_pedido,
                                        "email": email, "situacao": situacao, "detalhe": detalhe,
                                        "id_execucao": ag.ID_EXECUCAO})


def gravar_logins_email(logins: set[str]) -> None:
    with open(ARQ_LOGINS_EMAIL, "w", newline="", encoding="utf-8-sig") as f:
        f.write("login\n" + "".join(f"{l}\n" for l in sorted(logins)))


def _sem_senha(texto: str, senha: str) -> str:
    return str(texto).replace(senha, "••••••••") if senha else str(texto)


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def origem_do_pedido(id_pedido) -> tuple[str, str]:
    """('4567', '3') para um pedido da Planilha 2 ('CH4567-L3'); ('', '') para um pedido do Forms."""
    m = RE_PLANILHA.fullmatch(str(id_pedido or "").strip())
    return (m[1], m[2]) if m else ("", "")


def da_planilha(p: dict) -> bool:
    """Pedido vindo da planilha do diretor (id "CH<chamado>-L<linha>")."""
    return bool(origem_do_pedido(p.get("id_pedido"))[0])


def titulo_do_pedido(id_pedido: str) -> str:
    origem, linha = origem_do_pedido(id_pedido)
    referencia = f"Chamado {origem} L{linha}" if origem else f"Forms {str(id_pedido).strip()}"
    return f"{TITULO_BASE} · {referencia}"


# ---------------------------------------------------------------------------- registro local
def ler_abertos() -> list[dict]:
    if not ARQ_ABERTOS.exists():
        return []
    with open(ARQ_ABERTOS, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ultimo_registro(id_pedido: str) -> dict | None:
    linhas = [l for l in ler_abertos() if l.get("id_pedido") == str(id_pedido)]
    return linhas[-1] if linhas else None


def registrar(pedido: dict, situacao: str, chamado="", detalhe="") -> None:
    cpf = so_digitos(pedido.get("cpf"))
    linha = {"data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "id_pedido": pedido.get("id_pedido", ""),
             "chamado": chamado, "situacao": situacao, "cpf": cpf, "cpf_formatado": ag.formatar_cpf(cpf),
             "colaborador": pedido.get("nome", ""), "cnpj_loja": so_digitos(pedido.get("cnpj")),
             "titulo": titulo_do_pedido(pedido.get("id_pedido", "")), "direcao": DIRECAO,
             "id_execucao": ag.ID_EXECUCAO, "detalhe": detalhe}
    _anexar(ARQ_ABERTOS, CAMPOS_ABERTOS, linha)


def _anexar(arquivo: Path, campos: list[str], linha: dict) -> None:
    destino = arquivo
    for tentativa in range(2):
        try:
            novo = not destino.exists()
            with open(destino, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
                if novo:
                    w.writeheader()
                w.writerow(linha)
            return
        except PermissionError:  # aberto no Excel: grava numa cópia para não perder o registro
            destino = ag.PASTA_HISTORICO / f"{arquivo.stem}_pendente_{ag.ID_EXECUCAO}.csv"
            log.warning("%s está aberto (Excel?). Registro salvo em %s", arquivo.name, destino.name)


def ler_origem() -> list[dict]:
    if not ARQ_ORIGEM.exists():
        return []
    with open(ARQ_ORIGEM, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def registrar_origem(chamado_origem, situacao: str, id_pedido="", chamado="", detalhe="") -> None:
    _anexar(ARQ_ORIGEM, CAMPOS_ORIGEM, {
        "data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "chamado_origem": str(chamado_origem),
        "id_pedido": id_pedido, "chamado": str(chamado or ""), "situacao": situacao, "detalhe": detalhe,
        "id_execucao": ag.ID_EXECUCAO})


def diretor_ja_informado(id_pedido: str) -> bool:
    return any(l.get("id_pedido") == id_pedido and l.get("situacao") == "informado" for l in ler_origem())


def origem_concluida(chamado_origem: str) -> bool:
    return any(l.get("chamado_origem") == str(chamado_origem) and l.get("situacao") == "concluido"
               for l in ler_origem())


# ---------------------------------------------------------------------------- unidades (CNPJ -> SULTS)
def ler_unidades() -> dict:
    """{cnpj: {"unidade_id", "solicitante_id"}} do arquivo unidades_sults.csv (se existir)."""
    if not ARQ_UNIDADES.exists():
        return {}
    with open(ARQ_UNIDADES, newline="", encoding="utf-8-sig") as f:
        return {so_digitos(l.get("cnpj")): l for l in csv.DictReader(f, delimiter=";") if so_digitos(l.get("cnpj"))}


def cnpj_valido(cnpj: str) -> bool:
    d = so_digitos(cnpj)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    for n in (12, 13):
        pesos = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        dv = 11 - sum(int(a) * b for a, b in zip(d[:n], pesos)) % 11
        if int(d[n]) != (0 if dv >= 10 else dv):
            return False
    return True


def unidades_da_base(pasta: Path = None) -> dict:
    """{cnpj: {"unidade_id", "nome_unidade"}} da exportação Pessoas mais recente (Base_SULTS_*.xlsx)."""
    pasta = pasta or PASTA_BASE_SULTS
    arquivos = sorted(Path(pasta).glob("Base_SULTS_*.xlsx"), key=lambda p: p.stat().st_mtime) if Path(pasta).exists() else []
    if not arquivos:
        return {}
    from openpyxl import load_workbook
    wb = load_workbook(arquivos[-1], read_only=True, data_only=True)
    ws = wb.worksheets[0]
    ws.reset_dimensions()  # a exportação da SULTS grava a dimensão "A1:A1": sem isso só vem a 1ª célula
    linhas = ws.iter_rows(values_only=True)
    cab = [str(c or "").strip() for c in next(linhas, [])]
    if not {"Unidade ID", "CNPJ"} <= set(cab):
        wb.close()
        return {}
    i_id, i_cnpj = cab.index("Unidade ID"), cab.index("CNPJ")
    i_nome = cab.index("Unidade") if "Unidade" in cab else None
    simples, multiplas = {}, {}
    for l in linhas:
        ids = [x.strip() for x in str(l[i_id] or "").split(",") if x.strip()]
        digitos = so_digitos(l[i_cnpj])
        cnpjs = [digitos[i:i + 14] for i in range(0, len(digitos), 14)] if len(digitos) % 14 == 0 else []
        if len(ids) == 1 and len(digitos) == 13:  # zero da frente perdido
            cnpjs = [digitos.zfill(14)]
        if not ids or len(ids) != len(cnpjs):
            continue
        nomes = [x.strip() for x in str(l[i_nome] or "").split(",")] if i_nome is not None else []
        # pessoa de várias lojas: "490,491,1029" + CNPJs na mesma ordem (conferido: 961 de 963 pares iguais)
        destino = simples if len(ids) == 1 else multiplas
        for k, (unidade, cnpj) in enumerate(zip(ids, cnpjs)):
            if cnpj_valido(cnpj) and cnpj not in destino:
                nome = nomes[k] if len(nomes) == len(ids) and not nomes[k].isdigit() else ""
                destino[cnpj] = {"unidade_id": unidade, "nome_unidade": nome}
    wb.close()
    return multiplas | simples  # a pessoa de uma loja só é a referência mais segura


def juntar_unidades(conhecidas: dict, da_base: dict) -> dict:
    """A Base SULTS (cadastro oficial) vence o CNPJ digitado nos chamados; o solicitante aprendido só fica quando os
    dois apontam para a mesma unidade. CNPJ inválido (ex.: 99999999999999) sai."""
    saida = {c: r for c, r in conhecidas.items() if cnpj_valido(c)}
    for cnpj, b in da_base.items():
        atual = saida.get(cnpj) or {}
        mesmo = str(atual.get("unidade_id", "")) == str(b["unidade_id"])
        saida[cnpj] = {"cnpj": cnpj, "unidade_id": b["unidade_id"],
                       "solicitante_id": atual.get("solicitante_id", "") if mesmo else "",
                       "nome_unidade": b.get("nome_unidade") or atual.get("nome_unidade", ""),
                       "chamado_origem": atual.get("chamado_origem", "") if mesmo else "base_sults"}
    return saida


def aprender_unidades(api, quantidade: int = 200) -> dict:
    """Lê chamados recentes das lojas (assuntos de criação e inativação de usuário) e anota, para cada CNPJ do
    formulário, o id da unidade (company.id) e o último solicitante; depois junta a exportação da Base SULTS
    (Unidade ID por CNPJ), que tem prioridade. Só leitura na SULTS."""
    conhecidas = ler_unidades()
    status = ["NEW", "IN_PROGRESS", "AWAITING_REQUESTER", "AWAITING_ASSIGNEE", "RESOLVED", "CLOSED"]
    chamados = []
    for categoria in {CATEGORIA_ID, str(ag.SULTS_CATEGORIA_INATIVACAO_ID or "")} - {""}:
        chamados += api.listar_chamados(categoryId=int(categoria), status=status, direction="COMPANY_TO_ADMIN")
    chamados.sort(key=lambda c: c.get("openedAt") or "", reverse=True)
    novos = 0
    for c in chamados[:quantidade]:
        unidade = (c.get("company") or {}).get("id")
        solicitante = (c.get("requesterUser") or {}).get("id")
        if not unidade:
            continue
        if any(str(v.get("unidade_id")) == str(unidade) for v in conhecidas.values()):
            continue
        for ev in sorted(api.timeline(c["id"]), key=lambda e: e.get("createdAt") or ""):
            cnpj = so_digitos(sults_api.extrair_campo(((ev.get("comment") or {}).get("messageHtml")) or "",
                                                      "CNPJ da loja"))
            if len(cnpj) == 14:
                conhecidas[cnpj] = {"cnpj": cnpj, "unidade_id": str(unidade), "solicitante_id": str(solicitante or ""),
                                    "nome_unidade": (c.get("company") or {}).get("name", ""), "chamado_origem": c["id"]}
                novos += 1
                break
    da_base = unidades_da_base()
    conhecidas = juntar_unidades(conhecidas, da_base)
    log.info("Base SULTS: %d CNPJ(s) com Unidade ID", len(da_base))
    with open(ARQ_UNIDADES, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["cnpj", "unidade_id", "solicitante_id", "nome_unidade", "chamado_origem"],
                           delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(conhecidas.values())
    log.info("Unidades SULTS: %d conhecidas (%d novas) em %s", len(conhecidas), novos, ARQ_UNIDADES.name)
    return {"conhecidas": len(conhecidas), "novas": novos}


# ---------------------------------------------------------------------------- montagem do chamado
def problemas_do_pedido(p: dict, unidades: dict) -> list[str]:
    erros = []
    if not str(p.get("id_pedido", "")).strip():
        erros.append("sem nº do pedido")
    if len((p.get("nome") or "").split()) < 2:
        erros.append("nome completo ausente")
    if not ag.cpf_valido(so_digitos(p.get("cpf"))):
        erros.append("CPF inválido")
    cnpj = so_digitos(p.get("cnpj"))
    if len(cnpj) != 14:
        erros.append("CNPJ da loja inválido")
    elif (DIRECAO == "COMPANY_TO_ADMIN" and not (da_planilha(p) and PLANILHA_UNIDADE_ID)
          and not (unidades.get(cnpj) or {}).get("unidade_id")):
        erros.append("loja sem código de unidade na SULTS (rode 'aprender-unidades')")
    return erros


def mensagem_do_pedido(p: dict, mascarar: bool = False) -> str:
    cpf = so_digitos(p.get("cpf"))
    campos = [
        ("Nome completo do colaborador", (p.get("nome") or "").upper()),
        ("CPF do colaborador", ag.mascarar_cpf(cpf) if mascarar else cpf),
        ("Telefone de contato", so_digitos(p.get("telefone"))),
        ("Cargo / Função", (p.get("cargo") or "").upper()),
        ("Nome do Diretor Responsável", (p.get("diretor") or "").upper()),
        ("CNPJ da loja", so_digitos(p.get("cnpj"))),
    ]
    itens = [(PERGUNTA_VISAO, p.get("visao"))] if p.get("visao") else None
    origem, linha = origem_do_pedido(p.get("id_pedido"))
    fonte = (f"da planilha enviada pelo diretor responsável no chamado nº {origem} (linha {linha})" if origem
             else f"do formulário de acesso (pedido nº {p.get('id_pedido')})")
    return sults_api.montar_mensagem_formulario(campos, itens,
                                                observacao=f"Chamado aberto pelo {ag.NOME_PROJETO} a partir {fonte}.")


def corpo_do_pedido(p: dict, unidades: dict, mascarar: bool = False) -> dict:
    """Corpo de POST /api/v2/chamados/ticket/add para o pedido (validado por sults_api)."""
    cnpj = so_digitos(p.get("cnpj"))
    unidade = unidades.get(cnpj) or {}
    direcao, solicitante = DIRECAO, SOLICITANTE_ID
    unidade_id = unidade.get("unidade_id") if DIRECAO == "COMPANY_TO_ADMIN" else None
    if DIRECAO == "COMPANY_TO_ADMIN" and unidade.get("solicitante_id"):
        solicitante = unidade["solicitante_id"]  # um usuário da própria loja
    if da_planilha(p):
        if PLANILHA_SOLICITANTE_ID:
            solicitante = PLANILHA_SOLICITANTE_ID  # usuário diretor (rastreabilidade)
        if PLANILHA_UNIDADE_ID:
            direcao, unidade_id = "COMPANY_TO_ADMIN", PLANILHA_UNIDADE_ID  # unidade "oticas diniz"
    prazo = datetime.now(timezone.utc) + timedelta(hours=float(PRAZO_HORAS)) if PRAZO_HORAS else None
    return sults_api.SultsAPI.corpo_chamado(
        solicitante, titulo_do_pedido(p.get("id_pedido")), mensagem_do_pedido(p, mascarar), direcao,
        responsavel_id=RESPONSAVEL_ID or None, departamento_destino_id=DEPARTAMENTO_ID or None,
        assunto_id=CATEGORIA_ID or None, unidade_id=unidade_id, prazo_utc=prazo)


def nome_do_diretor(api, chamado_origem, cache: dict) -> str:
    """Nome do solicitante do chamado em que o diretor enviou a planilha (a planilha não tem essa coluna).
    Falha na consulta não impede a abertura: o campo fica vazio."""
    if not api or not chamado_origem:
        return ""
    if chamado_origem not in cache:
        try:
            itens = api.listar_chamados(id=int(chamado_origem), status=STATUS_TODOS)
            cache[chamado_origem] = ((itens[0].get("requesterUser") or {}).get("name") or "").strip() if itens else ""
        except sults_api.ApiTokenInvalido:
            raise
        except (sults_api.ApiErro, ValueError) as erro:
            log.info("Nome do diretor do chamado #%s não consultado: %s", chamado_origem, erro)
            cache[chamado_origem] = ""
    return cache[chamado_origem]


def chamados_existentes(api) -> dict:
    """{titulo: id} dos chamados do assunto abertos na SULTS nos últimos 30 dias (qualquer situação)."""
    desde = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    filtros = {"categoryId": int(CATEGORIA_ID)} if CATEGORIA_ID else {}
    itens = api.listar_chamados(status=STATUS_TODOS, openedAfter=desde, **filtros)
    return {(c.get("subject") or "").strip(): c.get("id") for c in itens if c.get("subject")}


# ---------------------------------------------------------------------------- processo
def abrir_chamados(pedidos: list[dict], api, modo_teste: bool) -> list[dict]:
    """Abre um chamado por pedido. Devolve [{id_pedido, nome, cpf, situacao, chamado, detalhe, corpo?}].
    situacao: aberto | teste | ja_aberto | invalido | incerto | erro."""
    unidades = ler_unidades()
    existentes = chamados_existentes(api) if api else {}
    resultados, diretores = [], {}
    log.info("Abertura de chamados: %d pedido(s) · %s · direção %s · assunto %s · departamento %s",
             len(pedidos), "MODO_TESTE" if modo_teste else "produção", DIRECAO, CATEGORIA_ID, DEPARTAMENTO_ID)
    for p in pedidos:
        id_pedido = str(p.get("id_pedido", "")).strip()
        titulo = titulo_do_pedido(id_pedido)
        base = {"id_pedido": id_pedido, "nome": p.get("nome", ""), "cpf": so_digitos(p.get("cpf")), "titulo": titulo}

        def fim(situacao, chamado="", detalhe="", **extra):
            r = base | {"situacao": situacao, "chamado": str(chamado or ""), "detalhe": detalhe} | extra
            resultados.append(r)
            emitir(**r)
            log.info("Pedido %s (%s): %s %s %s", id_pedido, ag.mascarar_cpf(base["cpf"]), situacao,
                     f"#{chamado}" if chamado else "", detalhe)
            return r

        erros = problemas_do_pedido(p, unidades)
        if not erros and da_planilha(p) and not (p.get("diretor") or "").strip():
            p = p | {"diretor": nome_do_diretor(api, origem_do_pedido(id_pedido)[0], diretores)}
        if erros:
            fim("invalido", detalhe="; ".join(erros))
            continue

        anterior = ultimo_registro(id_pedido)
        if anterior and anterior.get("situacao") in ("aberto", "concluido"):
            fim("ja_aberto", anterior.get("chamado"), f"{anterior.get('situacao')} em {anterior.get('data')}")
            continue
        if titulo in existentes:
            if not modo_teste:
                registrar(p, "aberto", existentes[titulo], "encontrado na SULTS (já existia)")
            fim("ja_aberto", existentes[titulo], "já existe na SULTS com este título")
            continue

        if modo_teste:
            fim("teste", detalhe="nada foi criado (MODO_TESTE)", corpo=corpo_do_pedido(p, unidades, mascarar=True))
            continue

        try:
            novo = api.criar_chamado(**_args_criacao(corpo_do_pedido(p, unidades)))
        except sults_api.ApiResultadoIncerto as erro:
            registrar(p, "incerto", detalhe=str(erro))
            fim("incerto", detalhe="sem resposta da SULTS: o chamado pode ter sido criado. Será conferido "
                                   "antes de qualquer nova tentativa.")
            continue
        except sults_api.ApiTokenInvalido:
            raise
        except (sults_api.ApiErro, ValueError) as erro:
            registrar(p, "erro", detalhe=str(erro))
            fim("erro", detalhe=str(erro))
            continue
        registrar(p, "aberto", novo)
        existentes[titulo] = novo
        fim("aberto", novo, "chamado criado na SULTS")
    return resultados


# ---------------------------------------------------------------------------- encerramento (depois do cadastro)
def mensagem_conclusao(p: dict) -> str:
    """Interação no chamado do colaborador (sem senha e sem CPF)."""
    operador = (p.get("operador") or "").strip()
    return sults_api.montar_mensagem_formulario(
        [("Colaborador", (p.get("nome") or "").upper()), ("Login SULTS", p.get("login")),
         ("E-mail corporativo", p.get("email"))],
        observacao=f"Cadastro concluído pelo {ag.NOME_PROJETO}" + (f" (operador: {operador})" if operador else "")
                   + ". Chamado encerrado.")


def sem_chamado(p: dict) -> bool:
    """Cadastro direto, sem o chamado do colaborador (opção do painel): o e-mail é criado e o diretor informado,
    mas não há chamado do colaborador para concluir."""
    return str(p.get("sem_chamado") or "").strip().lower() in ("1", "true", "sim")


def informar_diretor(p: dict) -> bool:
    """Publicar nome, login e senha no chamado do diretor (Planilha 2). Opcional: o painel envia "0" para não
    publicar (a senha não vai ao diretor). Sem a coluna, publica (comportamento anterior)."""
    return str(p.get("informar_diretor", "1")).strip().lower() not in ("0", "false", "nao", "não")


def mensagem_ao_diretor(p: dict, chamado: str, mascarar: bool = False, com_email: bool = False) -> str:
    """Interação pública no chamado do diretor: nome, login e senha provisória do colaborador (sem CPF)."""
    _origem, linha = origem_do_pedido(p.get("id_pedido"))
    vale = " Ela vale para a SULTS e para o e-mail corporativo." if com_email else ""
    return sults_api.montar_mensagem_formulario(
        [("Colaborador", (p.get("nome") or "").upper()), ("Login SULTS", p.get("login")),
         ("Senha provisória", "••••••••" if mascarar else p.get("senha")), ("E-mail corporativo", p.get("email")),
         ("Chamado do cadastro", f"#{chamado} (aberto e concluído)" if chamado
                                 else "cadastro direto (sem chamado do colaborador)" if sem_chamado(p) else "(a abrir)")],
        observacao=f"Acesso criado (linha {linha} da planilha). A senha provisória deve ser trocada no primeiro acesso."
                   + vale)


def problemas_do_encerramento(p: dict, modo_teste: bool, com_email: bool = False) -> list[str]:
    erros = []
    login = (p.get("login") or "").strip().lower()
    if not login:
        erros.append("login vazio")
    elif com_email and not cpanel_api.login_valido(login):
        erros.append(f"login '{login}' não serve para e-mail (use letras, números, ponto, hífen ou sublinhado)")
    if com_email and len((p.get("senha") or "").strip()) < 8:
        erros.append("senha provisória vazia ou curta (ela vale para a SULTS e para o e-mail)")
    if not so_digitos(p.get("chamado")) and not modo_teste and not sem_chamado(p):
        erros.append("sem chamado aberto: abra o chamado antes de concluir o cadastro")
    if (not com_email and origem_do_pedido(p.get("id_pedido"))[0] and informar_diretor(p)
            and not (p.get("senha") or "").strip()):
        erros.append("senha provisória vazia (ela é informada ao diretor)")
    return erros


def criar_caixa(cpanel, id_pedido: str, login: str, senha: str, logins_email: set) -> tuple[str, str]:
    """Cria login@domínio no cPanel e registra (sem senha). Devolve (situacao, texto):
    criada | invalido (já existe) | erro. A senha nunca aparece no texto."""
    email = f"{login}@{cpanel.dominio}"
    try:
        cpanel.criar_caixa(login, senha)
        registrar_caixa(id_pedido, email, "criada")
        logins_email.add(login)
        return "criada", f"e-mail {email} criado"
    except cpanel_api.CpanelResultadoIncerto as erro:
        try:
            existe = cpanel.caixa_existe(login)
        except cpanel_api.CpanelErro:
            existe = False
        if not existe:
            return "erro", f"e-mail não criado: {_sem_senha(erro, senha)}"
        registrar_caixa(id_pedido, email, "criada", "confirmada após falha de rede")
        logins_email.add(login)
        return "criada", f"e-mail {email} criado (confirmado após falha de rede)"
    except cpanel_api.CpanelCaixaExistente:
        return "invalido", f"o e-mail {email} já existe no cPanel: escolha outro login"
    except cpanel_api.CpanelTokenInvalido:
        raise
    except (cpanel_api.CpanelErro, ValueError) as erro:
        registrar_caixa(id_pedido, email, "erro", _sem_senha(erro, senha)[:200])
        return "erro", f"e-mail não criado: {_sem_senha(erro, senha)}"


def criar_emails(itens: list[dict], cpanel, modo_teste: bool) -> list[dict]:
    """E-mails avulsos (fora das planilhas): cria login@domínio no cPanel para cada item {id_pedido, nome, login,
    senha}. situacao: criada | teste | invalido | erro. A senha nunca entra no resultado, no registro nem no log."""
    resultados = []
    log.info("E-mails avulsos: %d caixa(s) · %s · cPanel (%s)", len(itens),
             "MODO_TESTE" if modo_teste else "produção", cpanel.dominio)
    logins_email = cpanel.listar_logins()
    gravar_logins_email(logins_email)
    vistos = set()
    for p in itens:
        id_pedido = str(p.get("id_pedido", "")).strip()
        login = (p.get("login") or "").strip().lower()
        senha = (p.get("senha") or "").strip()
        base = {"id_pedido": id_pedido, "nome": p.get("nome", ""), "login": login,
                "email": f"{login}@{cpanel.dominio}" if login else ""}

        def fim(situacao, detalhe=""):
            r = base | {"situacao": situacao, "detalhe": _sem_senha(detalhe, senha)}
            resultados.append(r)
            emitir(**r)
            log.info("E-mail avulso %s: %s %s", base["email"] or id_pedido, situacao, r["detalhe"])
            return r

        erros = []
        if not id_pedido:
            erros.append("sem identificador")
        if not cpanel_api.login_valido(login):
            erros.append(f"login de e-mail inválido: '{login}'")
        elif login in logins_email:
            erros.append(f"o e-mail {base['email']} já existe no cPanel")
        elif login in vistos:
            erros.append("login repetido na lista")
        if len(senha) < 8:
            erros.append("senha provisória com menos de 8 caracteres")
        if erros:
            fim("invalido", "; ".join(erros))
            continue
        vistos.add(login)
        if modo_teste:
            fim("teste", f"caixa {base['email']} seria criada; nada foi enviado (MODO_TESTE)")
            continue
        situacao, texto = criar_caixa(cpanel, id_pedido, login, senha, logins_email)
        fim(situacao, texto)
    gravar_logins_email(logins_email)
    return resultados


def encerrar_chamados(itens: list[dict], api, modo_teste: bool, cpanel=None) -> list[dict]:
    """Cria a caixa de e-mail (se houver cPanel), conclui o chamado de cada colaborador cadastrado e, na Planilha 2,
    informa o diretor no chamado de origem. situacao: concluido | teste | invalido | erro.
    A senha nunca entra no resultado, no registro nem no log."""
    resultados = []
    com_email = cpanel is not None
    log.info("Encerramento de chamados de cadastro: %d colaborador(es) · %s · e-mail %s", len(itens),
             "MODO_TESTE" if modo_teste else "produção", f"no cPanel ({cpanel.dominio})" if com_email else "desligado")
    logins_email, falha_cpanel = set(), ""
    if com_email:
        try:
            logins_email = cpanel.listar_logins()
            gravar_logins_email(logins_email)
        except cpanel_api.CpanelTokenInvalido:
            raise
        except cpanel_api.CpanelErro as erro:
            falha_cpanel = f"cPanel indisponível: {erro}"
    for p in itens:
        id_pedido = str(p.get("id_pedido", "")).strip()
        chamado = so_digitos(p.get("chamado"))
        origem, _linha = origem_do_pedido(id_pedido)
        base = {"id_pedido": id_pedido, "nome": p.get("nome", ""), "chamado": chamado, "origem": origem}

        def fim(situacao, detalhe="", **extra):
            r = base | {"situacao": situacao, "detalhe": detalhe} | extra
            resultados.append(r)
            emitir(**r)
            log.info("Encerrar %s (%s): %s %s %s", id_pedido, ag.mascarar_cpf(so_digitos(p.get("cpf"))), situacao,
                     f"#{chamado}" if chamado else "", detalhe)
            return r

        erros = problemas_do_encerramento(p, modo_teste, com_email)
        login = (p.get("login") or "").strip().lower()
        senha = (p.get("senha") or "").strip()
        nossa = caixa_criada_pelo_robo(id_pedido) if com_email else ""
        if nossa and login and nossa.split("@")[0].lower() != login:
            erros.append(f"a caixa deste pedido já foi criada como {nossa}: use o login {nossa.split('@')[0]}")
        if com_email and not erros and login in logins_email and not nossa:
            erros.append(f"o e-mail {login}@{cpanel.dominio} já existe no cPanel (de outra pessoa?): escolha outro "
                         "login")
        if erros:
            fim("invalido", "; ".join(erros))
            continue
        if falha_cpanel:
            fim("erro", falha_cpanel)
            continue
        if modo_teste:
            caixa = (f"caixa {login}@{cpanel.dominio} " + ("já criada" if nossa else "seria criada") + "; "
                     if com_email else "")
            direto = "cadastro direto, sem chamado do colaborador; " if not chamado and sem_chamado(p) else ""
            fim("teste", caixa + direto + "nada foi enviado (MODO_TESTE)",
                previa={"conclusao": "" if direto else mensagem_conclusao(p),
                        "diretor": mensagem_ao_diretor(p, chamado, mascarar=True, com_email=com_email)
                        if origem and informar_diretor(p) else ""})
            continue
        feito = []
        if com_email:
            if nossa:
                feito.append(f"e-mail {nossa} já criado")
            else:
                situacao, texto = criar_caixa(cpanel, id_pedido, login, senha, logins_email)
                if situacao != "criada":
                    fim(situacao, texto)
                    continue
                feito.append(texto)
        try:
            anterior = ultimo_registro(id_pedido)
            if not chamado:  # cadastro direto (sem_chamado): nada a concluir no chamado do colaborador
                if not (anterior and anterior.get("situacao") == "sem_chamado"):
                    registrar(p, "sem_chamado", "", "cadastro concluído sem chamado do colaborador")
                feito.append("cadastro direto, sem chamado do colaborador")
            elif anterior and anterior.get("situacao") == "concluido":
                feito.append(f"chamado #{chamado} já estava concluído")
            else:
                api.adicionar_interacao(chamado, mensagem_conclusao(p), privada=False, status="RESOLVED")
                api.concluir(chamado)
                registrar(p, "concluido", chamado, "cadastro concluído; chamado concluído")
                feito.append(f"chamado #{chamado} concluído")
            if origem and not informar_diretor(p):
                feito.append("acesso não publicado no chamado do diretor (opção do painel)")
            elif origem:
                if diretor_ja_informado(id_pedido):
                    feito.append(f"diretor já informado no chamado #{origem}")
                else:
                    # interação pública exige a situação: "em andamento" até o resumo final concluir o chamado
                    api.adicionar_interacao(origem, mensagem_ao_diretor(p, chamado, com_email=com_email),
                                            privada=False, status="IN_PROGRESS")
                    registrar_origem(origem, "informado", id_pedido, chamado, "acesso informado ao diretor")
                    feito.append(f"diretor informado no chamado #{origem}")
        except sults_api.ApiTokenInvalido:
            raise
        except (sults_api.ApiErro, ValueError) as erro:
            fim("erro", "; ".join(feito + [str(erro)]))
            continue
        fim("concluido", "; ".join(feito))
    return resultados


def mensagem_resumo_origem(linhas: list[dict], senhas_publicadas: bool = True) -> str:
    """Resumo final no chamado do diretor (sem senhas e sem CPF)."""
    def esc(t):
        return html.escape(str(t or "").strip())
    tabela = "".join(f"<tr><td>{esc(l.get('linha'))}</td><td>{esc((l.get('nome') or '').upper())}</td>"
                     f"<td>{esc(l.get('resultado'))}</td><td>{esc(l.get('login'))}</td>"
                     f"<td>{'#' + esc(l.get('chamado')) if l.get('chamado') else ''}</td></tr>" for l in linhas)
    cadastrados = sum(1 for l in linhas if l.get("chamado") or l.get("resultado") == "Cadastrado")
    return ('<p style="padding-top: 10px;"><span style="font-weight:bold;">Atendimento da planilha concluído</span>'
            f" <br/> {cadastrados} de {len(linhas)} colaborador(es) cadastrado(s).</p>"
            '<p><br/></p><table style="width: 100%;"><tr><th>Linha</th><th>Colaborador</th><th>Resultado</th>'
            f"<th>Login</th><th>Chamado</th></tr>{tabela}</table>"
            f"<p><br/></p><p>Resumo enviado pelo {esc(ag.NOME_PROJETO)}. "
            + ("Os logins e as senhas provisórias foram informados nas interações anteriores deste chamado.</p>"
               if senhas_publicadas else
               "As senhas provisórias são entregues aos colaboradores pela equipe de TI.</p>"))


def concluir_origem(chamado_origem: str, linhas: list[dict], api, modo_teste: bool) -> dict:
    """Publica o resumo no chamado do diretor e o conclui. situacao: concluido | ja_concluido | teste | erro."""
    chamado_origem = so_digitos(chamado_origem)
    base = {"chamado_origem": chamado_origem, "linhas": len(linhas)}

    def fim(situacao, detalhe="", **extra):
        r = base | {"situacao": situacao, "detalhe": detalhe} | extra
        emitir(**r)
        log.info("Chamado do diretor #%s: %s %s", chamado_origem, situacao, detalhe)
        return r

    if not chamado_origem:
        return fim("erro", "nº do chamado do diretor inválido")
    if origem_concluida(chamado_origem):
        return fim("ja_concluido", "já tinha sido concluído")
    publicadas = any(diretor_ja_informado(f"CH{chamado_origem}-L{so_digitos(l.get('linha'))}") for l in linhas)
    mensagem = mensagem_resumo_origem(linhas, publicadas)
    if modo_teste:
        return fim("teste", "nada foi enviado (MODO_TESTE)", previa=mensagem)
    try:
        api.adicionar_interacao(chamado_origem, mensagem, privada=False, status="RESOLVED")
        api.concluir(chamado_origem)
    except sults_api.ApiTokenInvalido:
        raise
    except (sults_api.ApiErro, ValueError) as erro:
        registrar_origem(chamado_origem, "erro", detalhe=str(erro))
        return fim("erro", str(erro))
    registrar_origem(chamado_origem, "concluido", detalhe=f"resumo de {len(linhas)} linha(s) publicado")
    return fim("concluido", f"resumo de {len(linhas)} linha(s) publicado e chamado concluído")


def ler_csv(caminho: str, obrigatorias: tuple[str, ...]) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    faltam = [c for c in obrigatorias if linhas and c not in linhas[0]]
    if faltam:
        raise ValueError(f"CSV sem as colunas: {', '.join(faltam)}")
    return linhas


def _args_criacao(corpo: dict) -> dict:
    """Corpo da API -> argumentos de SultsAPI.criar_chamado (o corpo já está validado)."""
    prazo = corpo.get("dueDate")
    return {"solicitante_id": corpo["requesterUserId"], "titulo": corpo["subject"],
            "mensagem_html": corpo["messageHtml"], "direcao": corpo["direction"],
            "responsavel_id": corpo.get("assigneeUserId"), "departamento_destino_id": corpo.get("inboundDepartmentId"),
            "departamento_origem_id": corpo.get("outboundDepartmentId"), "assunto_id": corpo.get("categoryId"),
            "unidade_id": corpo.get("companyId"),
            "prazo_utc": datetime.strptime(prazo, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if prazo else None}


def ler_pedidos_csv(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    faltam = [c for c in ("id_pedido", "nome", "cpf", "cnpj") if linhas and c not in linhas[0]]
    if faltam:
        raise ValueError(f"CSV sem as colunas: {', '.join(faltam)} (esperado: {';'.join(CAMPOS_ENTRADA)})")
    return linhas


def main(argv: list[str]) -> int:
    acao = argv[1] if len(argv) > 1 else ""
    if acao == "criar-emails" and len(argv) > 2:  # só cPanel: não depende da API da SULTS
        cp = criar_cpanel()
        if cp is None:
            emitir(ok=False, motivo="cPanel não configurado (CPANEL_FRANQUIAS_URL, _USUARIO e _TOKEN no .env)")
            return 2
        try:
            res = criar_emails(ler_csv(argv[2], ("id_pedido", "login")), cp, ag.MODO_TESTE)
        except cpanel_api.CpanelTokenInvalido:
            emitir(ok=False, motivo="o cPanel recusou o token: confira CPANEL_FRANQUIAS_USUARIO/_TOKEN no .env")
            return 2
        except (cpanel_api.CpanelErro, ValueError, OSError) as erro:
            emitir(ok=False, motivo=str(erro))
            return 1
        ruins = [r for r in res if r["situacao"] == "erro"]
        emitir(ok=not ruins, fim=True, total=len(res),
               por_situacao={s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}})
        return 1 if ruins else 0
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        emitir(ok=False, motivo=f"API desligada: {motivo}")
        return 2
    if not SOLICITANTE_ID and DIRECAO != "COMPANY_TO_ADMIN":
        emitir(ok=False, motivo="preencha SULTS_API_USUARIO_ID ou CRIACAO_SOLICITANTE_ID no .env")
        return 2
    try:
        api = ag.criar_api()
        if acao == "aprender-unidades":
            emitir(ok=True, **aprender_unidades(api, int(argv[2]) if len(argv) > 2 else 200))
            return 0
        if acao == "listar-caixas":
            cp = criar_cpanel()
            if cp is None:
                emitir(ok=False, motivo="cPanel não configurado (CPANEL_FRANQUIAS_URL, _USUARIO e _TOKEN no .env)")
                return 2
            logins = cp.listar_logins()
            gravar_logins_email(logins)
            emitir(ok=True, caixas=len(logins), dominio=cp.dominio)
            return 0
        if acao == "encerrar" and len(argv) > 2:
            res = encerrar_chamados(ler_csv(argv[2], ("id_pedido", "chamado", "login")), api, ag.MODO_TESTE,
                                    criar_cpanel())
            ruins = [r for r in res if r["situacao"] == "erro"]
            emitir(ok=not ruins, fim=True, total=len(res),
                   por_situacao={s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}})
            return 1 if ruins else 0
        if acao == "concluir-origem" and len(argv) > 2:
            linhas = ler_csv(argv[2], ("chamado_origem", "linha", "nome", "resultado"))
            origens = {so_digitos(l.get("chamado_origem")) for l in linhas}
            if len(origens) != 1:
                raise ValueError("o resumo deve ter um único chamado_origem")
            r = concluir_origem(origens.pop(), linhas, api, ag.MODO_TESTE)
            return 1 if r["situacao"] == "erro" else 0
        if acao == "abrir" and len(argv) > 2:
            res = abrir_chamados(ler_pedidos_csv(argv[2]), api, ag.MODO_TESTE)
            ruins = [r for r in res if r["situacao"] in ("erro", "incerto")]
            emitir(ok=not ruins, fim=True, total=len(res),
                   por_situacao={s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}})
            return 1 if ruins else 0
    except sults_api.ApiTokenInvalido:
        emitir(ok=False, motivo="a API recusou o token (401): gere um token v2 novo")
        return 2
    except cpanel_api.CpanelTokenInvalido:
        emitir(ok=False, motivo="o cPanel recusou o token: confira CPANEL_FRANQUIAS_USUARIO/_TOKEN no .env")
        return 2
    except cpanel_api.CpanelErro as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    except (sults_api.ApiErro, ValueError, OSError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=False, motivo="uso: abertura_chamados.py abrir <pedidos.csv> | encerrar <concluidos.csv> | "
                            "concluir-origem <resumo.csv> | criar-emails <caixas.csv> | listar-caixas | "
                            "aprender-unidades [qtd]")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
