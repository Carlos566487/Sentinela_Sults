# -*- coding: utf-8 -*-
"""
Grava os cliques do cadastro de um colaborador na tela da SULTS, para mapear o cadastro pela tela (cadastro_tela.py).

Uso (duplo clique em ferramentas\\gravar_tela_cadastro.bat, ou na pasta robo):
    ..\\.venv\\Scripts\\python ferramentas\\gravar_tela_cadastro.py [nome-da-gravacao]

Como funciona:
  1. Abre o Edge, entra na SULTS com SULTS_USUARIO/SULTS_SENHA do .env e guarda a sessão num arquivo temporário.
     Assim a gravação começa JÁ LOGADA e a senha de login não aparece no arquivo gravado.
  2. Abre o gravador do Playwright (duas janelas: o Edge e o "Playwright Inspector", que mostra o código gerado).
  3. Faça o cadastro completo de UMA pessoa de teste, como faria à mão. Use dados FICTÍCIOS (CPF de teste).
  4. Feche o Edge: o código fica em robo\\mapeamento\\<nome>_<data>.py e o arquivo da sessão é apagado.

O arquivo gravado contém tudo o que foi digitado (nome, CPF, senha provisória de teste). A pasta robo\\mapeamento\\
fica fora do git. Envie o arquivo (ou cole o conteúdo) para implementar os passos em cadastro_tela.py.
"""
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
os.chdir(PASTA)
sys.path.insert(0, str(PASTA))

import agente_inativacao_sults as ag  # noqa: E402  (.env e login da SULTS)
import cadastro_tela as ct  # noqa: E402  (mesma abertura e conferência do login do robô)

SAIDA = PASTA / "mapeamento"


def entrar_e_guardar_sessao(destino: Path) -> None:
    """Login com janela visível (a SULTS não aceita navegador sem janela); a janela fecha sozinha depois."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        navegador = pw.chromium.launch(channel=ag.CANAL_NAVEGADOR or None, headless=False)
        try:
            contexto = navegador.new_context(locale="pt-BR")
            ct.entrar_na_sults(contexto.new_page())
            contexto.storage_state(path=str(destino))
        finally:
            navegador.close()


def main() -> int:
    if not (ag.USUARIO and ag.SENHA):
        print("Preencha SULTS_USUARIO e SULTS_SENHA no .env do robô.")
        return 2
    nome = (sys.argv[1] if len(sys.argv) > 1 else "cadastro").strip().replace(" ", "_") or "cadastro"
    SAIDA.mkdir(exist_ok=True)
    arquivo = SAIDA / f"{nome}_{datetime.now():%Y%m%d_%H%M%S}.py"
    sessao = Path(tempfile.gettempdir()) / f"sults_sessao_{os.getpid()}.json"
    try:
        print("1/2 - Entrando na SULTS (uma janela do Edge abre e fecha sozinha)...")
        entrar_e_guardar_sessao(sessao)
        print("2/2 - Abrindo o gravador. Faça o cadastro de UMA pessoa de teste e feche o Edge ao terminar.")
        print(f"      A gravação vai para: {arquivo}")
        subprocess.run([sys.executable, "-m", "playwright", "codegen", "--channel", ag.CANAL_NAVEGADOR or "msedge",
                        "--load-storage", str(sessao), "--target", "python", "--lang", "pt-BR",
                        "-o", str(arquivo), ag.URL], check=False)
    except Exception as erro:  # noqa: BLE001
        print(f"Não foi possível gravar: {erro}")
        return 1
    finally:
        sessao.unlink(missing_ok=True)  # a sessão dá acesso à SULTS: não fica no disco
    if arquivo.exists():
        print(f"Gravação salva em {arquivo}")
        return 0
    print("Nada foi gravado (o Edge foi fechado antes de qualquer ação?).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
