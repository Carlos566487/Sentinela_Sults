"""Cadastro de colaboradores: Planilha 1 (pedidos do Forms), Planilha 2 (planilha do chamado do diretor) ou as duas.

Processo de cada colaborador (as duas planilhas):
  1. Abrir o chamado "Solicitação de Criação de Usuário" (antes do cadastro), um por colaborador;
  2. Cadastrar a pessoa e o login na SULTS: à mão (Manual) ou pelo robô, pela tela da SULTS (navegador) ou
     pela API (só a pessoa; depende do módulo Empresas);
  3. Concluir o cadastro: o robô cria a caixa login@franquias.oticasdiniz.com.br no cPanel (mesma senha provisória da
     SULTS, quando o cPanel está configurado) e conclui o chamado do colaborador. Na Planilha 2 publica no chamado do diretor
     (interação pública) nome, login e senha provisória; quando todas as linhas da planilha estão resolvidas,
     publica o resumo e conclui o chamado do diretor.
"""
import io
import re
from datetime import date, datetime

import pandas as pd
import streamlit as st

import config
from core import armazenamento as arm
from core import abertura_chamados as abertura
from core import fontes, planilha_cadastros as pc, planilha_diretor as p2, regras, robo_inativacao as robo, sults, ui
from core import validacao as v

FONTES = {"p1": "Forms (Planilha 1)", "p2": "Diretores (Planilha 2)"}
ORIGEM_DA_FONTE = {"p1": "Planilha 1", "p2": "Planilha 2"}
FLUXO = "Cadastro de colaboradores"

resp, origem_p1 = fontes.respostas()
base, _ = fontes.base_sults()
unid = fontes.unidades()
regras_cargo = arm.ler_regras()
resp = resp.assign(origem="Planilha 1", chamado_origem="", linha="", qualificacao="", login_planilha="")
todos = regras.enriquecer_pedidos(pd.concat([resp, p2.pedidos()], ignore_index=True), base, unid)
chamados_abertos = abertura.chamado_por_pedido()   # {id do pedido: nº do chamado do colaborador}
concluidos = abertura.chamados_concluidos()         # ids com o chamado do colaborador já concluído
com_email = abertura.email_configurado()            # cria o e-mail no cPanel ao concluir o cadastro
caixas_criadas = abertura.caixas_criadas()          # {id do pedido: login} das caixas que o robô já criou

st.session_state.setdefault("criacao_ver", 0)
if pc.pendentes():  # cadastros que não entraram na planilha única porque ela estava aberta no Excel
    pc.gravar_pendentes()

with st.container(border=True):
    c_fon, c_cad, c_ch = st.columns([1.2, 1, 1], gap="large")
    with c_fon:
        fontes_sel = st.pills(
            "Pedidos a atender", list(FONTES), format_func=FONTES.get, selection_mode="multi",
            default=list(FONTES), key="cad_fontes",
            help="Planilha 1: pedidos do Forms (Controle_Acesso_SULTS.xlsx). Planilha 2: planilhas enviadas pelos "
                 "diretores no chamado Solicitação de Criação de Acessos Via Planilha.")
        if origem_p1 != "planilha":
            st.caption(":orange[:material/info: Planilha 1 com dados de exemplo.]")
        else:
            st.caption(":material/info: Cada colaborador ganha um chamado antes e o encerramento depois do cadastro.")
    with c_cad:
        modo_cad, cli = sults.escolher_modo()
    with c_ch:
        ok_robo, info_robo = abertura.disponivel()
        cfg_api = robo.config_robo() if ok_robo else {"api_ok": False, "motivo": info_robo}
        ok_ch = ok_robo and cfg_api["api_ok"]
        modo_ch = st.segmented_control(
            "Chamados na SULTS", ["teste", "real"], default="teste", key="cad_ch_modo",
            format_func={"teste": "Teste", "real": "Produção"}.get,
            help="Vale para abrir e concluir os chamados dos colaboradores e o chamado do diretor. Teste: mostra o "
                 "que seria enviado, sem enviar nada e sem mudar o status do pedido.") or "teste"
        ch_teste = modo_ch == "teste"
        if not ok_ch:
            st.caption(f":red[:material/link_off: Indisponível: {info_robo if not ok_robo else cfg_api['motivo']}.]")
        elif ch_teste:
            st.caption(":blue[:material/science: **Teste:** nada é aberto nem concluído.]")
        else:
            st.caption(":red[:material/warning: **Produção:** abre e conclui chamados de verdade.]")

# ------------------------------------------------------------------ apoio
def referencia(r) -> str:
    return f"Chamado {r['chamado_origem']} · linha {r['linha']}" if r["origem"] == "Planilha 2" else f"Forms {r['id']}"


def _primeiro_nome(nome: str) -> str:
    return (v.normalizar_nome(nome).split(" ") or [""])[0]


def texto_criado(nome, login, senha=""):
    if senha:
        return (f"Olá, {_primeiro_nome(nome)}! Seu acesso ao SULTS, à Universidade Diniz e ao e-mail corporativo foi "
                f"criado.\nUsuário: {login}\nE-mail corporativo: {login}@{config.DOMINIO_EMAIL}\n"
                f"Senha provisória: {senha} (vale para a SULTS e para o e-mail; troque no primeiro acesso)")
    return (f"Olá, {_primeiro_nome(nome)}! Seu acesso ao SULTS e à Universidade Diniz foi criado.\n"
            f"Usuário: {login}\nE-mail corporativo: {login}@{config.DOMINIO_EMAIL}\n"
            "A senha provisória será enviada separadamente e deve ser trocada no primeiro acesso.")


def texto_ja_tem(nome, login):
    return (f"Olá, {_primeiro_nome(nome)}! Você já possui usuário no SULTS: {login}.\n"
            "Use a opção \"Esqueci minha senha\" na tela de login. Se não conseguir, responda esta mensagem "
            "que redefinimos a senha para você.")


def texto_recusado(nome, motivo):
    return (f"Olá, {_primeiro_nome(nome)}! Não conseguimos concluir seu pedido de acesso ao SULTS: {motivo}.\n"
            "Por favor, envie o formulário novamente com os dados corretos.")


def senha_sugerida(nome: str) -> str:
    """Padrão da planilha do diretor: DF@<ano>#<5 letras do primeiro nome> (ver planilha_diretor.gerar_senha)."""
    return p2.gerar_senha(nome)


def cadastro_direto() -> bool:
    """Opção 'Cadastrar sem chamado': conclui o cadastro de quem ainda não tem o chamado do colaborador aberto."""
    return st.session_state.get("cad_chamado_regra") == "direto"


def publicar_ao_diretor() -> bool:
    """Opção do quadro 2 e 3: publicar nome, login e senha no chamado do diretor (Planilha 2). Padrão: não publica."""
    return st.session_state.get("cad_diretor_aviso") == "publicar"


def pela_tela() -> bool:
    """O robô cadastra pela tela da SULTS (cria também login e senha provisória)."""
    return modo_cad != "simulacao" and sults.meio_atual() == "tela"


def meio_txt() -> str:
    return "pela tela" if pela_tela() else "pela API"


def falta_criar_na_sults(r) -> bool:
    """Teste/Produção (robô): só conclui quem o robô já criou na SULTS (tem colaborador_id). No Manual quem cria é a
    equipe, e a conclusão pede a confirmação. A conclusão em teste (nada enviado) não é barrada."""
    return modo_cad != "simulacao" and not ch_teste and not str(r.get("colaborador_id") or "").strip()


def usa_senha(r) -> bool:
    """A senha provisória é necessária: e-mail no cPanel, Planilha 2 publicada ao diretor ou cadastro pela tela."""
    return com_email or (r["origem"] == "Planilha 2" and publicar_ao_diretor()) or pela_tela()


def ocupados_agora() -> set:
    """Logins indisponíveis: Base SULTS + caixas que já existem no cPanel."""
    return regras.logins_ocupados(base) | abertura.logins_email()


def login_ja_criado(r) -> str:
    """Login já gravado no pedido ou da caixa de e-mail que o robô já criou para ele (execução interrompida)."""
    return r["login_criado"] or caixas_criadas.get(r["id"], "")


def login_sugerido(r, ocupados: set) -> str:
    if login_ja_criado(r):
        return login_ja_criado(r)
    if r.get("login_planilha") and r["login_planilha"] not in ocupados:
        return r["login_planilha"]
    return v.sugerir_login(r["nome"], ocupados)[0]


# ------------------------------------------------------------------ chamado do diretor (Planilha 2)
def resumo_da_planilha(chamado: str) -> list[dict] | None:
    """Linhas do resumo final, ou None se ainda houver linha sem desfecho (status final)."""
    linhas = todos[todos["chamado_origem"] == str(chamado)]
    if linhas.empty:
        return None
    status = arm.ler_status().set_index("id").to_dict("index")
    ch, conc = abertura.chamado_por_pedido(), abertura.chamados_concluidos()
    saida = []
    for _, r in linhas.iterrows():
        s = status.get(r["id"], {})
        if s.get("status") not in config.STATUS_FINAIS:
            return None
        recusado = s["status"].startswith("Recusado")
        saida.append({
            "chamado_origem": str(chamado), "linha": r["linha"], "nome": v.normalizar_nome(r["nome"]),
            "resultado": (f"Recusado: {s.get('observacoes') or 'dados incorretos'}" if recusado
                          else "Cadastrado" if s["status"] == "Cadastrado" else "Já possuía usuário"),
            "login": "" if recusado else s.get("login_criado", ""),
            "chamado": ch.get(r["id"], "") if r["id"] in conc else ""})
    return sorted(saida, key=lambda x: int(x["linha"]) if str(x["linha"]).isdigit() else 0)


def concluir_chamado_diretor(chamado: str, modo_teste: bool) -> dict:
    linhas = resumo_da_planilha(chamado)
    if linhas is None:
        return {"situacao": "pendente", "detalhe": "ainda há linhas sem desfecho"}
    r = abertura.concluir_origem(linhas, modo_teste)
    if r.get("situacao") in ("concluido", "ja_concluido") and not modo_teste:
        p2.marcar_concluido(chamado)
    arm.registrar(FLUXO, "Concluir chamado do diretor" + (" (teste)" if modo_teste else ""),
                  "Sucesso" if r.get("situacao") in ("concluido", "ja_concluido", "teste") else "Falha",
                  ui.operador(), referencia=f"Chamado {chamado}", detalhe=str(r.get("detalhe", ""))[:300])
    return r


def verificar_diretor(chamado: str) -> str:
    """Depois de uma linha da Planilha 2 ter desfecho: conclui o chamado do diretor se for a última (Produção)."""
    if not chamado or ch_teste or not ok_ch or resumo_da_planilha(chamado) is None:
        return ""
    r = concluir_chamado_diretor(chamado, modo_teste=False)
    if r.get("situacao") in ("concluido", "ja_concluido"):
        return f" Todas as linhas da planilha foram resolvidas: chamado do diretor #{chamado} concluído com o resumo."
    return f" Não consegui concluir o chamado do diretor #{chamado}: {r.get('detalhe', '')}"


# ------------------------------------------------------------------ registro de desfechos
def concluir(r, status, acao, resultado: sults.Resultado, login="", obs="", resposta=""):
    """Desfecho sem chamado de cadastro (já tinha usuário, recusa, atendimentos da Planilha 1)."""
    extra = ""
    if resultado.ok and not resultado.teste:
        arm.gravar_status(r["id"], status=status, login_criado=login or r["login_criado"],
                          data_liberacao=date.today().isoformat() if status in ("Cadastrado", "Liberado") else "",
                          responsavel=ui.operador(), observacoes=obs)
        if r["origem"] == "Planilha 2":
            extra = verificar_diretor(r["chamado_origem"])
    arm.registrar(FLUXO, acao + (" (teste)" if resultado.teste else ""), "Sucesso" if resultado.ok else "Falha",
                  ui.operador(), referencia=referencia(r), cpf=v.mascarar_cpf(r["cpf_d"]), nome=r["nome"],
                  login=login or r["login_atual"], cnpj=r["cnpj_d"], detalhe=resultado.mensagem)
    st.session_state.criacao_msg = ("ok" if resultado.ok else "erro", resultado.mensagem + extra,
                                    resposta if resultado.ok and not resultado.teste and r["origem"] == "Planilha 1"
                                    else "")
    st.session_state.criacao_ver += 1
    st.rerun()


def registrar_pessoa_api(r, dados: dict, res: sults.Resultado, acao: str):
    """Cadastro da pessoa pelo robô (passo 2, pela tela ou pela API). Não é o desfecho: o e-mail, o chamado e o
    status Cadastrado vêm em 'Concluir cadastro'."""
    if res.ok and not res.teste and res.colaborador_id:
        quem = ("pessoa e login criados pela tela" if res.colaborador_id == "tela"
                else f"pessoa criada na SULTS (id {res.colaborador_id})")
        arm.gravar_status(r["id"], status="Em análise", login_criado=dados["login"], responsavel=ui.operador(),
                          colaborador_id=res.colaborador_id, observacoes=f"{quem}; falta concluir o cadastro")
    arm.registrar(FLUXO, acao + (" (teste)" if res.teste else ""), "Sucesso" if res.ok else "Falha", ui.operador(),
                  referencia=referencia(r), cpf=v.mascarar_cpf(r["cpf_d"]), nome=dados["nome"], login=dados["login"],
                  cnpj=r["cnpj_d"], detalhe=res.mensagem[:300])


def dados_para_api(r, nome, cpf_d, tel, cnpj_d, cargo, login, senha="", unidade="") -> dict:
    """Dados do cadastro pelo robô. senha e unidade são usadas pelo cadastro pela tela (a API não usa a senha)."""
    visao, qualif = regras.visao_do_cargo(cargo, regras_cargo)
    return dict(id_pedido=r["id"], nome=v.normalizar_nome(nome), cpf=cpf_d, telefone=v.so_digitos(tel), cnpj=cnpj_d,
                cargo=cargo, login=login, email=f"{login}@{config.DOMINIO_EMAIL}", visao=visao,
                qualificacao=r["qualificacao"] or qualif, job_title_id=regras.codigo_do_cargo(cargo, regras_cargo),
                senha=senha or (senha_sugerida(nome) if pela_tela() else ""), unidade=unidade or r["unidade"])


# ------------------------------------------------------------------ concluir cadastro (passo 3)
def registro_cadastro(it: dict, res: dict) -> dict:
    """Linha da planilha única de cadastros (dados conferidos na tela têm prioridade sobre os do pedido)."""
    r = it["r"]
    return {
        "Pedido": r["id"], "Origem": r["origem"], "Referência": referencia(r),
        "Chamado do colaborador": res.get("chamado", ""),
        "Chamado do diretor": r["chamado_origem"] if r["origem"] == "Planilha 2" else "",
        "Nome": v.normalizar_nome(it.get("nome") or r["nome"]),
        "CPF": v.formatar_cpf(it.get("cpf") or r["cpf_d"]),
        "Celular": v.formatar_telefone(it.get("telefone") or r["telefone"]),
        "CNPJ da loja": v.formatar_cnpj(it.get("cnpj") or r["cnpj_d"]),
        "Unidade": it.get("unidade") or r["unidade"], "Cargo": it.get("cargo") or r["cargo"],
        "Login SULTS": it["login"], "E-mail corporativo": f"{it['login']}@{config.DOMINIO_EMAIL}",
        "Senha provisória": it["senha"],
        "E-mail no cPanel": "Criado pelo sistema" if com_email else "Não criado (cPanel desligado)",
        "Operador": ui.operador(),
    }


def secao_planilha_cadastros():
    df, pend = pc.ler(), pc.pendentes()
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    c1.markdown(f"#### :material/table_view: Planilha de cadastros · {len(df)} registro(s)")
    c1.caption(f"Base única de cadastro e rastreabilidade, atualizada a cada cadastro concluído e a cada e-mail "
               f"criado em Produção · `{pc.caminho()}`")
    if dados := pc.conteudo():
        c2.download_button("Baixar planilha", dados, pc.caminho().name, icon=":material/download:",
                           key="cad_pc_baixar", width="stretch")
    if pend:
        a, b = st.columns([3, 1], vertical_alignment="center")
        a.warning(f"{len(pend)} registro(s) aguardando gravação: a planilha está aberta no Excel. Feche o arquivo e "
                  "clique em **Gravar pendentes**.", icon=":material/lock:")
        if b.button("Gravar pendentes", icon=":material/save:", key="cad_pc_pend", width="stretch"):
            ok, texto = pc.gravar_pendentes()
            st.session_state.criacao_msg = ("ok" if ok else "erro", texto, "")
            st.rerun()
    if df.empty:
        st.caption("Nenhum cadastro registrado ainda. Os registros entram aqui quando um cadastro é concluído em "
                   "Produção.")
        return
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    busca = a.text_input("Buscar", placeholder="nome, login, e-mail, CPF ou pedido", key="cad_pc_busca",
                         icon=":material/search:")
    ver_senha = b.toggle("Mostrar senhas", key="cad_pc_senha",
                         help="A planilha tem CPF e senha provisória: não compartilhe fora da equipe.")
    vista = df if ver_senha else df.drop(columns=["Senha provisória"], errors="ignore")
    if busca.strip():
        vista = vista[vista.astype(str).apply(lambda c: c.str.contains(busca.strip(), case=False, regex=False))
                      .any(axis=1)]
    st.dataframe(vista, hide_index=True, height=min(38 + 35 * len(vista), 520))
    st.caption(f"{len(vista)} de {len(df)} registro(s).")


def finalizar(itens: list[dict], modo_teste: bool):
    """itens: [{"r": linha do pedido, "login", "senha", "nome"}]. Conclui os chamados pelo robô e grava o status."""
    por_id = {it["r"]["id"]: it for it in itens}
    direto = cadastro_direto()
    linhas = [{"id_pedido": it["r"]["id"], "chamado": chamados_abertos.get(it["r"]["id"], ""),
               "sem_chamado": "1" if direto and it["r"]["id"] not in chamados_abertos else "",
               "informar_diretor": "1" if publicar_ao_diretor() else "0",
               "nome": v.normalizar_nome(it.get("nome") or it["r"]["nome"]), "cpf": it["r"]["cpf_d"],
               "login": it["login"], "email": f"{it['login']}@{config.DOMINIO_EMAIL}",
               "senha": it["senha"] if usa_senha(it["r"]) else "", "operador": ui.operador()}
              for it in itens]
    andamento = st.status(f"{'Testando' if modo_teste else 'Concluindo'} {len(linhas)} cadastro(s)…", expanded=True)

    def ao_res(d):
        if d.get("id_pedido"):
            icone, titulo = abertura.SITUACOES.get(d["situacao"], ("•", d["situacao"]))
            andamento.markdown(f"{icone} **{referencia(por_id[d['id_pedido']]['r'])}** · {titulo}"
                               + (f" · chamado **#{d['chamado']}**" if d.get("chamado") else ""))

    _log, res, fim = abertura.encerrar(linhas, modo_teste, ao_res)
    tratados = [x for x in res if x.get("id_pedido")]
    falha_geral = next((x for x in res if x.get("ok") is False and not x.get("fim")), None)
    andamento.update(label=falha_geral["motivo"] if falha_geral and not tratados
                     else f"Concluído: {len(tratados)} cadastro(s)", state="error" if fim.get("codigo") else "complete",
                     expanded=False)
    origens = set()
    for x in tratados:
        it = por_id[x["id_pedido"]]
        r = it["r"]
        if x["situacao"] == "concluido":
            arm.gravar_status(r["id"], status="Cadastrado", login_criado=it["login"],
                              data_liberacao=date.today().isoformat(), responsavel=ui.operador(),
                              observacoes=(f"chamado #{x['chamado']} concluído" if x.get("chamado")
                                           else "cadastro direto, sem chamado do colaborador")
                                          + ("; diretor informado" if r["origem"] == "Planilha 2"
                                             and publicar_ao_diretor() else ""))
            if r["origem"] == "Planilha 2":
                origens.add(r["chamado_origem"])
        arm.registrar(FLUXO, "Concluir cadastro" + (" (teste)" if modo_teste else ""),
                      "Sucesso" if x["situacao"] in ("concluido", "teste") else "Falha", ui.operador(),
                      referencia=referencia(r) + (f" · Chamado {x['chamado']}" if x.get("chamado") else ""),
                      cpf=v.mascarar_cpf(r["cpf_d"]), nome=v.normalizar_nome(it.get("nome") or r["nome"]),
                      login=it["login"], cnpj=r["cnpj_d"], detalhe=str(x.get("detalhe", ""))[:300])
    avisos = [verificar_diretor(o) for o in sorted(origens)]
    planilha = pc.registrar([registro_cadastro(por_id[x["id_pedido"]], x) for x in tratados
                             if x["situacao"] == "concluido"]) if not modo_teste else (True, "")
    # senha provisória na tela para a equipe entregar: Planilha 1 com e-mail e Planilha 2 sem publicar ao diretor
    senhas_p1 = [{"Colaborador": v.normalizar_nome(por_id[x["id_pedido"]].get("nome") or por_id[x["id_pedido"]]["r"]["nome"]),
                  "Login": por_id[x["id_pedido"]]["login"],
                  "E-mail": f"{por_id[x['id_pedido']]['login']}@{config.DOMINIO_EMAIL}",
                  "Senha provisória": por_id[x["id_pedido"]]["senha"]}
                 for x in tratados if x["situacao"] == "concluido" and por_id[x["id_pedido"]]["senha"]
                 and ((com_email and por_id[x["id_pedido"]]["r"]["origem"] == "Planilha 1")
                      or (por_id[x["id_pedido"]]["r"]["origem"] == "Planilha 2" and not publicar_ao_diretor()))]
    st.session_state.cad_fim = {"teste": modo_teste, "resultados": tratados, "log": _log,
                                "falha": (falha_geral or {}).get("motivo", "") if not tratados else "",
                                "diretores": [a.strip() for a in avisos if a], "senhas_p1": senhas_p1,
                                "planilha": planilha}
    if len(itens) == 1 and itens[0]["r"]["origem"] == "Planilha 1" and tratados \
            and tratados[0]["situacao"] == "concluido":
        st.session_state.criacao_msg = ("ok", ("Cadastro concluído e chamado encerrado" if tratados[0].get("chamado")
                                               else "Cadastro concluído (sem chamado do colaborador)")
                                        + (" (e-mail corporativo criado)." if com_email else "."),
                                        texto_criado(itens[0].get("nome") or itens[0]["r"]["nome"], itens[0]["login"],
                                                     itens[0]["senha"] if com_email else ""))
        st.session_state.cad_fim["senhas_p1"] = []  # já vai na resposta sugerida
    st.session_state.criacao_ver += 1
    st.rerun()


def mostrar_resultado_conclusao():
    ultimo = st.session_state.get("cad_fim")
    if not ultimo:
        return
    with st.container(border=True):
        st.markdown(f"**Resultado {'do teste da conclusão' if ultimo['teste'] else 'da conclusão dos cadastros'}**")
        if ultimo["falha"]:
            st.error(f"Não foi possível concluir: {ultimo['falha']}", icon=":material/error:")
        for aviso in ultimo["diretores"]:
            st.success(aviso, icon=":material/task_alt:")
        gravou, texto_planilha = ultimo.get("planilha") or (True, "")
        if texto_planilha:
            (st.success if gravou else st.warning)(texto_planilha, icon=":material/table_view:")
        if ultimo.get("senhas_p1"):
            st.warning("Entregue a cada colaborador o login e a senha provisória (vale para a SULTS"
                       + (" e para o e-mail" if com_email else "") + "; troca no primeiro acesso). A senha não foi "
                       "publicada no chamado do diretor. Os dados também ficam na planilha de cadastros.",
                       icon=":material/key:")
            st.dataframe(pd.DataFrame(ultimo["senhas_p1"]), hide_index=True)
        res = ultimo["resultados"]
        if res:
            st.dataframe(pd.DataFrame([{
                "": abertura.SITUACOES.get(x["situacao"], ("•", ""))[0],
                "Pedido": x["id_pedido"], "Colaborador": x.get("nome", ""),
                "Resultado": abertura.SITUACOES.get(x["situacao"], ("", x["situacao"]))[1],
                "Chamado": f"#{x['chamado']}" if x.get("chamado") else "", "Detalhe": x.get("detalhe", ""),
            } for x in res]), hide_index=True, column_config={"": st.column_config.TextColumn(width="small")})
            previa = next((x["previa"] for x in res if x.get("previa")), None)
            if previa:
                with st.expander("Prévia das interações (senha mascarada)", icon=":material/visibility:"):
                    st.caption("No chamado do colaborador:")
                    if previa.get("conclusao"):
                        st.html(previa["conclusao"])
                    else:
                        st.caption("Cadastro direto: não há chamado do colaborador.")
                    if previa.get("diretor"):
                        st.caption("No chamado do diretor (interação pública):")
                        st.html(previa["diretor"])
        if ultimo.get("log"):
            with st.expander("Registro técnico", icon=":material/terminal:"):
                st.code("\n".join(ultimo["log"][-200:]), language=None)
        if st.button("Fechar resultado", key="cad_fim_fechar", icon=":material/close:",
                     help="Fecha o quadro e tira da tela as senhas da Planilha 1."):
            st.session_state.pop("cad_fim", None)
            st.rerun()


@st.dialog("Concluir cadastros e encerrar chamados", width="large")
def dialogo_concluir(lote: pd.DataFrame):
    lote = lote[~lote.apply(falta_criar_na_sults, axis=1)] if not lote.empty else lote
    st.write(("O robô já criou a pessoa e o login na SULTS; confirme para criar o e-mail e registrar. "
              if modo_cad != "simulacao" else
              "Crie na tela da SULTS a pessoa e o login de cada colaborador, com a senha provisória da tabela, e "
              "depois confirme aqui. ")
             + ("O robô cria o e-mail corporativo no cPanel com a mesma senha, " if com_email else "O robô ")
             + "conclui o chamado de cada um"
             + (" e, na Planilha 2, publica nome, login e senha provisória no chamado do diretor."
                if publicar_ao_diretor() else ". Nada é publicado no chamado do diretor até o resumo final (sem senhas)."))
    ocupados = ocupados_agora()
    linhas = []
    for _, r in lote.iterrows():
        login = login_sugerido(r, ocupados)
        ocupados.add(login)
        linhas.append({"Concluir": True, "Origem": referencia(r), "Nome": v.normalizar_nome(r["nome"]),
                       "Login": login,
                       "Senha provisória": senha_sugerida(r["nome"]) if usa_senha(r) else "",
                       "Chamado": f"#{chamados_abertos[r['id']]}" if r["id"] in chamados_abertos
                       else "sem chamado (direto)" if cadastro_direto() else "—",
                       "_id": r["id"]})
    editado = st.data_editor(
        pd.DataFrame(linhas), hide_index=True, disabled=["Origem", "Nome", "Chamado"], key="cad_conc_editor",
        column_config={"_id": None, "Concluir": st.column_config.CheckboxColumn(width="small"),
                       "Senha provisória": st.column_config.TextColumn(
                           help="Use a mesma senha ao criar o login na SULTS. "
                                + ("Ela também é a senha do e-mail corporativo. " if com_email else "")
                                + "Na Planilha 2 vai ao diretor no chamado dele.")})
    escolhidos = editado[editado["Concluir"]]
    base_ocupados = ocupados_agora()
    problemas = []
    for _, e in escolhidos.iterrows():
        r = lote[lote["id"] == e["_id"]].iloc[0]
        login = str(e["Login"] or "").strip().lower()
        if not login:
            problemas.append(f"{e['Origem']}: login vazio")
        elif login_ja_criado(r) and login != login_ja_criado(r):
            problemas.append(f"{e['Origem']}: o e-mail deste pedido já foi criado como {login_ja_criado(r)}; "
                             "use esse login")
        elif login in base_ocupados and login != login_ja_criado(r):
            problemas.append(f"{e['Origem']}: login {login} já existe na SULTS ou no e-mail")
        if usa_senha(r) and len(str(e["Senha provisória"] or "").strip()) < 8:
            problemas.append(f"{e['Origem']}: senha provisória com menos de 8 caracteres")
    repetidos = escolhidos["Login"].str.strip().str.lower()
    if repetidos.duplicated().any():
        problemas.append("logins repetidos na tabela: " + ", ".join(sorted(set(repetidos[repetidos.duplicated()]))))
    for p in problemas:
        st.caption(f":red[{p}]")
    confirma = st.checkbox("Confirmo que conferi na SULTS: as pessoas e os logins acima existem" if not ch_teste
                           else "Entendi: no Teste nada é enviado e o status não muda", key="cad_conc_ok")
    rotulo = (f"Testar {len(escolhidos)} conclusão(ões)" if ch_teste
              else f"Concluir {len(escolhidos)} cadastro(s)" if cadastro_direto()
              else f"Concluir {len(escolhidos)} e encerrar chamados")
    if cadastro_direto() and not ch_teste:
        st.caption(":orange[:material/bolt: Cadastro direto: quem está *sem chamado (direto)* é cadastrado sem o "
                   "chamado do colaborador; quem tem chamado continua tendo o chamado concluído.]")
    if st.button(rotulo, type="primary", icon=":material/task_alt:",
                 disabled=escolhidos.empty or bool(problemas) or not confirma):
        itens = [{"r": lote[lote["id"] == e["_id"]].iloc[0], "login": str(e["Login"]).strip().lower(),
                  "senha": str(e["Senha provisória"] or "").strip()} for _, e in escolhidos.iterrows()]
        finalizar(itens, ch_teste)


@st.dialog("Cadastrar pessoas na SULTS", width="large")
def dialogo_api(lote: pd.DataFrame):
    ocupados = ocupados_agora()
    lista = []
    for _, r in lote.iterrows():
        login = login_sugerido(r, ocupados)
        ocupados.add(login)
        lista.append(dados_para_api(r, r["nome"], r["cpf_d"], r["telefone"], r["cnpj_d"], r["cargo"], login))
    st.write(f"{len(lista)} pronto(s) · **{sults.MODOS[modo_cad]}** · **{sults.MEIOS[sults.meio_atual()]}**"
             + (": nada é salvo; pela tela, o robô preenche até antes de salvar." if modo_cad == "teste" else
                ": o robô abre o Edge e cria pessoa, login, senha provisória e visão na SULTS." if pela_tela() else
                ": cadastra só a pessoa pela API. O login e a senha continuam sendo criados na tela da SULTS."))
    if pela_tela():
        st.caption(":material/desktop_windows: Uma janela do Edge vai abrir: não mexa nela até o fim. A SULTS envia "
                   "à pessoa, no e-mail corporativo, o login e a senha provisória. CPF que já existe na SULTS não é "
                   "alterado e volta como pendência.")
    origens = sorted({str(r.get("chamado_origem") or "") for _, r in lote.iterrows()} - {""})
    so_chamado = st.selectbox("Mostrar", ["Todos"] + [f"Chamado {c}" for c in origens], key="cad_api_filtro",
                              help="Filtra a tabela por planilha de diretor. Os pedidos do Forms aparecem em Todos.")
    tabela = pd.DataFrame([{"Cadastrar": modo_cad != "producao", "Origem": referencia(lote[lote["id"] == d["id_pedido"]].iloc[0]),
                            "Nome": d["nome"], "Login": d["login"], "Cargo": d["cargo"], "Unidade": d["unidade"]}
                           | ({"Senha provisória": d["senha"]} if pela_tela() else {}) | {"_id": d["id_pedido"]}
                           for d in lista])
    if so_chamado != "Todos":
        tabela = tabela[tabela["_id"].str.startswith(f"CH{so_chamado.split()[-1]}-")]
    editado = st.data_editor(tabela, hide_index=True, key=f"cad_api_sel_{so_chamado}",
                             disabled=[c for c in tabela.columns if c != "Cadastrar"],
                             column_config={"_id": None, "Cadastrar": st.column_config.CheckboxColumn(width="small")})
    marcados = set(editado.loc[editado["Cadastrar"], "_id"])
    lista = [d for d in lista if d["id_pedido"] in marcados]
    if modo_cad == "producao" and len(lista) > 1:
        st.caption(":material/tips_and_updates: Primeira vez em Produção? Marque **uma** pessoa, confira na SULTS "
                   "e depois rode as demais.")
    ok = st.checkbox(f"Conferi nomes, logins e unidades dos {len(lista)} marcado(s)")
    if st.button(("Testar cadastro" if modo_cad == "teste" else "Cadastrar na SULTS") + f" ({len(lista)})",
                 type="primary", disabled=not ok or not lista, icon=":material/group_add:"):
        barra, feitos = st.progress(0.0, text="Enviando ao robô…"), {"n": 0}

        def ao_res(_d, _r):
            feitos["n"] += 1
            barra.progress(min(feitos["n"] / len(lista), 1.0), text=f"{feitos['n']} de {len(lista)}")

        try:
            resultados = cli.criar_usuarios(lista, ao_res)
        except Exception as erro:  # noqa: BLE001  (falha do robô não derruba o painel)
            resultados = [sults.Resultado(False, f"Erro do robô: {erro}")] * len(lista)
        falhas = 0
        for d, res in zip(lista, resultados):
            falhas += 0 if res.ok else 1
            registrar_pessoa_api(lote[lote["id"] == d["id_pedido"]].iloc[0], d, res,
                                 f"Cadastrar pessoa ({meio_txt()}, lote)")
        texto = (f"Teste: {len(lista) - falhas} pronto(s) para cadastrar, {falhas} com pendência."
                 if modo_cad == "teste" else
                 f"{len(lista) - falhas} pessoa(s) criada(s) na SULTS {meio_txt()}, {falhas} com falha. "
                 + ("Use Concluir cadastros para criar os e-mails e registrar." if pela_tela() else
                    "Crie os logins na SULTS e use Concluir cadastros."))
        if falhas:
            texto += " Pendências: " + " | ".join([f"{d['id_pedido']}: {r.mensagem}"
                                                   for d, r in zip(lista, resultados) if not r.ok][:8])
        st.session_state.criacao_msg = ("ok" if not falhas else "erro", texto, "")
        st.session_state.criacao_ver += 1
        st.rerun()


# ------------------------------------------------------------------ abrir chamados (passo 1)
def secao_abrir_chamados(pedidos_prontos: pd.DataFrame):
    cfg = abertura.configuracao() if ok_robo else {}
    with st.container(border=True):
        st.markdown("#### :material/confirmation_number: 1 · Abrir os chamados dos colaboradores")
        st.caption("Um chamado **Solicitação de Criação de Usuário** por colaborador, antes do cadastro (título "
                   "*· Forms 38* ou *· Chamado 4567 L3*). Quem já tem chamado não ganha outro.")
        if not ok_ch:
            st.info(f"Indisponível: {info_robo if not ok_robo else cfg_api['motivo']}.", icon=":material/link_off:")
            return
        sem_chamado = pedidos_prontos[~pedidos_prontos["id"].isin(chamados_abertos)]
        resp_txt = f"usuário {cfg['responsavel']}" if cfg["responsavel"] else "Fila (sem responsável)"
        st.markdown(
            f":material/tune: Assunto **{cfg['assunto']}** · Departamento **{cfg['departamento']}** · "
            f"{abertura.DIRECOES.get(cfg['direcao'], cfg['direcao'])} · Vai para: **{resp_txt}**"
            + (f" · Prazo: **{cfg['prazo_horas']} h**" if cfg["prazo_horas"] else ""),
            help="Ajuste no .env do robô: CRIACAO_CATEGORIA_ID, CRIACAO_DEPARTAMENTO_ID, CRIACAO_DIRECAO, "
                 "CRIACAO_RESPONSAVEL_ID e CRIACAO_PRAZO_HORAS.")
        if sem_chamado.empty:
            st.success("Todos os colaboradores prontos já têm chamado na SULTS.", icon=":material/task_alt:")
        else:
            c1, c2 = st.columns([3, 2], gap="medium")
            with c1:
                todos_sel = st.toggle(f"Todos os {len(sem_chamado)} colaboradores prontos sem chamado", value=True,
                                      key="cri_ch_todos")
                tabela = pd.DataFrame({
                    "Origem": sem_chamado.apply(referencia, axis=1),
                    "Colaborador": sem_chamado["nome"].map(v.normalizar_nome),
                    "Unidade": sem_chamado["unidade"], "Cargo": sem_chamado["cargo"],
                    "CPF": sem_chamado["cpf_d"].map(v.mascarar_cpf),
                }).reset_index(drop=True)
                altura = min(38 + 35 * len(tabela), 260)
                if todos_sel:
                    escolhidos = sem_chamado
                    st.dataframe(tabela, hide_index=True, height=altura)
                else:
                    ev = st.dataframe(tabela, hide_index=True, on_select="rerun", selection_mode="multi-row",
                                      key=f"cri_ch_sel_{st.session_state.criacao_ver}", height=altura)
                    escolhidos = sem_chamado.reset_index(drop=True).iloc[ev.selection.rows]
                    st.caption(f"{len(escolhidos)} selecionado(s). Clique nas linhas para escolher.")
            with c2:
                if ch_teste:
                    st.badge("Teste: nada é criado", icon=":material/science:", color="blue")
                    confirma = True
                else:
                    st.badge("Cria chamados de verdade", icon=":material/warning:", color="red")
                    confirma = st.checkbox("Confirmo a abertura dos chamados na SULTS", key="cri_ch_conf")
                n = len(escolhidos)
                rotulo = ("Testar " if ch_teste else "Abrir ") + (f"{n} chamado(s)" if n else "chamados")
                tem_op = ui.tem_operador()
                if st.button(rotulo, type="primary", icon=":material/add_task:", width="stretch",
                             disabled=not (n and confirma and tem_op), key="cri_ch_abrir"):
                    executar_abertura(escolhidos, ch_teste)
                if not tem_op:
                    st.caption(":material/badge: Informe seu nome em **Operador** para liberar.")
        if cfg["direcao"] == "COMPANY_TO_ADMIN":
            if st.button("Atualizar códigos das lojas na SULTS", icon=":material/sync:", key="cri_ch_unid",
                         help="Lê chamados antigos das lojas e anota o código de cada unidade (só leitura)."):
                with st.spinner("Lendo chamados das lojas…"):
                    r = abertura.aprender_unidades()
                (st.success if r.get("ok") else st.error)(
                    f"{r.get('conhecidas', 0)} lojas conhecidas ({r.get('novas', 0)} novas)." if r.get("ok")
                    else f"Não foi possível: {r.get('motivo', '')}")
        mostrar_resultado_abertura()


def executar_abertura(escolhidos: pd.DataFrame, modo_teste: bool):
    linhas = abertura.linhas_para_robo(escolhidos, regras_cargo)
    andamento = st.status(f"{'Testando' if modo_teste else 'Abrindo'} {len(linhas)} chamado(s)…", expanded=True)
    por_id = {r["id"]: r for _, r in escolhidos.iterrows()}

    def ao_res(d):
        if d.get("id_pedido"):
            icone, titulo = abertura.SITUACOES.get(d["situacao"], ("•", d["situacao"]))
            andamento.markdown(f"{icone} **{referencia(por_id[d['id_pedido']])}** · {titulo}"
                               + (f" · chamado **#{d['chamado']}**" if d.get("chamado") else ""))

    _log, res, fim = abertura.abrir(linhas, modo_teste, ao_res)
    tratados = [r for r in res if r.get("id_pedido")]
    falha_geral = next((r for r in res if r.get("ok") is False and not r.get("fim")), None)
    andamento.update(label=falha_geral["motivo"] if falha_geral and not tratados
                     else f"Concluído: {len(tratados)} pedido(s)", state="error" if fim.get("codigo") else "complete",
                     expanded=False)
    for x in tratados:
        _, titulo = abertura.SITUACOES.get(x["situacao"], ("", x["situacao"]))
        r = por_id[x["id_pedido"]]
        arm.registrar(FLUXO, "Abrir chamado na SULTS" + (" (teste)" if modo_teste else ""),
                      "Sucesso" if x["situacao"] in ("aberto", "ja_aberto", "teste") else "Falha", ui.operador(),
                      referencia=referencia(r) + (f" · Chamado {x['chamado']}" if x.get("chamado") else ""),
                      cpf=v.mascarar_cpf(x.get("cpf", "")), nome=x.get("nome", ""), cnpj=r["cnpj_d"],
                      detalhe=f"{titulo} · {x.get('detalhe', '')}"[:300])
    st.session_state.cri_ch_resultado = {"teste": modo_teste, "resultados": tratados, "log": _log,
                                         "falha": (falha_geral or {}).get("motivo", "") if not tratados else ""}
    st.session_state.criacao_ver += 1
    st.rerun()


def mostrar_resultado_abertura():
    ultimo = st.session_state.get("cri_ch_resultado")
    if not ultimo:
        return
    st.markdown(f"**Resultado {'do teste' if ultimo['teste'] else 'da abertura'}**")
    if ultimo["falha"]:
        st.error(f"Não foi possível abrir os chamados: {ultimo['falha']}", icon=":material/error:")
    res = ultimo["resultados"]
    if res:
        st.dataframe(pd.DataFrame([{
            "": abertura.SITUACOES.get(x["situacao"], ("•", ""))[0], "Pedido": x["id_pedido"],
            "Colaborador": x.get("nome", ""), "Resultado": abertura.SITUACOES.get(x["situacao"], ("", x["situacao"]))[1],
            "Chamado": f"#{x['chamado']}" if x.get("chamado") else "", "Detalhe": x.get("detalhe", ""),
        } for x in res]), hide_index=True, column_config={"": st.column_config.TextColumn(width="small")})
        previa = next((x for x in res if x.get("corpo")), None)
        if previa:
            with st.expander(f"Prévia do chamado · {previa['corpo']['subject']}", icon=":material/visibility:"):
                c = previa["corpo"]
                st.caption(f"Direção {c['direction']} · solicitante {c['requesterUserId']} · assunto "
                           f"{c.get('categoryId', '—')} · departamento {c.get('inboundDepartmentId', '—')} · "
                           f"responsável {c.get('assigneeUserId', 'Fila')}"
                           + (f" · unidade {c['companyId']}" if c.get("companyId") else ""))
                st.html(c["messageHtml"])
    if ultimo.get("log"):
        with st.expander("Registro técnico", icon=":material/terminal:"):
            st.code("\n".join(ultimo["log"][-200:]), language=None)


# ------------------------------------------------------------------ planilhas dos diretores (Planilha 2)
def modelo_xlsx() -> bytes:
    exemplo = pd.DataFrame([["390.533.447-05", "Nome Exemplo Sobrenome", "(11) 98765-4321", "11.222.333/0001-81",
                             "Funcionário", "Vendedor(a) / Consultor(a) de Vendas", ""]],
                           columns=["CPF", "NOME COLABORADOR", "CELULAR", "CNPJ LOJA", "QUALIFICAÇÃO", "CARGO",
                                    "SULTS USUARIO"])
    return ui.para_excel({"Preenchimento": exemplo,
                          "Cargos": regras_cargo[["cargo"]].rename(columns={"cargo": "CARGO"})})


RE_LOGIN_EMAIL = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?")  # mesma regra do robô (cpanel_api)


def cpfs_ja_recebidos(chamado_atual: str = "") -> dict[str, str]:
    """CPF -> onde ele já está (outra planilha de diretor, Forms ou planilha de cadastros). Recusados não contam."""
    status = arm.ler_status().set_index("id")["status"].to_dict()
    vistos: dict[str, str] = {}
    for _, x in pd.concat([p2.pedidos(incluir_concluidos=True), resp], ignore_index=True).iterrows():
        if chamado_atual and str(x.get("chamado_origem") or "") == chamado_atual:
            continue
        situacao = status.get(x["id"], "Pendente")
        cpf = v.normalizar_cpf(x.get("cpf"))
        if cpf and not str(situacao).startswith("Recusado"):
            onde = (f"chamado {x['chamado_origem']} linha {x['linha']}" if str(x.get("chamado_origem") or "")
                    else f"Forms {x['id']}")
            vistos.setdefault(cpf, f"{onde} ({situacao})")
    try:
        cadastrados = pc.ler()
    except Exception:  # noqa: BLE001
        cadastrados = pd.DataFrame()
    for _, x in cadastrados.iterrows():
        pedido = str(x.get("Pedido") or "")
        cpf = v.normalizar_cpf(x.get("CPF"))
        if cpf and not (chamado_atual and pedido.startswith(f"CH{chamado_atual}-")):
            vistos.setdefault(cpf, f"planilha de cadastros, pedido {pedido}")
    return vistos


def conferir_planilha(df: pd.DataFrame, chamado_atual: str = "") -> pd.DataFrame:
    """Prévia da planilha antes de receber: uma linha por colaborador, com o que precisa ser corrigido."""
    cnpjs = set(unid["cnpj"])
    ja_recebidos = cpfs_ja_recebidos(chamado_atual)
    linhas = []
    for _, x in df.iterrows():
        cnpj_d = v.normalizar_cnpj(x["cnpj"])
        pend = []
        if len(v.normalizar_nome(x["nome"]).split()) < 2:
            pend.append("nome incompleto")
        if not v.cpf_valido(x["cpf"]):
            pend.append("CPF inválido")
        if not v.telefone_valido(x["celular"]):
            pend.append("celular incompleto")
        if cnpj_d not in cnpjs:
            pend.append("CNPJ fora de Unidades")
        if not str(x["cargo"]).strip():
            pend.append("sem cargo")
        if onde := ja_recebidos.get(v.normalizar_cpf(x["cpf"])):
            pend.append(f"CPF já recebido: {onde}")
        linhas.append({"OK": not pend, "Linha": int(x["linha"]), "Nome": v.normalizar_nome(x["nome"]),
                       "CPF": v.mascarar_cpf(v.normalizar_cpf(x["cpf"])), "Celular": v.formatar_telefone(x["celular"]),
                       "CNPJ da loja": v.formatar_cnpj(cnpj_d), "Cargo": x["cargo"], "Pendências": "; ".join(pend)})
    return pd.DataFrame(linhas, columns=["OK", "Linha", "Nome", "CPF", "Celular", "CNPJ da loja", "Cargo",
                                         "Pendências"])


def secao_receber_planilha():
    ver = st.session_state.setdefault("cad_p2_up", 0)
    cab, modelo = st.columns([3, 1], vertical_alignment="bottom")
    cab.markdown("#### :material/upload_file: Receber planilha do diretor")
    cab.caption("Planilha anexada pelo diretor no chamado *Solicitação de Criação de Acessos Via Planilha*. Cada "
                "linha vira um pedido na Fila de cadastro.")
    modelo.download_button("Baixar modelo", modelo_xlsx(), "Modelo_Acessos_SULTS.xlsx", icon=":material/download:",
                           width="stretch", help="Modelo em branco, sem a coluna de senha.")

    if ultima := st.session_state.get("cad_p2_ultima"):
        with st.container(border=True):
            a, b = st.columns([4, 1], vertical_alignment="center")
            a.success(f"**Planilha recebida.** Chamado **#{ultima['chamado']}** · {ultima['arquivo']} · "
                      f"**{ultima['linhas']} colaborador(es)** na fila · {ultima['hora']} por {ultima['operador']}",
                      icon=":material/task_alt:")
            if ultima.get("pendencias"):
                a.caption(f":orange[{ultima['pendencias']} linha(s) com pendência aparecem como **Corrigir dados**.]")
            if b.button("Receber outra", icon=":material/add:", key="cad_p2_outra", width="stretch"):
                st.session_state.pop("cad_p2_ultima", None)
                st.rerun()

    with st.container(border=True):
        st.markdown("**1 · Chamado e arquivo**")
        c1, c2 = st.columns([1, 3], gap="medium")
        chamado = c1.text_input("Nº do chamado do diretor", placeholder="ex.: 4567", key=f"cad_p2_ch_{ver}",
                                help="Número do chamado em que o diretor anexou a planilha.")
        arquivo = c2.file_uploader("Planilha (.xlsx)", type=["xlsx"], key=f"cad_p2_arq_{ver}",
                                   help="Arraste o arquivo para cá ou clique em Browse files.")
        chamado_d = re.sub(r"\D", "", chamado or "")
        if chamado.strip() and not chamado_d:
            c1.caption(":red[Use só números.]")
        if arquivo is None:
            st.caption(":material/info: Ao escolher o arquivo, o painel mostra a prévia das linhas para você conferir "
                       "antes de receber. Nada é gravado até você confirmar.")
            return
        try:
            df, tem_senha = p2.ler_planilha(io.BytesIO(arquivo.getvalue()))
        except Exception as erro:  # noqa: BLE001
            st.error(f"Não consegui ler **{arquivo.name}**: {erro} Confira se é a planilha modelo, com a coluna CPF.",
                     icon=":material/error:")
            return
        conf = conferir_planilha(df, chamado_d)
        if conf.empty:
            st.warning(f"**{arquivo.name}** não tem nenhuma linha preenchida.", icon=":material/warning:")
            return

        st.markdown("**2 · Confira a prévia**")
        prontas = int(conf["OK"].sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Colaboradores", len(conf), border=True)
        m2.metric("Dados completos", prontas, border=True)
        m3.metric("Com pendência", len(conf) - prontas, border=True)
        st.caption(f":material/description: **{arquivo.name}** · {arquivo.size / 1024:.0f} KB · "
                   f"{len(conf)} linha(s) lidas")
        st.dataframe(conf, hide_index=True, height=min(38 + 35 * len(conf), 320),
                     column_config={"OK": st.column_config.CheckboxColumn(" ", width="small"),
                                    "Linha": st.column_config.NumberColumn(width="small")})
        if tem_senha:
            st.caption(":material/key_off: A planilha tem senhas preenchidas: elas são ignoradas. O painel usa o "
                       "padrão DF@ano# + 5 primeiras letras do primeiro nome.")
        if prontas < len(conf):
            st.caption(":orange[As linhas com pendência também entram na fila, como **Corrigir dados**: corrija na "
                       "conferência do pedido ou recuse.]")
        reg = p2.registro()
        anterior = reg[reg["chamado"] == chamado_d] if chamado_d else reg.iloc[0:0]
        bloqueado = not anterior.empty and (anterior["situacao"] == "Concluído").any()
        if bloqueado:
            st.error(f"O chamado #{chamado_d} já foi concluído. Para novas linhas, o diretor precisa abrir outro "
                     "chamado.", icon=":material/block:")
        elif not anterior.empty:
            st.warning(f"O chamado #{chamado_d} já tem uma planilha na fila "
                       f"({anterior.iloc[0]['linhas']} linha(s), recebida em {anterior.iloc[0]['recebido_em']}). "
                       "Ao confirmar, ela é substituída por esta.", icon=":material/swap_horiz:")

        repetidos = conf[conf["Pendências"].str.contains("CPF já recebido", regex=False)]
        if not repetidos.empty:
            st.error(f"**{len(repetidos)} CPF(s) já recebido(s) em outro pedido.** Receber de novo criaria um segundo "
                     "login e uma segunda caixa de e-mail para a mesma pessoa. Tire essas linhas da planilha (ou "
                     "remova o pedido anterior em Planilhas em atendimento) e envie de novo:\n\n"
                     + "\n".join(f"- Linha {r['Linha']} · {r['Nome']}: "
                                 + next(p for p in r["Pendências"].split("; ") if p.startswith("CPF já recebido"))
                                 for _, r in repetidos.iterrows()),
                     icon=":material/content_copy:")
            bloqueado = True

        st.markdown("**3 · Confirme**")
        falta = ([] if chamado_d else ["o nº do chamado"]) + ([] if ui.tem_operador() else ["seu nome em Operador"])
        a, b = st.columns([3, 1], vertical_alignment="center")
        a.caption(f":material/badge: Falta informar {' e '.join(falta)}." if falta else
                  f"Pronto para colocar {len(conf)} colaborador(es) do chamado #{chamado_d} na fila.")
        if b.button(f"Receber {len(conf)} linha(s)", type="primary", icon=":material/upload:", width="stretch",
                    disabled=bool(falta) or bloqueado, key="cad_p2_receber"):
            try:
                n, _ = p2.salvar(chamado_d, arquivo.getvalue(), ui.operador())
            except Exception as erro:  # noqa: BLE001
                st.error(f"Não consegui receber a planilha: {erro}", icon=":material/error:")
                return
            arm.registrar(FLUXO, "Receber planilha do diretor", "Sucesso", ui.operador(),
                          referencia=f"Chamado {chamado_d}", detalhe=f"{n} linha(s) · {arquivo.name}")
            st.session_state.cad_p2_ultima = {"chamado": chamado_d, "arquivo": arquivo.name, "linhas": n,
                                              "pendencias": len(conf) - prontas, "operador": ui.operador(),
                                              "hora": datetime.now().strftime("%d/%m/%Y %H:%M")}
            st.session_state.cad_p2_up += 1
            st.session_state.criacao_ver += 1
            st.toast(f"Planilha do chamado #{chamado_d} recebida: {n} linha(s) na fila.", icon=":material/task_alt:")
            st.rerun()


def secao_planilhas_em_atendimento():
    reg = p2.registro()
    abertas = reg[reg["situacao"] != "Concluído"]
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    a.markdown(f"#### :material/folder_open: Planilhas em atendimento · {len(abertas)}")
    ver_todas = b.toggle("Mostrar concluídas", key="cad_p2_todas")
    lista = reg if ver_todas else abertas
    if lista.empty:
        st.caption("Nenhuma planilha em atendimento.")
        return
    status = arm.ler_status().set_index("id")["status"].to_dict()
    informados = abertura.diretores_informados()
    linhas = []
    for _, item in lista.iterrows():
        ids = todos.loc[todos["chamado_origem"] == item["chamado"], "id"]
        total = int(item["linhas"] or 0)
        resolvidas = sum(status.get(i) in config.STATUS_FINAIS for i in ids)
        linhas.append({"Chamado": f"#{item['chamado']}", "Recebida em": item["recebido_em"], "Linhas": total,
                       "Progresso": resolvidas / total if total else 0.0, "Resolvidas": resolvidas,
                       "Diretor informado": sum(i in informados for i in ids), "Situação": item["situacao"],
                       "_ch": item["chamado"]})
    tabela = pd.DataFrame(linhas)
    st.dataframe(tabela.drop(columns="_ch"), hide_index=True,
                 column_config={"Progresso": st.column_config.ProgressColumn(format="percent", min_value=0,
                                                                             max_value=1)})
    pendentes = tabela[tabela["Situação"] != "Concluído"]
    if pendentes.empty:
        return
    c1, c2, c3 = st.columns([2, 2, 1], vertical_alignment="bottom")
    escolha = c1.selectbox("Planilha", pendentes["_ch"], format_func=lambda c: f"Chamado #{c}", key="cad_p2_sel")
    pronta = resumo_da_planilha(escolha) is not None
    if c2.button("Testar conclusão do chamado" if ch_teste else "Concluir chamado do diretor",
                 icon=":material/task_alt:", disabled=not (pronta and ok_ch and ui.tem_operador()), width="stretch",
                 help="Publica o resumo (sem senhas) e conclui o chamado do diretor. Liberado quando todas as "
                      "linhas têm desfecho: cadastrado, já possuía usuário ou recusado."):
        r = concluir_chamado_diretor(escolha, ch_teste)
        st.session_state.cad_p2_res = {"chamado": escolha, **r}
        st.rerun()
    with c3.popover("Remover", icon=":material/delete:", width="stretch"):
        st.caption("Use só se a planilha foi enviada por engano. O chamado do diretor não é alterado.")
        if st.button(f"Remover a planilha do chamado #{escolha}", key="cad_p2_rem", disabled=not ui.tem_operador()):
            p2.remover(escolha)
            arm.registrar(FLUXO, "Remover planilha do diretor", "Sucesso", ui.operador(),
                          referencia=f"Chamado {escolha}")
            st.rerun()
    if not pronta:
        st.caption(":material/hourglass_top: O chamado do diretor só pode ser concluído quando todas as linhas "
                   "tiverem desfecho.")
    if res := st.session_state.pop("cad_p2_res", None):
        (st.success if res.get("situacao") in ("concluido", "ja_concluido", "teste") else st.error)(
            f"Chamado #{res['chamado']}: {res.get('detalhe', res.get('situacao'))}")
        if res.get("previa"):
            st.html(res["previa"])


# ------------------------------------------------------------------ gerar e-mails avulsos (cPanel)
def previa_emails(linhas: list[dict]) -> pd.DataFrame:
    """Login (digitado ou sugerido), senha (digitada ou no padrão) e o que impede a criação, linha a linha."""
    ocupados, usados, saida = ocupados_agora(), set(), []
    for x in linhas:
        nome = v.normalizar_nome(x.get("Nome completo") or "")
        login = str(x.get("Login") or "").strip().lower() or v.sugerir_login(nome, ocupados | usados)[0]
        senha = str(x.get("Senha") or "").strip() or p2.gerar_senha(nome)
        problema = ("informe nome e sobrenome" if len(nome.split()) < 2
                    else "login inválido (use letras minúsculas, números, ponto ou hífen)"
                    if not (RE_LOGIN_EMAIL.fullmatch(login) and ".." not in login)
                    else "já existe no cPanel ou na SULTS" if login in ocupados
                    else "login repetido nesta lista" if login in usados
                    else "senha com menos de 8 caracteres" if len(senha) < 8 else "")
        usados.add(login)
        saida.append({"Nome": nome, "Login": login, "E-mail": f"{login}@{config.DOMINIO_EMAIL}",
                      "Senha provisória": senha, "Situação": f"⛔ {problema}" if problema else "✅ Livre"})
    return pd.DataFrame(saida, columns=["Nome", "Login", "E-mail", "Senha provisória", "Situação"])


def executar_emails(previa: pd.DataFrame, modo_teste: bool):
    linhas = [{"id_pedido": f"EM-{x['Login']}", "nome": x["Nome"], "login": x["Login"],
               "senha": x["Senha provisória"]} for _, x in previa.iterrows()]
    senha_de = {l["id_pedido"]: l["senha"] for l in linhas}
    andamento = st.status(f"{'Testando' if modo_teste else 'Criando'} {len(linhas)} e-mail(s)…", expanded=True)

    def ao_res(d):
        if d.get("id_pedido"):
            icone, titulo = abertura.SITUACOES.get(d["situacao"], ("•", d["situacao"]))
            andamento.markdown(f"{icone} **{d.get('email', '')}** · {titulo}")

    _log, res, fim = abertura.criar_emails(linhas, modo_teste, ao_res)
    tratados = [x for x in res if x.get("id_pedido")]
    falha = next((x for x in res if x.get("ok") is False and not x.get("fim")), None)
    andamento.update(label=falha["motivo"] if falha and not tratados else f"Concluído: {len(tratados)} e-mail(s)",
                     state="error" if fim.get("codigo") else "complete", expanded=False)
    for x in tratados:
        arm.registrar(FLUXO, "Gerar e-mail avulso" + (" (teste)" if modo_teste else ""),
                      "Sucesso" if x["situacao"] in ("criada", "teste") else "Falha", ui.operador(),
                      referencia=x["id_pedido"], nome=x.get("nome", ""), login=x.get("login", ""),
                      detalhe=str(x.get("detalhe", ""))[:300])
    criadas = [x for x in tratados if x["situacao"] == "criada"]
    planilha = pc.registrar([{
        "Pedido": x["id_pedido"], "Origem": "E-mail avulso", "Referência": "Gerado no painel",
        "Nome": x.get("nome", ""), "E-mail corporativo": x.get("email", ""), "Senha provisória": senha_de[x["id_pedido"]],
        "E-mail no cPanel": "Criado pelo sistema", "Operador": ui.operador()} for x in criadas]) \
        if criadas else (True, "")
    st.session_state.cad_em_res = {
        "teste": modo_teste, "log": _log, "planilha": planilha,
        "falha": (falha or {}).get("motivo", "") if not tratados else "",
        "resultados": [{"": abertura.SITUACOES.get(x["situacao"], ("•", ""))[0], "Nome": x.get("nome", ""),
                        "E-mail": x.get("email", ""),
                        "Senha provisória": senha_de.get(x["id_pedido"], "") if x["situacao"] == "criada" else "",
                        "Resultado": abertura.SITUACOES.get(x["situacao"], ("", x["situacao"]))[1],
                        "Detalhe": x.get("detalhe", "")} for x in tratados]}
    if criadas:
        st.session_state.cad_em_ver = st.session_state.get("cad_em_ver", 0) + 1  # limpa a lista digitada
    st.rerun()


def mostrar_resultado_emails():
    ultimo = st.session_state.get("cad_em_res")
    if not ultimo:
        return
    with st.container(border=True):
        st.markdown(f"**Resultado {'do teste' if ultimo['teste'] else 'da criação dos e-mails'}**")
        if ultimo["falha"]:
            st.error(f"Não foi possível: {ultimo['falha']}", icon=":material/error:")
        gravou, texto = ultimo.get("planilha") or (True, "")
        if texto:
            (st.success if gravou else st.warning)(texto, icon=":material/table_view:")
        if ultimo["resultados"]:
            res = pd.DataFrame(ultimo["resultados"])
            if (res["Senha provisória"] != "").any():
                st.warning("Envie a cada pessoa o e-mail e a senha provisória (troca obrigatória no primeiro acesso). "
                           "Os dados também ficam na planilha de cadastros.", icon=":material/key:")
            else:
                res = res.drop(columns="Senha provisória")
            st.dataframe(res, hide_index=True, column_config={"": st.column_config.TextColumn(width="small")})
        if ultimo.get("log"):
            with st.expander("Registro técnico", icon=":material/terminal:"):
                st.code("\n".join(ultimo["log"][-200:]), language=None)
        if st.button("Fechar resultado", key="cad_em_fechar", icon=":material/close:",
                     help="Fecha o quadro e tira as senhas da tela."):
            st.session_state.pop("cad_em_res", None)
            st.rerun()


def secao_gerar_emails():
    st.markdown("#### :material/alternate_email: Gerar e-mails corporativos")
    st.caption(f"Cria caixas `login@{config.DOMINIO_EMAIL}` no cPanel para pessoas que não estão nas planilhas. "
               "Não cria usuário na SULTS nem abre chamado. Login e senha em branco seguem o padrão do cadastro.")
    if not com_email:
        st.info("O cPanel não está configurado: preencha CPANEL_FRANQUIAS_URL, _USUARIO e _TOKEN no .env do robô.",
                icon=":material/link_off:")
        return
    mostrar_resultado_emails()
    with st.container(border=True):
        c_modo, c_info, c_sync = st.columns([1, 2, 1], vertical_alignment="bottom")
        modo = c_modo.segmented_control("Modo", ["teste", "real"], default="teste", key="cad_em_modo",
                                        format_func={"teste": "Teste", "real": "Produção"}.get) or "teste"
        em_teste = modo == "teste"
        c_info.caption(":blue[:material/science: **Teste:** confere os logins; nada é criado.]" if em_teste else
                       ":red[:material/warning: **Produção:** cria as caixas de verdade no cPanel.]")
        if c_sync.button("Atualizar lista do cPanel", icon=":material/sync:", key="cad_em_sync", width="stretch",
                         help="Lê no cPanel as caixas existentes (só leitura), para conferir logins livres."):
            with st.spinner("Lendo as caixas do cPanel…"):
                r = abertura.atualizar_caixas()
            st.session_state.criacao_msg = (("ok", f"{r.get('caixas', 0)} caixas de e-mail lidas do cPanel.", "")
                                            if r.get("ok") else
                                            ("erro", f"Não foi possível ler o cPanel: {r.get('motivo', '')}", ""))
            st.rerun()

        st.markdown("**1 · Quem vai receber e-mail**")
        vazio = pd.DataFrame({"Nome completo": pd.Series(dtype="str"), "Login": pd.Series(dtype="str"),
                              "Senha": pd.Series(dtype="str")})
        editado = st.data_editor(
            vazio, num_rows="dynamic", hide_index=True, key=f"cad_em_ed_{st.session_state.get('cad_em_ver', 0)}",
            column_config={
                "Nome completo": st.column_config.TextColumn(width="large", required=True,
                                                             help="Nome e sobrenome da pessoa."),
                "Login": st.column_config.TextColumn(default="", help="Opcional. Em branco: sugerido a partir do nome."),
                "Senha": st.column_config.TextColumn(default="", help="Opcional. Em branco: DF@ano# + 5 letras do primeiro nome."),
            })
        linhas = [x for x in editado.to_dict("records") if str(x.get("Nome completo") or "").strip()]
        if not linhas:
            st.caption(":material/info: Clique na tabela e digite um nome por linha. Use **+** para adicionar mais.")
            return

        st.markdown("**2 · Confira**")
        previa = previa_emails(linhas)
        livres = previa[previa["Situação"].str.startswith("✅")]
        st.dataframe(previa, hide_index=True)
        if len(livres) < len(previa):
            st.caption(":red[Corrija as linhas marcadas com ⛔ (mude o login na tabela acima) para liberar.]")

        st.markdown("**3 · Confirme**")
        a, b = st.columns([3, 1], vertical_alignment="center")
        confirma = True if em_teste else a.checkbox(
            f"Confirmo a criação de {len(previa)} caixa(s) no cPanel", key="cad_em_ok")
        if em_teste:
            a.caption("No Teste o robô confere cada login no cPanel e nada é criado.")
        if not ui.tem_operador():
            a.caption(":material/badge: Informe seu nome em **Operador** para liberar.")
        if b.button(("Testar " if em_teste else "Criar ") + f"{len(previa)} e-mail(s)", type="primary",
                    icon=":material/forward_to_inbox:", width="stretch", key="cad_em_criar",
                    disabled=len(livres) < len(previa) or not confirma or not ui.tem_operador()):
            executar_emails(previa, em_teste)


# ------------------------------------------------------------------ página
def secao_fila():
    if not fontes_sel:
        st.info("Escolha ao menos uma origem em **Pedidos a atender**: Forms, Diretores ou as duas.",
                icon=":material/touch_app:")
        return
    mostrar_resultado_conclusao()
    pedidos = todos[todos["origem"].isin([ORIGEM_DA_FONTE[f] for f in fontes_sel])]
    abertos = pedidos[~pedidos["situacao"].isin(["Concluído", "Recusado"])]
    contagem = abertos.groupby("grupo").size()
    grupo = st.segmented_control(
        "Fila por motivo do contato", list(config.MOTIVOS),
        format_func=lambda k: f"{config.MOTIVOS[k]} · {contagem.get(k, 0)}", default="primeiro", key="criacao_grupo",
        help="A Planilha 2 entra sempre em Primeiro acesso.") or "primeiro"

    col_f1, col_f2 = st.columns([4, 1], vertical_alignment="bottom")
    ver_concluidos = col_f2.toggle("Mostrar concluídos", key="criacao_concluidos")
    fila = pedidos[pedidos["grupo"] == grupo]
    if not ver_concluidos:
        fila = fila[~fila["situacao"].isin(["Concluído", "Recusado"])]
    filtro = col_f1.pills("Situação", sorted(fila["situacao"].unique()), selection_mode="multi", key=f"criacao_sit_{grupo}")
    if filtro:
        fila = fila[fila["situacao"].isin(filtro)]

    prontos = fila[fila["situacao"] == "Pronto para criar"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Na fila", len(fila), border=True)
    m2.metric("Prontos", int(fila["situacao"].isin(["Pronto para criar", "Pronto para atender"]).sum()), border=True)
    m3.metric("Já têm usuário" if grupo == "primeiro" else "Não encontrados",
              int((fila["situacao"] == ("Já tem usuário" if grupo == "primeiro" else "Usuário não encontrado")).sum()),
              border=True)
    m4.metric("Corrigir dados", int((fila["situacao"] == "Corrigir dados").sum()), border=True)

    if grupo == "primeiro":
        todos_prontos = pedidos[(pedidos["grupo"] == "primeiro") & (pedidos["situacao"] == "Pronto para criar")]
        secao_abrir_chamados(todos_prontos)
        with st.container(border=True):
            st.markdown("#### :material/how_to_reg: 2 e 3 · Cadastrar e concluir")
            st.caption("Crie a pessoa e o login na SULTS (à mão ou pelo robô, pela tela ou pela API) e conclua: "
                       + ("o robô cria o e-mail corporativo no cPanel com a mesma senha, " if com_email else "o robô ")
                       + "encerra o chamado do colaborador.")
            c_regra, c_regra_info = st.columns([1.9, 2], vertical_alignment="bottom")
            c_regra.segmented_control(
                "Chamado do colaborador", ["exigir", "direto"], default="exigir", key="cad_chamado_regra",
                format_func={"exigir": "Exigir chamado aberto", "direto": "Cadastrar sem chamado"}.get,
                help="Exigir: só conclui quem já tem o chamado do colaborador aberto (passo 1). Cadastrar sem "
                     "chamado: conclui também quem não tem chamado; o e-mail é criado, o diretor é informado "
                     "(Planilha 2) e o cadastro entra na planilha de cadastros, mas não há chamado do colaborador.")
            c_regra_info.segmented_control(
                "Chamado do diretor (Planilha 2)", ["nao", "publicar"], default="nao", key="cad_diretor_aviso",
                format_func={"nao": "Não publicar acesso", "publicar": "Publicar acesso"}.get,
                help="Não publicar (padrão): o diretor não recebe login e senha no chamado dele; a equipe entrega a "
                     "senha ao colaborador. Publicar: nome, login e senha provisória vão numa interação pública no "
                     "chamado do diretor. Nos dois casos, o resumo final (sem senhas) conclui o chamado do diretor.")
            if cadastro_direto():
                st.caption(":orange[:material/bolt: **Cadastro direto:** quem não tem chamado é cadastrado sem ele. "
                           "Quem já tem chamado continua tendo o chamado concluído.]")
            else:
                st.caption(":material/confirmation_number: Só conclui quem já tem o chamado aberto no passo 1.")
            if not publicar_ao_diretor():
                st.caption(":material/visibility_off: Login e senha **não** são publicados no chamado do diretor: "
                           "aparecem na tela ao concluir e ficam na planilha de cadastros.")
            if com_email:
                c_mail, c_mail_btn = st.columns([4, 1], vertical_alignment="center")
                n_caixas = len(abertura.logins_email())
                c_mail.caption(f":material/mail: E-mail no cPanel ligado ({config.DOMINIO_EMAIL}) · "
                               f"{n_caixas} caixas conhecidas para conferir logins livres.")
                if c_mail_btn.button("Atualizar e-mails", icon=":material/sync:", key="cad_mail_sync",
                                     help="Lê no cPanel as caixas existentes (só leitura)."):
                    with st.spinner("Lendo as caixas do cPanel…"):
                        res_mail = abertura.atualizar_caixas()
                    st.session_state.criacao_msg = (
                        ("ok", f"{res_mail.get('caixas', 0)} caixas de e-mail lidas do cPanel.", "") if res_mail.get("ok")
                        else ("erro", f"Não foi possível ler o cPanel: {res_mail.get('motivo', '')}", ""))
                    st.session_state.criacao_ver += 1
                    st.rerun()
            else:
                st.caption(":material/mail: E-mail no cPanel desligado: configure CPANEL_FRANQUIAS_* no .env do robô.")
            com_chamado = todos_prontos[todos_prontos["id"].isin(chamados_abertos)
                                        & ~todos_prontos["id"].isin(concluidos)]
            para_concluir = (todos_prontos[~todos_prontos["id"].isin(concluidos)]
                             if ch_teste or cadastro_direto() else com_chamado)
            aguardando = para_concluir[para_concluir.apply(falta_criar_na_sults, axis=1)] \
                if not para_concluir.empty else para_concluir
            para_concluir = para_concluir[~para_concluir["id"].isin(aguardando["id"])]
            if modo_cad != "simulacao":
                st.caption(":material/format_list_numbered: **Ordem:** 1) **Cadastrar na SULTS** pelo robô (cria pessoa "
                           "e login) · 2) **Concluir** (e-mail, chamado e status Cadastrado). O Concluir só aceita "
                           "quem o robô já criou na SULTS.")
                if not aguardando.empty:
                    st.caption(f":orange[:material/hourglass_top: {len(aguardando)} colaborador(es) ainda não criado(s) "
                               "na SULTS: use primeiro o botão Cadastrar.]")
            acoes_lote = st.container(horizontal=True)
            if modo_cad != "simulacao":
                para_api = (todos_prontos if modo_cad == "teste" or cadastro_direto() else com_chamado)
                para_api = para_api[para_api["colaborador_id"] == ""]
                if acoes_lote.button(f"{'Testar' if modo_cad == 'teste' else 'Cadastrar'} {len(para_api)} "
                                     f"{meio_txt()}", type="primary",
                                     icon=":material/cloud_upload:", disabled=para_api.empty or not ui.tem_operador(),
                                     help="Cadastra na SULTS pelo robô, pela tela ou pela API conforme o topo "
                                          "(em Produção, exige o chamado aberto, a menos que a opção Cadastrar sem "
                                          "chamado esteja ligada)."):
                    dialogo_api(para_api)
            if acoes_lote.button(f"Concluir {len(para_concluir)} cadastro(s)",
                                 type="secondary" if modo_cad != "simulacao" else "primary", icon=":material/task_alt:",
                                 disabled=para_concluir.empty or not ok_ch or not ui.tem_operador()):
                dialogo_concluir(para_concluir)
            sem = len(todos_prontos) - len(com_chamado)
            if not ch_teste and sem and not cadastro_direto():
                st.caption(f":material/info: {sem} colaborador(es) pronto(s) ainda sem chamado aberto: abra os chamados "
                           "no passo 1 ou escolha **Cadastrar sem chamado**.")

    vista = pd.DataFrame({
        "Origem": fila.apply(referencia, axis=1) if not fila.empty else pd.Series(dtype=str),
        "Recebido": fila["concluido_em"],
        "Nome": fila["nome"].map(v.normalizar_nome),
        "Unidade": fila["unidade"].where(fila["unidade"] != "", fila["loja_informada"] + " (informada)"),
        "Cargo": fila["cargo"],
        "CPF": fila["cpf_d"].map(v.mascarar_cpf),
        "Situação": fila["situacao"],
        "Pendências": fila["pendencias"],
        "Login no SULTS": fila["login_atual"].where(fila["login_atual"] != "", fila["login_criado"]),
        "Chamado SULTS": fila["id"].map(lambda i: (f"#{chamados_abertos[i]}" + (" ✓" if i in concluidos else ""))
                                        if i in chamados_abertos else ""),
    }).reset_index(drop=True)

    if vista.empty:
        st.caption("Nenhum pedido nesta fila.")
        return

    st.caption("Selecione uma linha para conferir e atender o pedido. ✓ = chamado do colaborador já concluído.")
    evento = st.dataframe(
        vista, hide_index=True, on_select="rerun", selection_mode="single-row",
        key=f"criacao_tab_{grupo}_{st.session_state.criacao_ver}",
        column_config={"Recebido": st.column_config.DatetimeColumn(format="DD/MM/YY HH:mm")},
    )
    selecao = evento.selection.rows
    if not selecao:
        return

    r = fila.reset_index(drop=True).iloc[selecao[0]]
    rid = r["id"]
    da_planilha = r["origem"] == "Planilha 2"

    # ------------------------------------------------------------------ conferência do pedido
    with st.container(border=True):
        st.subheader(f"{v.normalizar_nome(r['nome'])} · {referencia(r)}")
        selos = [ui.badge(r["situacao"], regras.SITUACAO_COR),
                 ":green-badge[CPF válido]" if r["cpf_ok"] else ":red-badge[CPF inválido]",
                 ":green-badge[CNPJ em Unidades]" if r["unidade_ok"] else ":red-badge[CNPJ não encontrado]",
                 f":orange-badge[Já existe no SULTS: {r['login_atual']}]" if r["existe_sults"]
                 else ":blue-badge[Sem usuário no SULTS]"]
        if da_planilha:
            selos.append(f":violet-badge[Planilha do chamado #{r['chamado_origem']} · linha {r['linha']}]")
        else:
            selos.append(":gray-badge[LGPD não gravada pelo fluxo]" if not r["lgpd"] else ":green-badge[LGPD autorizada]")
        if r["repetido"]:
            selos.append(":orange-badge[CPF repetido]")
        if r["colaborador_id"]:
            selos.append(":green-badge[Pessoa e login criados pela tela]" if r["colaborador_id"] == "tela"
                         else f":green-badge[Pessoa criada na SULTS · id {r['colaborador_id']}]")
        if rid in chamados_abertos:
            selos.append(f":blue-badge[Chamado #{chamados_abertos[rid]}{' concluído' if rid in concluidos else ''}]")
        st.markdown(" ".join(selos))
        st.caption(f"Motivo: {r['motivo']} · Recebido em {r['concluido_em']:%d/%m/%Y %H:%M}" if pd.notna(r["concluido_em"])
                   else f"Motivo: {r['motivo']}")

        dados_col, conf_col = st.columns([3, 2], gap="large")
        with dados_col:
            st.markdown("**Dados para o SULTS**")
            a, b = st.columns(2)
            nome = a.text_input("Nome completo", v.normalizar_nome(r["nome"]), key=f"c_nome_{rid}")
            cpf = b.text_input("CPF", v.formatar_cpf(r["cpf_d"]), key=f"c_cpf_{rid}")
            tel = a.text_input("Celular", v.formatar_telefone(r["telefone"]), key=f"c_tel_{rid}")
            cnpj = b.text_input("CNPJ da loja", v.formatar_cnpj(r["cnpj_d"]), key=f"c_cnpj_{rid}")
            cargos = list(dict.fromkeys([r["cargo"], *regras_cargo["cargo"].tolist()]))
            cargo = a.selectbox("Cargo", cargos, key=f"c_cargo_{rid}")
            visao, qualif = regras.visao_do_cargo(cargo, regras_cargo)
            b.text_input("Visão (perfil)", visao, disabled=True, key=f"c_visao_{rid}_{cargo}",
                         help="Definida pela regra cargo → visão em Fontes e regras.")
            senha = ""
            if r["existe_sults"]:
                login = r["login_atual"]
                a.text_input("Login SULTS (atual)", login, disabled=True, key=f"c_login_atual_{rid}")
                b.text_input("E-mail corporativo", f"{login}@{config.DOMINIO_EMAIL}", disabled=True,
                             key=f"c_email_atual_{rid}")
            else:
                ocupados = ocupados_agora()
                sugestao, tentados = v.sugerir_login(nome, ocupados)
                login = a.text_input("Login SULTS", login_sugerido(r, ocupados), key=f"c_login_{rid}").strip().lower()
                b.text_input("E-mail corporativo", f"{login}@{config.DOMINIO_EMAIL}" if login else "", disabled=True,
                             key=f"c_email_{rid}_{login}")
                if usa_senha(r) and grupo == "primeiro":
                    padrao = senha_sugerida(nome)
                    senha = a.text_input("Senha provisória" + (" (SULTS e e-mail)" if com_email else " (vai ao diretor)"),
                                         padrao, key=f"c_senha_{rid}_{padrao}",
                                         help="Padrão DF@ano# + 5 primeiras letras do primeiro nome. Use esta senha ao criar "
                                              "o login na SULTS. "
                                              + ("O robô cria o e-mail corporativo com a mesma senha. " if com_email else "")
                                              + ("Ela é publicada no chamado do diretor. " if da_planilha
                                             and publicar_ao_diretor() else "")
                                              + "Fica registrada na planilha de cadastros.").strip()
                if tentados:
                    st.caption(f"Já ocupados no SULTS: {', '.join(tentados)}. Sugestão para o nome atual: **{sugestao}**")
                elif login != sugestao:
                    st.caption(f"Sugestão para o nome atual: **{sugestao}**")

        with conf_col:
            st.markdown("**Conferência**")
            cnpj_d = v.normalizar_cnpj(cnpj)
            u = unid[unid["cnpj"] == cnpj_d]
            unidade_encontrada = not u.empty
            if not unidade_encontrada:
                st.markdown(f":red[CNPJ {v.formatar_cnpj(cnpj_d)} não está na aba Unidades.]"
                            + (f"  \nLoja informada: {r['loja_informada']}" if r["loja_informada"] else ""))
            else:
                u = u.iloc[0]
                st.markdown(f"**{u['unidade']}**  \n{u['razao_social']}  \n{u['municipio']}/{u['uf']} · "
                            f"Diretor: {u['diretor'] or '—'}")
            if r["existe_sults"]:
                st.markdown(f"Usuário atual no SULTS: `{r['login_atual']}`  \nUnidade no SULTS: {r['unidade_sults'] or '—'}")
            if da_planilha:
                st.markdown(f"Qualificação na planilha: {r['qualificacao'] or '—'}")
            else:
                st.markdown(f"E-mail pessoal informado: {r['email'] or '—'}")
            if r["observacoes"]:
                st.caption(f"Observações: {r['observacoes']}")

        problemas = []
        if not v.cpf_valido(cpf):
            problemas.append("CPF inválido")
        if not unidade_encontrada:
            problemas.append("CNPJ não encontrado em Unidades")
        if not v.telefone_valido(tel):
            problemas.append("celular incompleto")
        if grupo == "primeiro" and login_ja_criado(r) and login != login_ja_criado(r):
            problemas.append(f"o e-mail deste pedido já foi criado como {login_ja_criado(r)}: use esse login")
        elif grupo == "primeiro" and login in ocupados_agora() and login != login_ja_criado(r):
            problemas.append(f"login {login} já existe na SULTS ou no e-mail")
        if usa_senha(r) and grupo == "primeiro" and not r["existe_sults"] and len(senha) < 8:
            problemas.append("senha provisória com menos de 8 caracteres")
        cpf_d = v.normalizar_cpf(cpf)
        ja_existe = cpf_d in set(base["cpf"])

        st.markdown("**Ação**")
        acoes = st.container(horizontal=True)

        if r["situacao"] in ("Concluído", "Recusado"):
            st.caption(f"Pedido já finalizado como **{r['status']}** por {r['responsavel'] or '—'}.")
            if acoes.button("Reabrir pedido", icon=":material/undo:"):
                arm.gravar_status(rid, status="Em análise", responsavel=ui.operador(), observacoes="Reaberto")
                st.session_state.criacao_ver += 1
                st.rerun()
            return

        pode = ui.exigir_operador()

        if grupo == "primeiro" and not ja_existe:
            tem_chamado = rid in chamados_abertos
            libera_sem_chamado = tem_chamado or cadastro_direto()
            if problemas:
                st.caption(":red[Corrija antes de cadastrar: " + "; ".join(problemas) + "]")
            if not tem_chamado and cadastro_direto():
                st.caption(":orange[:material/bolt: Cadastro direto: este colaborador será cadastrado sem chamado.]")
            elif not tem_chamado:
                st.caption(":orange[Sem chamado aberto: abra o chamado do colaborador (passo 1) ou escolha **Cadastrar "
                           "sem chamado** no quadro 2 e 3.]")
            if modo_cad != "simulacao" and not r["colaborador_id"]:
                rotulo_api = (f"Testar cadastro {meio_txt()}" if modo_cad == "teste"
                              else f"Cadastrar na SULTS {meio_txt()}")
                if acoes.button(rotulo_api, icon=":material/cloud_upload:",
                                disabled=bool(problemas) or not pode or (modo_cad == "producao" and not libera_sem_chamado)):
                    dados = dados_para_api(r, nome, cpf_d, tel, cnpj_d, cargo, login, senha,
                                           u["unidade"] if unidade_encontrada else "")
                    with st.spinner("O robô está abrindo a SULTS no navegador…" if pela_tela()
                                    else "O robô está conferindo o cadastro na SULTS…"):
                        resultado = sults.executar(cli.criar_usuario, dados)
                    registrar_pessoa_api(r, dados, resultado, f"Cadastrar pessoa ({meio_txt()})")
                    st.session_state.criacao_msg = ("ok" if resultado.ok else "erro", resultado.mensagem, "")
                    st.session_state.criacao_ver += 1
                    st.rerun()
            confirma = st.checkbox("A pessoa e o login já foram criados na SULTS" if not ch_teste
                                   else "Testar a conclusão (nada é enviado)", key=f"c_conf_{rid}")
            rotulo_fim = ("Testar conclusão" if ch_teste else "Concluir cadastro e encerrar chamado" if tem_chamado
                          else "Concluir cadastro (sem chamado)")
            if falta_criar_na_sults(r):
                st.caption(f":orange[:material/hourglass_top: Primeiro use **Cadastrar na SULTS {meio_txt()}**: o "
                           "Concluir só fica liberado depois que o robô criar a pessoa e o login.]")
            if acoes.button(rotulo_fim, type="primary", icon=":material/task_alt:",
                            disabled=bool(problemas) or not pode or not confirma or not ok_ch
                            or (not ch_teste and not libera_sem_chamado) or falta_criar_na_sults(r)):
                finalizar([{"r": r, "login": login, "senha": senha, "nome": nome, "cpf": cpf_d, "telefone": tel,
                            "cnpj": cnpj_d, "cargo": cargo, "unidade": u["unidade"] if unidade_encontrada else ""}],
                          ch_teste)
        elif grupo in ("primeiro", "senha") and ja_existe:
            login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
            if grupo == "primeiro" and acoes.button("Responder com o login atual", type="primary",
                                                     icon=":material/reply:", disabled=not pode):
                concluir(r, "Liberado", "Informar login existente", sults.Resultado(True, f"Login {login_atual} informado"),
                         login=login_atual, obs="Já possuía usuário", resposta=texto_ja_tem(nome, login_atual))
            if acoes.button("Redefinir senha", type="primary" if grupo == "senha" else "secondary",
                            icon=":material/lock_reset:", disabled=not pode):
                concluir(r, "Liberado", "Redefinir senha", sults.executar(cli.redefinir_senha, login_atual),
                         login=login_atual, resposta=texto_ja_tem(nome, login_atual))
        elif grupo == "bloqueado" and ja_existe:
            login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
            if acoes.button("Desbloquear usuário", type="primary", icon=":material/lock_open:", disabled=not pode):
                concluir(r, "Liberado", "Desbloquear", sults.executar(cli.desbloquear, login_atual), login=login_atual)
        elif grupo == "mudanca" and ja_existe:
            login_atual = base.loc[base["cpf"] == cpf_d, "login"].iloc[0]
            if acoes.button("Atualizar unidade e cargo", type="primary", icon=":material/swap_horiz:",
                            disabled=not pode or "CNPJ não encontrado em Unidades" in problemas):
                concluir(r, "Liberado", "Atualizar unidade/cargo",
                         sults.executar(cli.atualizar_vinculo, login_atual, cnpj_d, cargo), login=login_atual)
        elif grupo == "outros":
            st.caption("Pedidos com motivo livre: leia o texto do formulário e registre o atendimento.")
        else:
            st.caption(":red[CPF não encontrado na base SULTS. Confirme o CPF com a loja ou trate como primeiro acesso.]")

        obs = st.text_input("Observação (vai para o histórico e para a resposta de recusa)", key=f"c_obs_{rid}")
        if grupo == "outros" and acoes.button("Marcar como atendido", type="primary", icon=":material/task_alt:",
                                              disabled=not pode):
            concluir(r, "Liberado", "Atendimento manual", sults.Resultado(True, "Atendimento registrado"), obs=obs)
        if acoes.button("Em análise", icon=":material/hourglass_top:", disabled=not pode):
            arm.gravar_status(rid, status="Em análise", responsavel=ui.operador(), observacoes=obs)
            st.session_state.criacao_ver += 1
            st.rerun()
        if acoes.button("Recusar – dados incorretos", icon=":material/block:", disabled=not pode):
            motivo = obs or (r["pendencias"] or "dados incorretos").lower()
            concluir(r, "Recusado – dados incorretos", "Recusar pedido", sults.Resultado(True, "Pedido recusado"),
                     obs=motivo, resposta=texto_recusado(nome, motivo))


if msg := st.session_state.pop("criacao_msg", None):
    tipo, texto, resposta = msg
    (st.success if tipo == "ok" else st.error)(texto, icon=":material/task_alt:" if tipo == "ok" else ":material/error:")
    if resposta:
        ui.mensagem_chamado("Resposta sugerida para o colaborador", resposta)

ABAS = [":material/how_to_reg: Fila de cadastro", ":material/upload_file: Receber planilha",
        ":material/alternate_email: Gerar e-mails", ":material/table_view: Planilha de cadastros"]
aba_fila, aba_planilha, aba_email, aba_cad = st.tabs(ABAS, key="cad_aba", on_change="rerun")
if aba_fila.open:
    with aba_fila:
        secao_fila()
if aba_planilha.open:
    with aba_planilha:
        secao_receber_planilha()
        secao_planilhas_em_atendimento()
if aba_email.open:
    with aba_email:
        secao_gerar_emails()
if aba_cad.open:
    with aba_cad:
        secao_planilha_cadastros()
