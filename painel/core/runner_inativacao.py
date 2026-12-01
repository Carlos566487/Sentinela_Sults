# -*- coding: utf-8 -*-
"""Executor do robô de inativação para uma lista de CPFs conferidos no painel.

Roda com o Python do .venv do projeto (onde estão Playwright e python-dotenv):

    <Sentinela_Sults>\\.venv\\Scripts\\python.exe runner_inativacao.py <pasta_do_agente> <entrada.json>

Reaproveita SEM ALTERAR o agente_inativacao_sults.py: login, passos 15 a 29 (inativar_pessoa),
travas de segurança (ParadaControlada) e a rastreabilidade em historico/rastreabilidade.csv.

Cada resultado é impresso numa linha  "@@RESULTADO {json}"  para o painel ler.
As demais linhas são o log normal do robô.
"""
import json
import os
import sys

MARCA = "@@RESULTADO "


def emitir(**dados):
    print(MARCA + json.dumps(dados, ensure_ascii=False), flush=True)


def main() -> int:
    pasta_agente, arquivo_entrada = sys.argv[1], sys.argv[2]
    with open(arquivo_entrada, encoding="utf-8") as f:
        itens = json.load(f)

    os.chdir(pasta_agente)
    sys.path.insert(0, pasta_agente)
    import agente_inativacao_sults as ag  # noqa: E402  (config, .env e logging do próprio robô)

    log = ag.log
    if not ag.USUARIO or not ag.SENHA:
        for it in itens:
            emitir(item=it["item"], estado="erro", mensagem="SULTS_USUARIO/SULTS_SENHA vazios no .env do robô")
        return 2

    import encerramento_api as enc  # noqa: E402  (mesma pasta deste arquivo)
    import inativacao_email as pos  # noqa: E402  (pasta do robô)

    base_execucao = ag.ID_EXECUCAO
    log.info("PAINEL - %d CPF(s) recebidos para inativação%s", len(itens), " (MODO_TESTE)" if ag.MODO_TESTE else "")
    api = enc.preparar_api(ag, log)

    pendentes = list(itens)
    with ag.sync_playwright() as pw:
        log.info("1º - Abrindo navegador (%s)", ag.CANAL_NAVEGADOR)
        navegador = pw.chromium.launch(
            channel=ag.CANAL_NAVEGADOR or None, headless=ag.HEADLESS, slow_mo=ag.LENTIDAO_MS,
            args=["--start-maximized"],
        )
        contexto = navegador.new_context(no_viewport=True, locale="pt-BR")
        try:
            pagina = contexto.new_page()
            pagina.set_default_timeout(ag.TIMEOUT_MS)
            log.info("2º - Acessando %s", ag.URL)
            pagina.goto(ag.URL, wait_until="domcontentloaded")
            ag.login_se_preciso(pagina, ("3º", "4º", "6º"))

            for n, it in enumerate(itens, start=1):
                # id de tratamento único por CPF, mesmo quando vários CPFs vêm do mesmo chamado
                ag.ID_EXECUCAO = f"{base_execucao}-{n:02d}"
                ag._TRATAMENTOS.clear()
                cpf = it["cpf"]
                dados = {"cpf": cpf, "cpf_formatado": ag.formatar_cpf(cpf), "nome": it.get("nome", ""),
                         "cnpj": it.get("cnpj", "")}
                chamado = str(it.get("chamado") or "painel")
                log.info("PAINEL - [%d/%d] chamado #%s | CPF %s", n, len(itens), chamado, ag.mascarar_cpf(cpf))
                id_trat = ag.armazenar_rastreio(chamado, dados)

                estado, detalhe, pessoa = "erro", "", None
                for tentativa in range(1, ag.MAX_TENTATIVAS + 1):
                    try:
                        estado = ag.inativar_pessoa(contexto, dados)
                        detalhe = ""
                        if estado in ("ok", "teste"):  # lê a página da pessoa antes de fechar as guias
                            pessoa = pos.ler_pessoa_na_tela(contexto, log)
                    except ag.ParadaControlada as motivo:
                        estado, detalhe = "parada", str(motivo)
                        log.error("PARADA - %s", motivo)
                    except Exception as erro:  # noqa: BLE001
                        estado, detalhe = "erro", str(erro)
                        log.exception("Erro na inativação: %s", erro)
                    finally:
                        for extra in contexto.pages[1:]:  # fecha as guias abertas pelo passo 15
                            try:
                                extra.close()
                            except Exception:  # noqa: BLE001
                                pass
                    if estado != "repetir":
                        break
                    log.warning("29.2 - nova tentativa %d de %d", tentativa + 1, ag.MAX_TENTATIVAS)

                resultado = {"ok": "inativado", "teste": "modo_teste", "repetir": "nao_confirmado"}.get(estado, estado)
                # depois do 29.1 (antes de encerrar): e-mail do colaborador no cPanel e planilha definitiva
                email = pos.apos_inativar(ag, api, chamado, dados, pessoa, estado, id_trat, "painel", log)
                reg = dict(enc.SEM_ENCERRAMENTO)
                if estado == "ok":  # garantia do 29.1 -> encerra o chamado (se a API estiver ligada)
                    reg = enc.encerrar(ag, api, chamado, dados, id_trat, log)
                    if reg["erro"]:
                        resultado, detalhe = "inativado_sem_fechar_chamado", reg["erro"]
                extras = ({"interacao_id": reg["interacao_id"], "chamado_fechado": reg["chamado_fechado"]}
                          if hasattr(ag, "modo_ativo") else {})
                ag.finalizar_rastreio(chamado, dados, resultado, detalhe, **extras)
                mensagens = {
                    "ok": "Pessoa inativada e conferida (botão verde 'Ativar Pessoa')",
                    "teste": "MODO_TESTE: fluxo validado até a confirmação, ninguém foi inativado",
                    "repetir": f"Inativação não confirmada após {ag.MAX_TENTATIVAS} tentativas",
                }
                mensagem = detalhe or mensagens.get(estado, estado)
                if email.get("texto"):
                    mensagem += f" · {email['texto']}"
                if reg["chamado_fechado"] != "nao":
                    mensagem += f" · chamado #{chamado} encerrado ({reg['chamado_fechado']})"
                emitir(item=it["item"], estado=estado, mensagem=mensagem, chamado_fechado=reg["chamado_fechado"],
                       erro_encerramento=reg["erro"], id_tratamento=f"{ag.ID_EXECUCAO}-{chamado}")
                pendentes.remove(it)
        except Exception as erro:  # noqa: BLE001  (ex.: falha de login: nenhum CPF processado)
            log.exception("Falha geral do robô: %s", erro)
            for it in pendentes:
                emitir(item=it["item"], estado="erro", mensagem=f"Robô interrompido: {erro}")
        finally:
            try:
                navegador.close()
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
