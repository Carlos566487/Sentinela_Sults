# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Abertura de chamados "Solicitação de Criação de Usuário" pela API v2 do SULTS.

Origem dos pedidos: a planilha de controle (Forms -> Controle_Acesso_SULTS.xlsx). O painel exporta os pedidos
escolhidos para um CSV e chama este módulo; ele também roda sozinho:

    ..\\.venv\\Scripts\\python abertura_chamados.py abrir pedidos.csv        (respeita MODO_TESTE do .env)
    ..\\.venv\\Scripts\\python abertura_chamados.py aprender-unidades [qtd]   (CNPJ -> unidade/solicitante da SULTS)

CSV de entrada (separado por ";", UTF-8): id_pedido;nome;cpf;telefone;cargo;cnpj;diretor;visao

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
import sults_api  # noqa: E402

log = ag.log
MARCA = "@@RESULTADO "

# ---------------------------------------------------------------------------- configuração (.env)
CATEGORIA_ID = os.getenv("CRIACAO_CATEGORIA_ID", "9").strip()        # "Solicitação de Criação de Usuário"
DEPARTAMENTO_ID = os.getenv("CRIACAO_DEPARTAMENTO_ID", "16").strip()  # Tecnologia
DIRECAO = os.getenv("CRIACAO_DIRECAO", "ADMIN_TO_ADMIN").strip().upper()
SOLICITANTE_ID = os.getenv("CRIACAO_SOLICITANTE_ID", "").strip() or str(ag.SULTS_API_USUARIO_ID or "")
RESPONSAVEL_ID = os.getenv("CRIACAO_RESPONSAVEL_ID", "").strip()       # vazio = chamado vai para a Fila
PRAZO_HORAS = os.getenv("CRIACAO_PRAZO_HORAS", "").strip()             # vazio = prazo padrão da SULTS
TITULO_BASE = "Solicitação de Criação de Usuário"
PERGUNTA_VISAO = "Qual tipo de visualização o colaborador (a) vai ter acesso?"

ARQ_ABERTOS = ag.PASTA_HISTORICO / "chamados_abertos.csv"
ARQ_UNIDADES = BASE / "unidades_sults.csv"   # cnpj;unidade_id;solicitante_id (gerado por aprender-unidades)
CAMPOS_ABERTOS = ["data", "id_pedido", "chamado", "situacao", "cpf", "cpf_formatado", "colaborador", "cnpj_loja",
                  "titulo", "direcao", "id_execucao", "detalhe"]
CAMPOS_ENTRADA = ["id_pedido", "nome", "cpf", "telefone", "cargo", "cnpj", "diretor", "visao"]


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def titulo_do_pedido(id_pedido: str) -> str:
    return f"{TITULO_BASE} · Forms {str(id_pedido).strip()}"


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
    destino = ARQ_ABERTOS
    for tentativa in range(2):
        try:
            novo = not destino.exists()
            with open(destino, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=CAMPOS_ABERTOS, delimiter=";", extrasaction="ignore")
                if novo:
                    w.writeheader()
                w.writerow(linha)
            return
        except PermissionError:  # aberto no Excel: grava numa cópia para não perder o registro
            destino = ag.PASTA_HISTORICO / f"chamados_abertos_pendente_{ag.ID_EXECUCAO}.csv"
            log.warning("chamados_abertos.csv está aberto (Excel?). Registro salvo em %s", destino.name)


# ---------------------------------------------------------------------------- unidades (CNPJ -> SULTS)
def ler_unidades() -> dict:
    """{cnpj: {"unidade_id", "solicitante_id"}} do arquivo unidades_sults.csv (se existir)."""
    if not ARQ_UNIDADES.exists():
        return {}
    with open(ARQ_UNIDADES, newline="", encoding="utf-8-sig") as f:
        return {so_digitos(l.get("cnpj")): l for l in csv.DictReader(f, delimiter=";") if so_digitos(l.get("cnpj"))}


def aprender_unidades(api, quantidade: int = 200) -> dict:
    """Lê chamados recentes das lojas (assuntos de criação e inativação de usuário) e anota, para cada CNPJ do
    formulário, o id da unidade (company.id) e o último solicitante. Só leitura na SULTS."""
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
    elif DIRECAO == "COMPANY_TO_ADMIN" and not (unidades.get(cnpj) or {}).get("unidade_id"):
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
    return sults_api.montar_mensagem_formulario(
        campos, itens, observacao=f"Chamado aberto pelo {ag.NOME_PROJETO} a partir do formulário de acesso "
                                  f"(pedido nº {p.get('id_pedido')}).")


def corpo_do_pedido(p: dict, unidades: dict, mascarar: bool = False) -> dict:
    """Corpo de POST /api/v2/chamados/ticket/add para o pedido (validado por sults_api)."""
    cnpj = so_digitos(p.get("cnpj"))
    unidade = unidades.get(cnpj) or {}
    solicitante = SOLICITANTE_ID
    if DIRECAO == "COMPANY_TO_ADMIN" and unidade.get("solicitante_id"):
        solicitante = unidade["solicitante_id"]  # um usuário da própria loja
    prazo = datetime.now(timezone.utc) + timedelta(hours=float(PRAZO_HORAS)) if PRAZO_HORAS else None
    return sults_api.SultsAPI.corpo_chamado(
        solicitante, titulo_do_pedido(p.get("id_pedido")), mensagem_do_pedido(p, mascarar), DIRECAO,
        responsavel_id=RESPONSAVEL_ID or None, departamento_destino_id=DEPARTAMENTO_ID or None,
        assunto_id=CATEGORIA_ID or None,
        unidade_id=unidade.get("unidade_id") if DIRECAO == "COMPANY_TO_ADMIN" else None, prazo_utc=prazo)


def chamados_existentes(api) -> dict:
    """{titulo: id} dos chamados do assunto abertos na SULTS nos últimos 30 dias (qualquer situação)."""
    desde = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    filtros = {"categoryId": int(CATEGORIA_ID)} if CATEGORIA_ID else {}
    itens = api.listar_chamados(status=["NEW", "IN_PROGRESS", "AWAITING_REQUESTER", "AWAITING_ASSIGNEE", "RESOLVED",
                                        "CLOSED"], openedAfter=desde, **filtros)
    return {(c.get("subject") or "").strip(): c.get("id") for c in itens if c.get("subject")}


# ---------------------------------------------------------------------------- processo
def abrir_chamados(pedidos: list[dict], api, modo_teste: bool) -> list[dict]:
    """Abre um chamado por pedido. Devolve [{id_pedido, nome, cpf, situacao, chamado, detalhe, corpo?}].
    situacao: aberto | teste | ja_aberto | invalido | incerto | erro."""
    unidades = ler_unidades()
    existentes = chamados_existentes(api) if api else {}
    resultados = []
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
        if erros:
            fim("invalido", detalhe="; ".join(erros))
            continue

        anterior = ultimo_registro(id_pedido)
        if anterior and anterior.get("situacao") == "aberto":
            fim("ja_aberto", anterior.get("chamado"), f"aberto em {anterior.get('data')}")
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
        if acao == "abrir" and len(argv) > 2:
            res = abrir_chamados(ler_pedidos_csv(argv[2]), api, ag.MODO_TESTE)
            ruins = [r for r in res if r["situacao"] in ("erro", "incerto")]
            emitir(ok=not ruins, fim=True, total=len(res),
                   por_situacao={s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}})
            return 1 if ruins else 0
    except sults_api.ApiTokenInvalido:
        emitir(ok=False, motivo="a API recusou o token (401): gere um token v2 novo")
        return 2
    except (sults_api.ApiErro, ValueError, OSError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=False, motivo="uso: abertura_chamados.py abrir <pedidos.csv> | aprender-unidades [qtd]")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
