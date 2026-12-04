"""Criação de usuário pelos chamados da SULTS ("Solicitação de Criação de Usuário").

  1. Consulta pela API os chamados do assunto (Fila e recebidos) e extrai nome, CPF, telefone, cargo, diretor,
     CNPJ, visão e o número do chamado.
  2. Confere o CPF com a Base SULTS e decide o caminho: Novo, Já cadastrado ou Devolver ao solicitante.
  3. Novo: o robô assume, cadastra pela tela, cria o e-mail com a mesma senha, responde e encerra.
     Já cadastrado: aguarda o mapeamento da troca de senha pela tela (prints).
"""
import pandas as pd
import streamlit as st

import config
from core import abertura_chamados as abertura
from core import armazenamento as arm
from core import criacao_chamados as cc
from core import fontes, planilha_cadastros as pc, regras, robo_inativacao as robo, ui
from core import validacao as v

MODOS = {"teste": "Teste", "real": "Produção"}
ICONES = {cc.NOVO: "🆕", cc.JA_CADASTRADO: "🔁", cc.DEVOLVER: "↩️", cc.CONFERIR: "🔎", cc.AGUARDANDO: "⏳",
          cc.OUTRO: "👤"}
RESULTADOS = {"concluido": ("✅", "Concluído, respondido e encerrado"), "conferir": ("🔎", "Conferir (nada alterado)"), "teste": ("🧪", "Teste OK (nada salvo)"),
              "ja_existe": ("🔁", "Já existe na SULTS"), "invalido": ("✏️", "Dados a corrigir"),
              "nao_mapeado": ("🗺️", "Tela não mapeada"), "erro": ("⛔", "Erro")}

base, arq_base = fontes.base_sults()
diretores, _arq_dir = fontes.diretores_sults()
nomes_diretores = {v.sem_acento(n).lower().split()[0] + " " + v.sem_acento(n).lower().split()[-1]
                   for n in diretores["nome"] if len(n.split()) >= 2}
robo_ok, robo_info = robo.disponivel()
cfg = robo.config_robo() if robo_ok else {"api_ok": False, "login_ok": False, "cpanel_ok": False,
                                          "motivo": robo_info, "fechar": "nao"}
ocupado = robo.execucao_em_andamento() if robo_ok else None


def _diretor(nome: str) -> str:
    """Diretor do chamado, marcado quando está no relatório de diretores (primeiro + último nome)."""
    partes = v.sem_acento(str(nome or "")).lower().split()
    if not partes or not nomes_diretores:
        return nome or ""
    return f"{nome} ✓" if f"{partes[0]} {partes[-1]}" in nomes_diretores else f"{nome} (não está no relatório)"


def _hora(iso: str) -> str:
    try:
        return (pd.to_datetime(iso, utc=True) - pd.Timedelta(hours=3)).strftime("%d/%m %H:%M")
    except (ValueError, TypeError):
        return ""


# ================================================================== topo
with st.container(border=True):
    c1, c2 = st.columns([3, 2], vertical_alignment="center")
    with c1:
        chips = st.container(horizontal=True, gap="small")
        for ok, sim, nao, icone in ((robo_ok, "Robô instalado", "Robô não encontrado", "smart_toy"),
                                    (cfg.get("api_ok"), "API ligada", "API desligada", "api"),
                                    (cfg.get("login_ok"), "Login da SULTS", "Login não configurado", "key"),
                                    (cfg.get("cpanel_ok"), "cPanel configurado", "cPanel não configurado", "mail")):
            chips.badge(sim if ok else nao, icon=f":material/{icone}:", color="green" if ok else "red")
        idade = fontes.idade_arquivo_dias(arq_base)
        texto_base = (f"Base SULTS: `{arq_base.name}` · {len(base):,} linhas · atualizada há {idade} dia(s)"
                      .replace(",", ".") if arq_base else "Base SULTS: nenhuma exportação na pasta (usando exemplo)")
        if arq_base is None or (idade or 0) > config.BASE_SULTS_ALERTA_DIAS:
            st.caption(f":orange[:material/warning: {texto_base}. Atualize em **Fontes e regras > Base SULTS** "
                       "antes de atender: quem foi cadastrado depois dela aparece como novo.]")
        else:
            st.caption(texto_base)
        if ocupado:
            st.caption(f":material/hourglass_top: Robô ocupado: {ocupado.get('descricao', '')}. Aguarde terminar.")
    with c2:
        modo = st.segmented_control("Modo de execução", list(MODOS), format_func=MODOS.get, default="teste",
                                    key="cri_modo", disabled=not robo_ok,
                                    help="Teste: lê tudo e preenche a tela sem salvar; não assume, não cria e-mail e "
                                         "não responde. Produção: assume, cadastra, cria o e-mail e responde.") or "teste"
        st.badge("Ações reais na SULTS e no cPanel" if modo == "real" else "Teste: nada é salvo",
                 icon=":material/warning:" if modo == "real" else ":material/science:",
                 color="red" if modo == "real" else "blue")
        zap_ok = cc.whatsapp_configurado()
        msg_modo = st.segmented_control(
            "Mensagem de encerramento", ["whatsapp", "padrao"], default="whatsapp" if zap_ok else "padrao",
            format_func={"whatsapp": "Modelo WhatsApp", "padrao": "Padrão"}.get, key="cri_msg_modo",
            help="Modelo WhatsApp: o texto de boas-vindas da Diniz (dados de acesso, links, app e suporte), publicado "
                 "no chamado e pronto para copiar. Padrão: resumo com usuário, e-mail e senha.") or "padrao"
        if not zap_ok:
            msg_modo = "padrao"
            st.caption(":orange[Modelo WhatsApp indisponível: preencha MENSAGEM_TELEFONE_SUPORTE no .env do robô.]")
        st.caption(f"Encerramento depois de responder: **{cfg.get('fechar', 'nao')}** (FECHAR_CHAMADO no .env do "
                   "robô). Senha provisória: DF@ano# + 5 letras do primeiro nome, igual na SULTS e no e-mail.")
modo_teste = modo != "real"

# ================================================================== consulta
a, b = st.columns([3, 1], vertical_alignment="bottom")
a.markdown("#### :material/person_add: Chamados de criação de usuário")
if b.button("Consultar chamados", icon=":material/refresh:", type="primary", width="stretch",
            disabled=not (robo_ok and cfg.get("api_ok"))):
    with st.spinner("Lendo os chamados e os formulários pela API…"):
        st.session_state.cri_lista = cc.listar()
    st.session_state.pop("cri_resultados", None)

lista = st.session_state.get("cri_lista")
if not cfg.get("api_ok"):
    st.info(f"A API do SULTS não está configurada no robô: {cfg.get('motivo', '')}", icon=":material/api:")
if lista is None:
    st.caption("Clique em **Consultar chamados** para ler a Fila e os chamados recebidos (só leitura).")
    st.stop()
if not lista.get("ok"):
    st.error(f"Consulta não concluída: {lista.get('motivo', '')}", icon=":material/error:")
    st.stop()

ocupados = regras.logins_ocupados(base) | abertura.logins_email()
analise = cc.analisar(lista["chamados"], base, arm.ler_regras(), set(ocupados), abertura.logins_email())
por = {k: [x for x in analise if x["caminho"] == k] for k in ICONES}
m = st.columns(5)
m[0].metric("Chamados", len(analise), border=True)
m[1].metric("Novos", len(por[cc.NOVO]), border=True)
m[2].metric("Já cadastrados", len(por[cc.JA_CADASTRADO]), border=True)
m[3].metric("Devolver", len(por[cc.DEVOLVER]), border=True)
m[4].metric("Conferir / outros", len(analise) - len(por[cc.NOVO]) - len(por[cc.JA_CADASTRADO]) - len(por[cc.DEVOLVER]),
            border=True)

tabela = pd.DataFrame([{
    "Chamado": x["chamado"], "Caminho": f"{ICONES[x['caminho']]} {x['caminho']}",
    "Onde": {"fila": "Fila", "robo": "Recebido", "outro": "Outro responsável"}.get(x.get("onde"), ""),
    "Aberto em": _hora(x.get("aberto_em")), "Colaborador": v.normalizar_nome(x.get("nome")),
    "CPF": v.mascarar_cpf(x["cpf"]) + (" (da resposta)" if x.get("cpf_da_resposta") else ""),
    "Telefone": v.formatar_telefone(x.get("telefone")), "Cargo": x.get("cargo", ""),
    "Diretor": _diretor(x.get("diretor", "")), "CNPJ": v.formatar_cnpj(x.get("cnpj")),
    "Visão pedida": x.get("visao_pedida", ""),
    "Login": x.get("login", ""), "Observação": x.get("observacao", ""),
} for x in analise])
st.dataframe(tabela, hide_index=True, height=min(38 + 35 * len(tabela), 460))
st.caption(f"Consultado pela API · robô = usuário {lista.get('robo_id', '?')} · CPF mascarado na tela.")

aba_novo, aba_dev, aba_ja = st.tabs([f"Novos ({len(por[cc.NOVO])})", f"Devolver ({len(por[cc.DEVOLVER])})",
                                     f"Já cadastrados ({len(por[cc.JA_CADASTRADO])})"])

# ================================================================== atender (novos e já cadastrados)
def secao_atender(candidatos: list[dict], chave: str, explicacao: str):
    if not candidatos:
        st.caption("Nenhum chamado pronto para atender.")
        return
    st.caption(explicacao)
    opcoes = {x["chamado"]: f"#{x['chamado']} · {v.normalizar_nome(x.get('nome'))} · login {x['login'] or '(da tela)'}"
              for x in candidatos}
    escolhidos = st.multiselect("Chamados a atender", list(opcoes), format_func=opcoes.get, key=f"cri_escolha_{chave}",
                                placeholder="Escolha um ou mais chamados")
    pode = (robo_ok and cfg.get("login_ok") and cfg.get("cpanel_ok") and not ocupado and bool(escolhidos)
            and (modo_teste or ui.tem_operador()))
    if not modo_teste and not ui.tem_operador():
        st.caption(":orange[Informe o operador na barra lateral para atender em Produção.]")
    rotulo = "Atender em Produção" if not modo_teste else "Testar atendimento"
    if st.button(rotulo, type="primary", icon=":material/play_arrow:", disabled=not pode, key=f"cri_ir_{chave}"):
        itens = [cc.item_para_robo(x, msg_modo) for x in candidatos if x["chamado"] in escolhidos]
        andamento = st.status(f"Atendendo {len(itens)} chamado(s)…", expanded=True)

        def ao_res(d):
            if d.get("chamado"):
                ic, tit = RESULTADOS.get(d.get("situacao"), ("•", d.get("situacao")))
                andamento.markdown(f"{ic} **#{d['chamado']}** {d.get('nome', '')} · {tit}")

        try:
            _log, resultados, fim = cc.atender(itens, modo_teste, ui.operador(), ao_res)
        except robo.RoboOcupado as erro:
            andamento.update(label=str(erro), state="error")
            resultados, fim = [], {}
        resultados = [r for r in resultados if r.get("chamado")]
        andamento.update(label=f"Atendimento · {fim.get('mensagem', 'terminado')}",
                         state="complete" if fim.get("codigo") == 0 else "error", expanded=False)
        if not modo_teste:
            por_chamado = {x["chamado"]: x for x in candidatos}
            concl = [cc.registro_planilha(por_chamado[r["chamado"]], r, ui.operador())
                     for r in resultados if r.get("situacao") == "concluido" and r["chamado"] in por_chamado]
            if concl:
                ok, texto = pc.registrar(concl)
                (st.success if ok else st.warning)(texto or "Planilha de cadastros atualizada.")
        st.session_state[f"cri_resultados_{chave}"] = resultados

    if res := st.session_state.get(f"cri_resultados_{chave}"):
        st.dataframe(pd.DataFrame([{
            "Chamado": r["chamado"], "Colaborador": r.get("nome", ""), "Login": r.get("login", ""),
            "Resultado": " ".join(RESULTADOS.get(r.get("situacao"), ("", r.get("situacao")))),
            "Detalhe": r.get("detalhe", "")} for r in res]), hide_index=True)
        por_chamado = {x["chamado"]: x for x in candidatos}
        for r in res:
            a = por_chamado.get(r["chamado"])
            if a and r.get("situacao") in ("concluido", "teste") and zap_ok:
                texto, aviso = cc.texto_whatsapp(a, r)
                with st.expander(f"Mensagem para o WhatsApp · #{r['chamado']} {v.normalizar_nome(a.get('nome'))}"):
                    if texto:
                        st.code(texto, language="text", wrap_lines=True)
                        st.caption("Use o botão de copiar no canto do bloco. Tem a senha provisória: não encaminhe "
                                   "para outras pessoas.")
                    else:
                        st.warning(aviso)
            elif r.get("previa"):
                with st.expander(f"Prévia da resposta no chamado #{r['chamado']} (senha oculta)"):
                    st.html(r["previa"])


with aba_novo:
    secao_atender(por[cc.NOVO], "novo",
                  "Para cada chamado escolhido: assume (se estiver na Fila), cadastra a pessoa e o login pela tela, "
                  "cria o e-mail corporativo com a **mesma senha** e responde no chamado (resposta pública com "
                  "usuário, e-mail e senha). Se a tela disser que o CPF já existe, nada é alterado.")

# ================================================================== DEVOLVER
with aba_dev:
    if not por[cc.DEVOLVER]:
        st.caption("Nenhum chamado com dados inválidos.")
    for x in por[cc.DEVOLVER]:
        with st.container(border=True):
            st.markdown(f"**#{x['chamado']}** · {v.normalizar_nome(x.get('nome'))} · :red[{x['observacao']}]")
            msg = st.text_area("Mensagem ao solicitante (resposta pública)", x["mensagem"], key=f"cri_msg_{x['chamado']}",
                               height=110)
            if st.button("Devolver ao solicitante" + (" (Teste)" if modo_teste else ""), key=f"cri_dev_{x['chamado']}",
                         icon=":material/undo:", disabled=not (robo_ok and cfg.get("api_ok") and msg.strip()
                                                               and (modo_teste or ui.tem_operador()))):
                r = cc.devolver(x["chamado"], msg, modo_teste, ui.operador())
                if not r.get("ok"):
                    st.error(f"Não devolvido: {r.get('motivo', '')}")
                elif r.get("teste"):
                    st.info("Teste: a mensagem NÃO foi enviada. Em Produção o chamado vai para Aguardando solicitante.")
                else:
                    st.success(f"Chamado #{x['chamado']} devolvido ao solicitante (interação {r.get('interacao_id')}).")

# ================================================================== JÁ CADASTRADOS
with aba_ja:
    if por[cc.JA_CADASTRADO]:
        st.dataframe(pd.DataFrame([{
            "Chamado": x["chamado"], "Colaborador": v.normalizar_nome(x.get("nome")), "Login na base": x["login_base"],
            "Mesma loja": "sim" if x["mesma_loja"] else "não (trocar vínculo)",
            "Caixa no cPanel": "existe" if x["tem_caixa"] else "não existe (criar)",
            "O que será feito": x["observacao"]} for x in por[cc.JA_CADASTRADO]]), hide_index=True)
    secao_atender([x for x in por[cc.JA_CADASTRADO] if x["mesma_loja"]], "existente",
                  "Para cada chamado escolhido: assume (se estiver na Fila), abre a pessoa pela tela (Verificar CPF > "
                  "Editar pessoa já existente), define a **nova senha** (Alterar Senha > Definir Senha Manualmente > "
                  "Salvar), troca a senha do e-mail no cPanel (ou cria a caixa) com a **mesma senha** e responde no "
                  "chamado. Pessoa **inativa**: antes, **Ativar Pessoa** (print 7_G). Pessoa em **outra loja**: o "
                  "robô para sem alterar nada (a troca de vínculo aguarda prints).")
