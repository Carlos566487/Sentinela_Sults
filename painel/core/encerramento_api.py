# -*- coding: utf-8 -*-
"""Encerramento de chamados pela API, usado pelos executores do painel (runner_*.py).

Reaproveita o robô (agente_inativacao_sults.py, v3.0):
  - modo_ativo()/criar_api(): a API só é usada se USAR_API e os ids/token estiverem no .env do robô;
  - registrar_no_chamado_api(): mensagem de encerramento + RESOLVED (+ concluir, se FECHAR_CHAMADO=concluir)
    e registro em historico/chamados_encerrados.csv. Respeita MODO_TESTE e FECHAR_CHAMADO.

Só é chamado depois da GARANTIA do passo 29.1 (botão verde "Ativar Pessoa").
"""

SEM_ENCERRAMENTO = {"interacao_id": "", "chamado_fechado": "nao", "erro": ""}


def preparar_api(ag, log):
    """Cliente da API, ou None se o encerramento estiver desligado/indisponível."""
    if not hasattr(ag, "modo_ativo"):
        log.info("PAINEL - Robô anterior à v3.0: chamados não serão encerrados pela API")
        return None
    modo, motivo = ag.modo_ativo()
    if modo != "api":
        log.info("PAINEL - Encerramento de chamados pela API desligado (%s)", motivo)
        return None
    try:
        api = ag.criar_api()
    except Exception as erro:  # noqa: BLE001
        log.warning("PAINEL - API indisponível (%s): chamados não serão encerrados", type(erro).__name__)
        return None
    log.info("PAINEL - Chamados com inativação confirmada serão encerrados (FECHAR_CHAMADO=%s%s)",
             ag.FECHAR_CHAMADO, ", MODO_TESTE: nada será enviado" if ag.MODO_TESTE else "")
    return api


def encerrar(ag, api, chamado, dados, id_tratamento, log) -> dict:
    """Encerra o chamado (só nº numérico de chamado real). Devolve {interacao_id, chamado_fechado, erro}."""
    if api is None:
        return dict(SEM_ENCERRAMENTO)
    if not str(chamado).isdigit():
        log.info("PAINEL - '%s' não é um nº de chamado da SULTS: encerramento não se aplica", chamado)
        return dict(SEM_ENCERRAMENTO)
    return ag.registrar_no_chamado_api(api, str(chamado), dados, id_tratamento, origem="painel")
