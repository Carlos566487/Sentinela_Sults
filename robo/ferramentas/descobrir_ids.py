# -*- coding: utf-8 -*-
"""
Descobre os ids que o modo API precisa, a partir de um chamado que já existe.

Uso (na pasta do projeto):
    ..\\.venv\\Scripts\\python ferramentas\\descobrir_ids.py 2694

Mostra:
  - category.id / category.name          -> SULTS_CATEGORIA_INATIVACAO_ID
  - assigneeUser.id / assigneeUser.name  -> SULTS_API_USUARIO_ID (se o chamado estiver com o usuário do robô)
  - os eventos da timeline (tipo e os primeiros 300 caracteres da mensagem, sem tags),
    para conferir se o formulário com "CPF do colaborador" aparece na API.

Só LÊ a API: não altera nada na SULTS. Precisa apenas de SULTS_API_TOKEN no .env.
"""
import os
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

from dotenv import load_dotenv  # noqa: E402

import sults_api  # noqa: E402


def mostrar(rotulo: str, valor) -> None:
    print(f"  {rotulo:<28} {valor if valor not in (None, '') else '(vazio)'}")


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("Uso: python ferramentas/descobrir_ids.py <nº do chamado>   (ex.: 2694)")
        return 1
    numero = int(sys.argv[1])

    load_dotenv(PASTA / ".env")
    token = os.getenv("SULTS_API_TOKEN", "").strip()
    if not token:
        print("Preencha SULTS_API_TOKEN no .env (token v2: Segurança > API > Gestão de Tokens v2).")
        return 2
    # Esta ferramenta só LÊ: o id do usuário (autor de interações) não é usado, por isso vai 0.
    # Assim ela funciona mesmo antes de SULTS_API_USUARIO_ID estar preenchido corretamente.
    api = sults_api.SultsAPI(token, 0, base_url=os.getenv("SULTS_API_URL", sults_api.URL_PADRAO))
    for nome in ("SULTS_API_USUARIO_ID", "SULTS_CATEGORIA_INATIVACAO_ID"):
        valor = os.getenv(nome, "").strip()
        if valor and not valor.isdigit():
            print(f"ATENÇÃO: {nome}={valor!r} no .env não é um número. Use o id mostrado abaixo.")

    try:
        # sem filtro de status a API traz só os abertos; se não achar, tenta também os resolvidos/concluídos
        chamados = api.listar_chamados(id=numero)
        if not chamados:
            chamados = api.listar_chamados(id=numero, status="RESOLVED,CLOSED")
    except sults_api.ApiTokenInvalido:
        print("A API recusou o token (401). Confira se é um token v2 e se foi copiado inteiro.")
        return 2
    except sults_api.ApiErro as erro:
        print(f"Erro da API: {erro}")
        return 1
    if not chamados:
        print(f"Chamado #{numero} não encontrado pela API.")
        return 1

    c = chamados[0]
    categoria, responsavel = c.get("category") or {}, c.get("assigneeUser") or {}
    print(f"\nChamado #{c.get('id')} - {c.get('subject')}")
    mostrar("status", c.get("status"))
    mostrar("aberto em (UTC)", c.get("openedAt"))
    mostrar("solicitante", (c.get("requesterUser") or {}).get("name"))
    mostrar("unidade", (c.get("company") or {}).get("name"))
    print("\nAssunto (category)  -> SULTS_CATEGORIA_INATIVACAO_ID")
    mostrar("category.id", categoria.get("id"))
    mostrar("category.name", categoria.get("name"))
    print("\nResponsável (assigneeUser)  -> SULTS_API_USUARIO_ID, se for o usuário do robô")
    mostrar("assigneeUser.id", responsavel.get("id"))
    mostrar("assigneeUser.name", responsavel.get("name"))

    try:
        eventos = api.timeline(numero)
    except sults_api.ApiErro as erro:
        print(f"\nTimeline indisponível: {erro}")
        return 1
    print(f"\nTimeline ({len(eventos)} evento(s)):")
    for ev in sorted(eventos, key=lambda e: e.get("createdAt") or ""):
        mensagem = ((ev.get("comment") or {}).get("messageHtml")) or ""
        texto = " | ".join(sults_api.html_para_texto(mensagem).splitlines())[:300]
        autor = (ev.get("user") or {}).get("name") or "?"
        print(f"  - {ev.get('createdAt')}  {ev.get('type')}  ({autor})")
        if texto:
            print(f"      {texto}")

    achados = sults_api.extrair_dados_formulario(eventos)
    print()
    if achados:
        cpf = "".join(ch for ch in achados[0]["cpf"] if ch.isdigit())
        print(f"OK: 'CPF do colaborador' encontrado na API (CPF {cpf[:3]}.***.***-{cpf[-2:]}). "
              "O passo 13 vai usar a API.")
    else:
        print("ATENÇÃO: 'CPF do colaborador' NÃO apareceu na timeline. O passo 13 vai ler o CPF pela tela.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
