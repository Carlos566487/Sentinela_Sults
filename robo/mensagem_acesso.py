# -*- coding: utf-8 -*-
"""
Sentinela_Sults - Mensagem de liberação de acesso no padrão "mensagem-de-fechamento-de-chamado" (WhatsApp).

Texto fixo, gerado sem IA: só os campos entre { } mudam. Usado na resposta pública do chamado de criação de usuário
(opção do painel) e no bloco "copiar para o WhatsApp" do painel.

Regras do padrão:
  - usa só os dados recebidos: nada é inventado, completado, corrigido ou mascarado;
  - credenciais exatamente como recebidas, sem formatação em volta;
  - as 3 URLs do modelo, uma vez cada, em texto simples;
  - faltando NOME, EMAIL, SENHA_EMAIL, USUARIO_SULTS ou SENHA_SULTS, a mensagem não é gerada (aviso no lugar);
  - sem espaços no fim das linhas.

Configuração no .env do robô (fora do Git, por serem dados pessoais):
    MENSAGEM_TELEFONE_SUPORTE=<telefone do suporte de TI>     (obrigatório)
    MENSAGEM_ATENDENTE=<nome de quem assina>                  (opcional; vazio: "Sou do time de TI da Diniz...")
Este módulo não importa nada do projeto: o painel o carrega direto pelo arquivo.
"""
import html
import os

URL_WEBMAIL = "https://webmail.oticasdiniz.com.br/logout"
URL_SULTS = "https://oticasdiniz.sults.com.br/solucoes"
URL_TUTORIAL = "https://youtu.be/36SToOAqQKU"

MODELO = """👋 Olá, *{NOME}*! Tudo bem?

Sou {ATENDENTE}, do time de TI da Diniz Franchising. Vou te acompanhar na liberação e no primeiro acesso ao e-mail corporativo e à plataforma Minha Diniz (SULTS).

🔐 *SEUS DADOS DE ACESSO*
📧 *E-mail corporativo*
• E-mail: {EMAIL}
• Senha: {SENHA_EMAIL}
• Acesse: """ + URL_WEBMAIL + """

💻 *Minha Diniz (SULTS)*
• Login: {USUARIO_SULTS}
• Senha: {SENHA_SULTS}
• Acesse: """ + URL_SULTS + """

⚠️ *IMPORTANTE*
• No primeiro acesso, troque a senha do e-mail e da SULTS.
• Siga o passo a passo do Manual de Uso do E-mail Corporativo.
• Você também receberá no seu e-mail corporativo as credenciais da SULTS.

📱 *Aplicativo SULTS*
1. Baixe o app SULTS na App Store (iPhone) ou na Play Store (Android).
2. Quando o app pedir o nome da empresa, digite: oticasdiniz
3. Tutorial de instalação: """ + URL_TUTORIAL + """

📞 *Suporte de TI*
Qualquer dúvida ou dificuldade, é só me chamar por aqui ou pelo telefone {TELEFONE}."""

OBRIGATORIOS = ("NOME", "EMAIL", "SENHA_EMAIL", "USUARIO_SULTS", "SENHA_SULTS")


def configuracao(env: dict | None = None) -> dict:
    env = os.environ if env is None else env
    return {"ATENDENTE": (env.get("MENSAGEM_ATENDENTE") or "").strip(),
            "TELEFONE": (env.get("MENSAGEM_TELEFONE_SUPORTE") or "").strip()}


def gerar(nome, email, senha_email, usuario_sults, senha_sults, env: dict | None = None) -> tuple[str, str]:
    """Devolve (mensagem, aviso). Com campo faltando: ('', '⚠️ Mensagem não gerada para ...: falta ...')."""
    campos = {"NOME": nome, "EMAIL": email, "SENHA_EMAIL": senha_email, "USUARIO_SULTS": usuario_sults,
              "SENHA_SULTS": senha_sults}
    campos = {k: str(v or "").strip() for k, v in campos.items()}
    faltam = [k for k in OBRIGATORIOS if not campos[k]]
    conf = configuracao(env)
    if not conf["TELEFONE"]:
        faltam.append("TELEFONE (MENSAGEM_TELEFONE_SUPORTE no .env do robô)")
    if faltam:
        quem = campos["NOME"] or "colaborador sem nome"
        return "", f"⚠️ Mensagem não gerada para {quem}: falta {', '.join(faltam)}."
    texto = MODELO if conf["ATENDENTE"] else MODELO.replace("Sou {ATENDENTE}, do time", "Sou do time")
    for chave, valor in (campos | conf).items():  # replace (não format): senhas podem ter { }
        texto = texto.replace("{" + chave + "}", valor)
    return "\n".join(l.rstrip() for l in texto.splitlines()), ""


def para_html(texto: str) -> str:
    """Mesmas linhas no chamado da SULTS: um parágrafo por linha (linha vazia vira parágrafo vazio)."""
    return "".join(f"<p>{html.escape(l)}</p>" if l else "<p><br></p>" for l in texto.splitlines())
