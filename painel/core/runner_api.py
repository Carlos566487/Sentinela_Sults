# -*- coding: utf-8 -*-
"""Consultas e ações rápidas na API do SULTS, SEM abrir o navegador (Python do .venv do projeto).

    <Sentinela_Sults>\\.venv\\Scripts\\python.exe runner_api.py <pasta_do_agente> status
    <Sentinela_Sults>\\.venv\\Scripts\\python.exe runner_api.py <pasta_do_agente> devolver <chamado> <arquivo_mensagem.txt>

status   -> chamados de inativação abertos (com você / na Fila), com o CPF lido do formulário de cada um.
classificar -> todos os chamados abertos, por situação (não assumido / recebido / outro responsável) e assunto.
devolver -> devolve o chamado ao solicitante (Aguardando solicitante) pedindo a correção dos dados.

Saída: uma linha "@@RESULTADO {json}". O token NUNCA é impresso.
"""
import json
import os
import sys

MARCA = "@@RESULTADO "


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def _ultimo_resultado(ag) -> dict:
    return {l.get("chamado"): l.get("resultado") for l in ag._ler_rastreio()}


def status(ag) -> int:
    login_ok = bool(ag.USUARIO and ag.SENHA)
    modo, motivo = ag.modo_ativo()
    base = dict(login_ok=login_ok, modo=modo, motivo=motivo, fechar=ag.FECHAR_CHAMADO)
    if modo != "api":
        emitir(ok=False, **base, chamados=[])
        return 0
    try:
        api = ag.criar_api()
        lista = api.listar_chamados(categoryId=int(ag.SULTS_CATEGORIA_INATIVACAO_ID), status=ag.STATUS_BUSCA_API)
    except ag.sults_api.ApiTokenInvalido:
        emitir(ok=False, **base | {"motivo": "a API recusou o token (401): gere um token v2 novo"}, chamados=[])
        return 2
    except ag.sults_api.ApiErro as erro:
        emitir(ok=False, **base | {"motivo": f"API do SULTS indisponível: {erro}"}, chamados=[])
        return 1

    robo = str(ag.SULTS_API_USUARIO_ID)
    ultimo = _ultimo_resultado(ag)
    chamados = []
    for c in sorted(lista, key=lambda c: c.get("openedAt") or ""):
        resp = ag._responsavel_id(c)
        onde = "robo" if resp == robo else ("fila" if not resp else "outro")
        if onde == "outro":
            continue
        numero = str(c.get("id"))
        cpf_bruto, nome, cnpj, leitura, corrigido = "", "", "", "", None
        try:
            eventos = api.timeline(numero)
            achados = ag.sults_api.extrair_dados_formulario(eventos)
            try:
                corrigido, _quando = ag.cpf_da_resposta(eventos)
            except ag.ParadaControlada:
                corrigido, leitura_resposta = None, "varios_cpfs"
            else:
                leitura_resposta = ""
            if corrigido:  # o solicitante respondeu com o CPF (vale o mais recente)
                cpf_bruto, leitura = corrigido, "ok"
                nome = ((achados[0].get("nome") if achados else "") or "").strip()
                cnpj = "".join(ch for ch in ((achados[0].get("cnpj") if achados else "") or "") if ch.isdigit())
            elif leitura_resposta:
                leitura = leitura_resposta
            elif achados:
                validos = [a for a in achados if ag.normalizar_cpf(a["cpf"])]
                escolhido = validos[-1] if validos else achados[-1]
                cpf_bruto = "".join(ch for ch in escolhido["cpf"] if ch.isdigit())
                nome = (achados[0].get("nome") or "").strip()
                cnpj = "".join(ch for ch in (achados[0].get("cnpj") or "") if ch.isdigit())
                leitura = "ok" if validos else "cpf_invalido"
                if len({ag.normalizar_cpf(a["cpf"]) for a in validos}) > 1:
                    leitura = "varios_cpfs"
            else:
                leitura = "sem_cpf"
        except ag.sults_api.ApiErro:
            leitura = "api_falhou"
        chamados.append({
            "chamado": numero, "aberto_em": c.get("openedAt") or "", "situacao": c.get("status") or "",
            "solicitante": (c.get("requesterUser") or {}).get("name") or "",
            "unidade": (c.get("company") or {}).get("name") or "",
            "onde": onde, "cpf": cpf_bruto, "nome": nome, "cnpj": cnpj, "leitura": leitura,
            "cpf_da_resposta": bool(corrigido),
            "ultimo_resultado": ultimo.get(numero, ""),
        })
    emitir(ok=True, **base, chamados=chamados)
    return 0


def devolver(ag, chamado: str, arquivo: str) -> int:
    with open(arquivo, encoding="utf-8") as f:
        mensagem = f.read()
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        emitir(ok=False, chamado=chamado, motivo=f"API desligada ({motivo})")
        return 1
    try:
        interacao = ag.pedir_correcao_api(ag.criar_api(), chamado, mensagem)
    except ag.sults_api.ApiErro as erro:
        emitir(ok=False, chamado=chamado, motivo=str(erro))
        return 1
    emitir(ok=True, chamado=chamado, interacao_id=interacao, teste=ag.MODO_TESTE)
    return 0


def classificar(ag, departamento: str | None) -> int:
    """Lê os chamados abertos pela API e os classifica (core/classificacao_chamados.py)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import classificacao_chamados as cc  # noqa: E402  (mesma pasta deste arquivo)

    modo, motivo = ag.modo_ativo()
    if modo != "api":
        emitir(ok=False, motivo=f"API desligada ({motivo})")
        return 1
    try:
        lista = ag.criar_api().listar_chamados(status=",".join(cc.STATUS_ABERTOS))
    except ag.sults_api.ApiTokenInvalido:
        emitir(ok=False, motivo="a API recusou o token (401): gere um token v2 novo")
        return 2
    except ag.sults_api.ApiErro as erro:
        emitir(ok=False, motivo=f"API do SULTS indisponível: {erro}")
        return 1
    emitir(ok=True, **cc.classificar_chamados(lista, ag.SULTS_API_USUARIO_ID, departamento))
    return 0


def main() -> int:
    pasta_agente, acao = sys.argv[1], sys.argv[2]
    os.chdir(pasta_agente)
    sys.path.insert(0, pasta_agente)
    import agente_inativacao_sults as ag  # noqa: E402
    if acao == "status":
        return status(ag)
    if acao == "classificar":
        dep = sys.argv[3] if len(sys.argv) > 3 else "Tecnologia"
        return classificar(ag, None if dep.lower() == "todos" else dep)
    if acao == "devolver":
        return devolver(ag, sys.argv[3], sys.argv[4])
    emitir(ok=False, motivo=f"ação desconhecida: {acao}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
