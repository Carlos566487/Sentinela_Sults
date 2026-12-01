# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Cadastro REAL de colaboradores na SULTS pela API v2 (módulo Empresas).

Origem dos dados: planilhas. O painel exporta para um CSV as linhas escolhidas (pedidos do Forms em
Controle_Acesso_SULTS.xlsx ou a "Planilha para Preenchimento SULTS" anexada ao chamado) e chama este módulo.
Ele também roda sozinho:

    ..\\.venv\\Scripts\\python cadastro_colaboradores.py cadastrar colaboradores.csv   (respeita MODO_TESTE do .env)
    ..\\.venv\\Scripts\\python cadastro_colaboradores.py sincronizar                    (unidades e cargos da SULTS)

CSV de entrada (";", UTF-8): id_pedido;nome;cpf;celular;email;cnpj;unidade_id;cargo;job_title_id;tipo;login
  - unidade_id: código da loja na SULTS (companyId); vazio = procura pelo CNPJ em unidades_sults.csv
  - job_title_id: código do cargo na SULTS (vazio = procura pelo nome do cargo em cargos_sults.csv)
  - tipo: EMPLOYEE (padrão), OWNER ou CONTRACTOR

Endpoint: POST /api/v2/empresa/user/add com nome, CPF, e-mails, telefones (com pelo menos um celular) e o vínculo
(unidade = companyId pelo CNPJ, cargo = jobTitleId, tipo). A API cadastra a PESSOA; login e visão de acesso não
fazem parte deste endpoint.

Garantias:
  - MODO_TESTE=true: valida tudo e mostra o cadastro que seria enviado, sem criar nada.
  - Sem duplicar: o registro local (historico/colaboradores_criados.csv) é conferido pelo CPF antes de criar.
  - Falha de rede/5XX na criação NÃO é repetida: a linha fica "incerto" e, na próxima execução, é conferida na
    SULTS (colaboradores criados desde a tentativa, na mesma unidade e com o mesmo nome) antes de nova tentativa.
  - Token nunca em log/print/exceção; CPF mascarado no log.

Saída para o painel: linhas "@@RESULTADO {json}". Códigos: 0 ok, 1 erro/incerto, 2 token/config,
3 módulo Empresas indisponível para a rede (pedir liberação à SULTS).
"""
import csv
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))

import agente_inativacao_sults as ag  # noqa: E402  (.env, log diário e cliente da API)
import sults_api  # noqa: E402

log = ag.log
MARCA = "@@RESULTADO "

TIPO_PADRAO = os.getenv("CADASTRO_TIPO_PADRAO", "EMPLOYEE").strip().upper()
ARQ_CRIADOS = ag.PASTA_HISTORICO / "colaboradores_criados.csv"
ARQ_UNIDADES = BASE / "unidades_sults.csv"     # cnpj;unidade_id;... (compartilhado com abertura_chamados.py)
ARQ_CARGOS = BASE / "cargos_sults.csv"         # id;nome;ativo
CAMPOS_CRIADOS = ["data", "id_pedido", "colaborador_id", "situacao", "cpf", "cpf_formatado", "nome", "cnpj_loja",
                  "unidade_id", "cargo_id", "tipo", "login", "id_execucao", "tentativa_utc", "detalhe"]
CAMPOS_ENTRADA = ["id_pedido", "nome", "cpf", "celular", "email", "cnpj", "unidade_id", "cargo", "job_title_id",
                  "tipo", "login"]
TIPOS_POR_QUALIFICACAO = {"funcionario": "EMPLOYEE", "proprietario": "OWNER", "terceirizado": "CONTRACTOR"}


class ModuloIndisponivel(Exception):
    """O módulo Empresas da API respondeu 5XX/403 para a rede: precisa ser liberado pela SULTS."""


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def chave(texto) -> str:
    """Minúsculas, sem acentos e espaços simples (para comparar nomes de pessoas e de cargos)."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip().lower()


def tipo_do_vinculo(valor) -> str:
    v = str(valor or "").strip()
    if v.upper() in sults_api.TIPOS_VINCULO:
        return v.upper()
    return TIPOS_POR_QUALIFICACAO.get(chave(v), TIPO_PADRAO)


# ---------------------------------------------------------------------------- referências (unidades e cargos)
def _ler_csv(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _gravar_csv(caminho: Path, campos: list[str], linhas: list[dict]) -> None:
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)


def ler_unidades() -> dict:
    return {so_digitos(l.get("cnpj")): l for l in _ler_csv(ARQ_UNIDADES) if so_digitos(l.get("cnpj"))}


def ler_cargos() -> dict:
    """{nome normalizado: id} dos cargos ativos."""
    return {chave(l.get("nome")): l.get("id") for l in _ler_csv(ARQ_CARGOS)
            if l.get("id") and str(l.get("ativo", "true")).lower() != "false"}


def sincronizar(api) -> dict:
    """Atualiza unidades_sults.csv (CNPJ -> companyId) e cargos_sults.csv pela API (só leitura na SULTS)."""
    try:
        unidades = api.listar_unidades()
        cargos = api.listar_cargos()
    except (sults_api.ApiIndisponivel, sults_api.ApiSemPermissao, sults_api.ApiNaoEncontrado) as erro:
        raise ModuloIndisponivel(str(erro)) from erro
    atuais = ler_unidades()
    for u in unidades:
        cnpj = sults_api.cnpj_da_unidade(u)
        if len(cnpj) == 14:
            anterior = atuais.get(cnpj, {})
            atuais[cnpj] = anterior | {"cnpj": cnpj, "unidade_id": str(u.get("id")), "nome_unidade": u.get("name", "")}
    _gravar_csv(ARQ_UNIDADES, ["cnpj", "unidade_id", "solicitante_id", "nome_unidade", "chamado_origem"],
                list(atuais.values()))
    _gravar_csv(ARQ_CARGOS, ["id", "nome", "ativo"],
                [{"id": c.get("id"), "nome": c.get("name", ""), "ativo": str(c.get("active", True)).lower()}
                 for c in cargos])
    log.info("Referências SULTS: %d unidades com CNPJ, %d cargos", len(atuais), len(cargos))
    return {"unidades": len(atuais), "cargos": len(cargos)}


# ---------------------------------------------------------------------------- registro local
def ler_criados() -> list[dict]:
    return _ler_csv(ARQ_CRIADOS)


def ultimo_por_cpf(cpf: str) -> dict | None:
    linhas = [l for l in ler_criados() if l.get("cpf") == cpf]
    return linhas[-1] if linhas else None


def registrar(linha_entrada: dict, situacao: str, colaborador_id="", detalhe="", corpo=None, tentativa_utc="") -> None:
    cpf = so_digitos(linha_entrada.get("cpf"))
    afil = (corpo or {}).get("affiliation", {})
    linha = {"data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "id_pedido": linha_entrada.get("id_pedido", ""),
             "colaborador_id": colaborador_id, "situacao": situacao, "cpf": cpf, "cpf_formatado": ag.formatar_cpf(cpf),
             "nome": (corpo or {}).get("name") or linha_entrada.get("nome", ""),
             "cnpj_loja": so_digitos(linha_entrada.get("cnpj")), "unidade_id": afil.get("companyId", ""),
             "cargo_id": afil.get("jobTitleId", ""), "tipo": afil.get("type", ""),
             "login": linha_entrada.get("login", ""), "id_execucao": ag.ID_EXECUCAO, "tentativa_utc": tentativa_utc,
             "detalhe": detalhe}
    destino = ARQ_CRIADOS
    for _ in range(2):
        try:
            novo = not destino.exists()
            with open(destino, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=CAMPOS_CRIADOS, delimiter=";", extrasaction="ignore")
                if novo:
                    w.writeheader()
                w.writerow(linha)
            return
        except PermissionError:  # aberto no Excel: grava numa cópia para não perder o registro
            destino = ag.PASTA_HISTORICO / f"colaboradores_criados_pendente_{ag.ID_EXECUCAO}.csv"
            log.warning("colaboradores_criados.csv está aberto (Excel?). Registro salvo em %s", destino.name)


# ---------------------------------------------------------------------------- montagem
def resolver(linha: dict, unidades: dict, cargos: dict) -> tuple[dict | None, list[str]]:
    """Linha da planilha -> (corpo da API, problemas)."""
    problemas = []
    cnpj = so_digitos(linha.get("cnpj"))
    unidade_id = so_digitos(linha.get("unidade_id")) or (unidades.get(cnpj) or {}).get("unidade_id", "")
    if len(cnpj) != 14:
        problemas.append("CNPJ da loja inválido")
    elif not unidade_id:
        problemas.append("loja sem código de unidade na SULTS (rode 'sincronizar')")
    cargo_id = so_digitos(linha.get("job_title_id")) or cargos.get(chave(linha.get("cargo")), "")
    if not cargo_id:
        problemas.append(f"cargo '{linha.get('cargo') or '—'}' sem código na SULTS (preencha em Fontes e regras)")
    if not ag.cpf_valido(so_digitos(linha.get("cpf"))):
        problemas.append("CPF inválido")
    try:
        corpo = sults_api.SultsAPI.corpo_colaborador(
            linha.get("nome"), linha.get("cpf"), [linha.get("email")], [linha.get("celular")],
            unidade_id or "0", cargo_id or "0", tipo_do_vinculo(linha.get("tipo")))
    except ValueError as erro:
        msg = str(erro)
        if not (msg.startswith("CPF") and "CPF inválido" in problemas) and "código" not in msg:
            problemas.append(msg)  # unidade/cargo já foram explicados acima
        corpo = None
    if problemas:
        return None, list(dict.fromkeys(problemas))
    return corpo, []


def mascarado(corpo: dict) -> dict:
    """Corpo para mostrar no painel (prévia do Teste) com CPF e telefones mascarados."""
    c = json.loads(json.dumps(corpo))
    c["cpf"] = ag.mascarar_cpf(c["cpf"])
    c["phones"] = [t[:2] + "*****" + t[-2:] for t in c.get("phones", [])]
    return c


def ja_existe_na_sults(api, registro: dict, corpo_nome: str) -> str:
    """Para uma tentativa 'incerta': procura colaborador criado desde a tentativa, na mesma unidade e com o mesmo
    nome. Devolve o id encontrado ou ''."""
    try:
        desde = datetime.strptime(registro.get("tentativa_utc"), "%Y-%m-%dT%H:%M:%SZ") - timedelta(minutes=5)
    except (TypeError, ValueError):
        return ""
    filtros = {"createdAfter": desde.strftime("%Y-%m-%dT%H:%M:%SZ")}
    if str(registro.get("unidade_id") or "").isdigit():
        filtros["companyId"] = int(registro["unidade_id"])
    for c in api.listar_colaboradores(**filtros):
        if chave(c.get("name")) == chave(corpo_nome):
            return str(c.get("id"))
    return ""


# ---------------------------------------------------------------------------- processo
def cadastrar(linhas: list[dict], api, modo_teste: bool) -> list[dict]:
    """Um cadastro por linha. situacao: criado | ja_criado | teste | invalido | incerto | erro | indisponivel."""
    unidades, cargos = ler_unidades(), ler_cargos()
    resultados = []
    vistos = set()
    log.info("Cadastro de colaboradores: %d linha(s) · %s", len(linhas), "MODO_TESTE" if modo_teste else "produção")
    for linha in linhas:
        cpf = so_digitos(linha.get("cpf"))
        base = {"id_pedido": str(linha.get("id_pedido", "")), "nome": linha.get("nome", ""), "cpf": cpf,
                "login": linha.get("login", "")}

        def fim(situacao, colaborador_id="", detalhe="", **extra):
            r = base | {"situacao": situacao, "colaborador_id": str(colaborador_id or ""), "detalhe": detalhe} | extra
            resultados.append(r)
            emitir(**r)
            log.info("Cadastro %s (%s): %s %s %s", base["id_pedido"] or "—", ag.mascarar_cpf(cpf), situacao,
                     f"id {colaborador_id}" if colaborador_id else "", detalhe)
            return r

        if cpf in vistos:
            fim("invalido", detalhe="CPF repetido nesta lista")
            continue
        vistos.add(cpf)
        corpo, problemas = resolver(linha, unidades, cargos)
        if problemas:
            fim("invalido", detalhe="; ".join(problemas))
            continue

        anterior = ultimo_por_cpf(cpf)
        if anterior and anterior.get("situacao") == "criado":
            fim("ja_criado", anterior.get("colaborador_id"), f"cadastrado em {anterior.get('data')}")
            continue
        if anterior and anterior.get("situacao") == "incerto" and api is not None:
            try:
                achado = ja_existe_na_sults(api, anterior, corpo["name"])
            except (sults_api.ApiIndisponivel, sults_api.ApiSemPermissao, sults_api.ApiNaoEncontrado) as erro:
                raise ModuloIndisponivel(str(erro)) from erro
            if achado:
                if not modo_teste:
                    registrar(linha, "criado", achado, "confirmado na SULTS após tentativa sem resposta", corpo)
                fim("ja_criado", achado, "a tentativa anterior sem resposta tinha criado o cadastro")
                continue

        if modo_teste:
            fim("teste", detalhe="nada foi criado (MODO_TESTE)", corpo=mascarado(corpo))
            continue

        tentativa = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            novo = api.criar_colaborador(corpo)
        except sults_api.ApiResultadoIncerto as erro:
            registrar(linha, "incerto", detalhe=str(erro), corpo=corpo, tentativa_utc=tentativa)
            fim("incerto", detalhe="sem resposta da SULTS: o cadastro pode ter sido criado. Será conferido antes de "
                                   "qualquer nova tentativa.")
            continue
        except sults_api.ApiSemPermissao as erro:
            raise ModuloIndisponivel(str(erro)) from erro
        except sults_api.ApiTokenInvalido:
            raise
        except sults_api.ApiErro as erro:
            registrar(linha, "erro", detalhe=str(erro), corpo=corpo)
            fim("erro", detalhe=str(erro))
            continue
        registrar(linha, "criado", novo, "cadastrado pela API", corpo, tentativa)
        fim("criado", novo, "colaborador cadastrado na SULTS")
    return resultados


def ler_linhas_csv(caminho: str) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    faltam = [c for c in ("nome", "cpf", "cnpj") if linhas and c not in linhas[0]]
    if faltam:
        raise ValueError(f"CSV sem as colunas: {', '.join(faltam)} (esperado: {';'.join(CAMPOS_ENTRADA)})")
    return linhas


def main(argv: list[str]) -> int:
    acao = argv[1] if len(argv) > 1 else ""
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        emitir(ok=False, motivo=f"API desligada: {motivo}")
        return 2
    try:
        api = ag.criar_api()
        if acao == "sincronizar":
            emitir(ok=True, **sincronizar(api))
            return 0
        if acao == "cadastrar" and len(argv) > 2:
            res = cadastrar(ler_linhas_csv(argv[2]), api, ag.MODO_TESTE)
            ruins = [r for r in res if r["situacao"] in ("erro", "incerto")]
            emitir(ok=not ruins, fim=True, total=len(res),
                   por_situacao={s: sum(r["situacao"] == s for r in res) for s in {r["situacao"] for r in res}})
            return 1 if ruins else 0
    except ModuloIndisponivel as erro:
        emitir(ok=False, indisponivel=True,
               motivo=f"Módulo Empresas da API indisponível para a rede ({erro}). Peça a liberação à SULTS.")
        return 3
    except sults_api.ApiTokenInvalido:
        emitir(ok=False, motivo="a API recusou o token (401): gere um token v2 novo")
        return 2
    except (sults_api.ApiErro, ValueError, OSError) as erro:
        emitir(ok=False, motivo=str(erro))
        return 1
    emitir(ok=False, motivo="uso: cadastro_colaboradores.py cadastrar <colaboradores.csv> | sincronizar")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
