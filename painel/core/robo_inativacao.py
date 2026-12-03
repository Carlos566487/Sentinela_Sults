"""Integração do painel com o robô (pasta robo/ do Sentinela_Sults).

O robô roda em processo separado, com o .venv único do projeto e o .env do robô.
Os eventos chegam linha a linha para o painel exibir o andamento ao vivo.

Proteções de produção:
  - uma execução por vez (trava em dados/robo.lock, liberada sozinha se o processo morrer);
  - tempo máximo por execução (o robô e o Edge são encerrados se passar do limite);
  - o token da API nunca passa pelo painel (só se está preenchido).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

import pandas as pd

import config

PASTA_CORE = Path(__file__).resolve().parent
RUNNER = PASTA_CORE / "runner_inativacao.py"
RUNNER_ASSUMIDOS = PASTA_CORE / "runner_assumidos.py"
RUNNER_API = PASTA_CORE / "runner_api.py"
MARCA = "@@RESULTADO "
ARQ_RASTREIO = config.AGENTE_INATIVACAO_DIR / "historico" / "rastreabilidade.csv"
ARQ_ENCERRADOS = config.AGENTE_INATIVACAO_DIR / "historico" / "chamados_encerrados.csv"
ARQ_TRAVA = config.DADOS / "robo.lock"
TEMPO_MAXIMO_S = int(os.environ.get("SULTS_ROBO_TEMPO_MAXIMO_MIN", "40")) * 60
MENSAGEM_PADRAO = "Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS."
OPCOES_ENCERRAMENTO = {
    "resolver": "Resolver o chamado",
    "concluir": "Resolver e concluir",
    "nao": "Não encerrar",
}

CODIGOS_SAIDA = {
    0: "Concluído",
    1: "Erro inesperado: veja o registro técnico e a pasta prints do robô",
    2: "Acesso recusado: confira usuário/senha ou o token da API no .env do robô",
    3: "Parada de segurança: verifique o chamado manualmente",
    4: "Inativação não confirmada após as tentativas",
    5: "Pessoa inativada, mas a API não conseguiu encerrar o chamado: encerre-o manualmente",
    -9: "Execução interrompida: passou do tempo máximo",
}


class RoboOcupado(RuntimeError):
    """Já existe uma execução do robô em andamento."""


# ---------------------------------------------------------------------------- configuração
def ler_env_robo() -> dict:
    """Valores do .env do robô, SEM o token (que nunca sai do robô)."""
    valores = {}
    arq = config.AGENTE_INATIVACAO_DIR / ".env"
    try:
        for linha in arq.read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                chave, valor = linha.split("=", 1)
                valores[chave.strip()] = valor.strip().strip('"').strip("'")
    except OSError:
        pass
    for segredo in ("SULTS_API_TOKEN", "SULTS_SENHA"):  # só interessa saber se está preenchido
        valores[segredo] = "***" if valores.get(segredo) else ""
    return valores


def config_robo() -> dict:
    """Configuração lida do .env do robô. O TOKEN nunca sai daqui: só se está preenchido."""
    valores = ler_env_robo()
    token_ok = bool(valores.get("SULTS_API_TOKEN"))
    usuario, categoria = valores.get("SULTS_API_USUARIO_ID", ""), valores.get("SULTS_CATEGORIA_INATIVACAO_ID", "")
    usar_api = valores.get("USAR_API", "false").lower() == "true"
    api_ok = usar_api and token_ok and usuario.isdigit() and categoria.isdigit()
    if api_ok:
        motivo = ""
    elif not usar_api:
        motivo = "USAR_API=false no .env do robô"
    elif not token_ok:
        motivo = "token da API vazio no .env do robô"
    else:
        motivo = "SULTS_API_USUARIO_ID / SULTS_CATEGORIA_INATIVACAO_ID não preenchidos (use ferramentas/descobrir_ids.py)"
    fechar = valores.get("FECHAR_CHAMADO", "resolver").lower()
    return {
        "api_ok": api_ok,
        "motivo": motivo,
        "login_ok": bool(valores.get("SULTS_USUARIO") and valores.get("SULTS_SENHA")),
        "fechar": fechar if fechar in OPCOES_ENCERRAMENTO else "nao",
        "modo_teste_env": valores.get("MODO_TESTE", "false").lower() == "true",
        "conferir_nome": valores.get("CONFERIR_NOME", "true").lower() == "true",
        "aguardando_solicitante": valores.get("INCLUIR_AGUARDANDO_SOLICITANTE", "false").lower() == "true",
        "cpanel_ok": all(valores.get(k) for k in ("CPANEL_FRANQUIAS_URL", "CPANEL_FRANQUIAS_USUARIO",
                                                   "CPANEL_FRANQUIAS_TOKEN")),
        "email_inativacao": (lambda op: op if op in ("nao", "suspender", "excluir") else "nao")(
            valores.get("EMAIL_INATIVACAO", "nao").strip().lower()),
        "planilha_inativacoes": valores.get("PLANILHA_INATIVACOES") or "historico/Inativacoes_SULTS.xlsx",
        "mensagem": valores.get("MENSAGEM_ENCERRAMENTO") or MENSAGEM_PADRAO,
        "privado": valores.get("ENCERRAMENTO_PRIVADO", "false").lower() == "true",
    }


def disponivel() -> tuple[bool, str]:
    pasta = config.AGENTE_INATIVACAO_DIR
    if not (pasta / config.AGENTE_INATIVACAO_SCRIPT).exists():
        return False, f"Robô não encontrado em {pasta}"
    if not (pasta / ".env").exists():
        return False, f"Arquivo .env do robô não encontrado em {pasta}"
    if not config.AGENTE_PYTHON.exists():
        return False, "Ambiente Python do projeto não encontrado: rode instalar.bat na pasta Sentinela_Sults"
    return True, str(pasta)


# ---------------------------------------------------------------------------- uma execução por vez
def _pid_vivo(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        codigo = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(codigo))
        k32.CloseHandle(h)
        return bool(ok) and codigo.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def execucao_em_andamento() -> dict | None:
    """{pid, inicio, descricao, operador} da execução atual, ou None. Trava órfã é apagada."""
    try:
        info = json.loads(ARQ_TRAVA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if ARQ_TRAVA.exists() and time.time() - ARQ_TRAVA.stat().st_mtime > 60:
            ARQ_TRAVA.unlink(missing_ok=True)  # trava corrompida/antiga
        return None
    pid = int(info.get("pid") or 0)
    if pid and not _pid_vivo(pid):
        ARQ_TRAVA.unlink(missing_ok=True)
        return None
    if not pid and time.time() - ARQ_TRAVA.stat().st_mtime > 60:  # travou antes de iniciar o processo
        ARQ_TRAVA.unlink(missing_ok=True)
        return None
    return info


def _travar(descricao: str, operador: str) -> None:
    ARQ_TRAVA.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(ARQ_TRAVA, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            atual = execucao_em_andamento()
            if atual:
                raise RoboOcupado(f"O robô já está trabalhando ({atual.get('descricao', '')}, iniciado às "
                                  f"{atual.get('inicio', '?')} por {atual.get('operador') or 'outro operador'}).")
            continue  # trava órfã removida: tenta de novo
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": 0, "inicio": datetime.now().strftime("%H:%M"), "descricao": descricao,
                       "operador": operador}, f, ensure_ascii=False)
        return
    raise RoboOcupado("Não foi possível reservar o robô. Tente de novo em instantes.")


def _anotar_pid(pid: int) -> None:
    try:
        info = json.loads(ARQ_TRAVA.read_text(encoding="utf-8"))
        info["pid"] = pid
        ARQ_TRAVA.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass


def _liberar(pid: int) -> None:
    try:
        info = json.loads(ARQ_TRAVA.read_text(encoding="utf-8"))
        if int(info.get("pid") or 0) in (0, pid):
            ARQ_TRAVA.unlink(missing_ok=True)
    except (OSError, ValueError):
        ARQ_TRAVA.unlink(missing_ok=True)


def _encerrar_arvore(pid: int) -> None:
    """Encerra o robô E o Edge aberto por ele."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


# ---------------------------------------------------------------------------- execução
@dataclass
class Evento:
    tipo: str  # "log" | "resultado" | "fim"
    texto: str = ""
    dados: dict = field(default_factory=dict)


def _ambiente(modo_teste: bool, fechar: str | None = None, conferir_nome: bool | None = None,
              aguardando_solicitante: bool | None = None, email_inativacao: str | None = None,
              operador: str = "") -> dict:
    env = os.environ.copy()
    env.update({
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        # sobrepõe o .env do robô (load_dotenv não substitui variáveis já definidas)
        "MODO_TESTE": "true" if modo_teste else "false",
        "MANTER_NAVEGADOR_ABERTO": "false",  # senão o robô espera o Edge ser fechado
    })
    if fechar in OPCOES_ENCERRAMENTO:
        env["FECHAR_CHAMADO"] = fechar  # opção escolhida no painel
    if conferir_nome is not None:
        # False = inativa só pelo CPF (o nome do chamado não é comparado com o da SULTS)
        env["CONFERIR_NOME"] = "true" if conferir_nome else "false"
    if aguardando_solicitante is not None:
        # True = a busca também traz chamados "Aguardando solicitante" (devolvidos para correção)
        env["INCLUIR_AGUARDANDO_SOLICITANTE"] = "true" if aguardando_solicitante else "false"
    if email_inativacao in ("nao", "suspender", "excluir"):
        # depois da inativação confirmada: suspender = inativa a caixa no cPanel (reversível);
        # excluir = apaga a caixa e as mensagens (irreversível)
        env["EMAIL_INATIVACAO"] = email_inativacao
    if operador:
        env["SENTINELA_OPERADOR"] = operador  # vai para a planilha definitiva de inativações
    return env


def _executar(cmd: list[str], modo_teste: bool, fechar: str | None = None, *, descricao: str = "robô",
              operador: str = "", travar: bool = True, tempo_maximo: int = TEMPO_MAXIMO_S,
              conferir_nome: bool | None = None, aguardando_solicitante: bool | None = None,
              email_inativacao: str | None = None) -> Iterator[Evento]:
    if travar:
        _travar(descricao, operador)  # RoboOcupado se já houver uma execução
    try:
        proc = subprocess.Popen(
            cmd, cwd=config.AGENTE_INATIVACAO_DIR, env=_ambiente(modo_teste, fechar, conferir_nome, aguardando_solicitante, email_inativacao, operador),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        if travar:
            _liberar(0)
        raise
    if travar:
        _anotar_pid(proc.pid)
    estourou = threading.Event()

    def _vigia():
        if proc.poll() is None:
            estourou.set()
            _encerrar_arvore(proc.pid)

    vigia = threading.Timer(tempo_maximo, _vigia)
    vigia.daemon = True
    vigia.start()
    terminou = False
    try:
        assert proc.stdout is not None
        for linha in proc.stdout:
            linha = linha.rstrip()
            if not linha:
                continue
            if linha.startswith(MARCA):
                try:
                    yield Evento("resultado", dados=json.loads(linha[len(MARCA):]))
                except json.JSONDecodeError:
                    yield Evento("log", linha)
            else:
                yield Evento("log", linha)
        codigo = -9 if estourou.is_set() else proc.wait()
        terminou = True
        yield Evento("fim", CODIGOS_SAIDA.get(codigo, f"Código de saída {codigo}"), {"codigo": codigo})
    finally:
        vigia.cancel()
        # Se a página do painel foi fechada no meio, o robô CONTINUA até o fim (não deixa uma inativação
        # pela metade); a trava é liberada sozinha quando o processo terminar.
        if terminou and travar:
            _liberar(proc.pid)


def inativar_cpfs(itens: list[dict], modo_teste: bool, fechar: str | None = None, operador: str = "",
                  conferir_nome: bool | None = None, email_inativacao: str | None = None) -> Iterator[Evento]:
    """itens: [{item, chamado, cpf, nome, cnpj}] já conferidos no painel (passos 15 a 29 do robô).
    Com a garantia do 29.1 e a API ligada, o chamado é encerrado conforme `fechar`."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False)
        entrada = f.name
    try:
        yield from _executar([str(config.AGENTE_PYTHON), str(RUNNER), str(config.AGENTE_INATIVACAO_DIR), entrada],
                             modo_teste, fechar, descricao=f"inativar {len(itens)} CPF(s) conferido(s)",
                             operador=operador, conferir_nome=conferir_nome, email_inativacao=email_inativacao)
    finally:
        Path(entrada).unlink(missing_ok=True)


def varrer_assumidos(operador: str = "") -> Iterator[Evento]:
    """Somente leitura (sem API): lê 'Recebido' chamado a chamado e capta CPF/nome/CNPJ."""
    yield from _executar([str(config.AGENTE_PYTHON), str(RUNNER_ASSUMIDOS), str(config.AGENTE_INATIVACAO_DIR), "ler"],
                         modo_teste=True, descricao="consultar chamados", operador=operador)


def processar_assumidos(modo_teste: bool, limite: int = 0, fechar: str | None = None, incluir_fila: bool = False,
                        operador: str = "", conferir_nome: bool | None = None,
                        aguardando_solicitante: bool | None = None,
                        email_inativacao: str | None = None) -> Iterator[Evento]:
    """Atende os chamados de inativação: os já assumidos e, se pedido, os da Fila (o robô assume).
    Em cada um capta o CPF, inativa (passos 15 a 29) e, com a garantia do 29.1, encerra. limite=0 = todos."""
    cmd = [str(config.AGENTE_PYTHON), str(RUNNER_ASSUMIDOS), str(config.AGENTE_INATIVACAO_DIR), "processar", str(limite)]
    if incluir_fila:
        cmd.append("fila")
    yield from _executar(cmd, modo_teste, fechar, descricao="atender chamados de inativação", operador=operador,
                         conferir_nome=conferir_nome, aguardando_solicitante=aguardando_solicitante,
                         email_inativacao=email_inativacao)


def processar_proximo_chamado(modo_teste: bool, fechar: str | None = None, operador: str = "",
                              conferir_nome: bool | None = None,
                              aguardando_solicitante: bool | None = None,
                              email_inativacao: str | None = None) -> Iterator[Evento]:
    """Roda o robô original completo (passos 0 a 32): um chamado por execução."""
    yield from _executar([str(config.AGENTE_PYTHON), config.AGENTE_INATIVACAO_SCRIPT], modo_teste, fechar,
                         descricao="robô original (1 chamado)", operador=operador, conferir_nome=conferir_nome,
                         aguardando_solicitante=aguardando_solicitante, email_inativacao=email_inativacao)


def _rodar_api(args: list[str], modo_teste: bool = True, tempo: int = 120,
              aguardando_solicitante: bool | None = None) -> tuple[dict, list[str], int]:
    """Executa o runner_api (rápido, sem navegador). Devolve (resultado, log, código)."""
    log, res, fim = acompanhar(
        _executar([str(config.AGENTE_PYTHON), str(RUNNER_API), str(config.AGENTE_INATIVACAO_DIR), *args],
                  modo_teste, travar=False, tempo_maximo=tempo, aguardando_solicitante=aguardando_solicitante),
        lambda _l: None)
    return (res[-1] if res else {}), log, fim.get("codigo", 1)


def situacao_sults(aguardando_solicitante: bool | None = None) -> dict:
    """Pendências de inativação pela API, sem abrir o navegador:
    {ok, motivo, login_ok, modo, chamados:[{chamado, aberto_em, solicitante, unidade, onde, cpf, nome, cnpj,
    leitura, ultimo_resultado}], consultado_em}."""
    res, log, codigo = _rodar_api(["status"], aguardando_solicitante=aguardando_solicitante)
    if not res:
        ultima = next((l for l in reversed(log) if "Error" in l or "ERRO" in l.upper()), "")
        res = {"ok": False, "motivo": ultima[-200:] or f"consulta falhou (código {codigo})", "chamados": []}
    res["consultado_em"] = datetime.now().strftime("%H:%M")
    return res


def chamados_sults(departamento: str | None = "Tecnologia") -> dict:
    """Lê os chamados ABERTOS da SULTS (API, sem navegador) e os classifica por situação e assunto.
    {ok, motivo, departamento, totais:{total, nao_assumido, recebido, outro_responsavel},
     por_assunto:[{assunto, total, nao_assumido, recebido, outro_responsavel, chamados}], chamados:[...],
     consultado_em}. departamento=None -> todos os departamentos."""
    res, log, codigo = _rodar_api(["classificar", departamento or "todos"])
    if not res:
        ultima = next((l for l in reversed(log) if "Error" in l or "ERRO" in l.upper()), "")
        res = {"ok": False, "motivo": ultima[-200:] or f"consulta falhou (código {codigo})"}
    res["consultado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    return res


def pedir_correcao(chamado: str, mensagem: str, modo_teste: bool) -> dict:
    """Devolve o chamado ao solicitante (Aguardando solicitante) com a mensagem. {ok, interacao_id, motivo}."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(mensagem)
        arq = f.name
    try:
        res, _log, _cod = _rodar_api(["devolver", str(chamado), arq], modo_teste=modo_teste)
    finally:
        Path(arq).unlink(missing_ok=True)
    return res or {"ok": False, "motivo": "sem resposta do robô"}


def acompanhar(eventos: Iterator[Evento], ao_log: Callable[[list[str]], None], ao_resultado=None) -> tuple[list[str], list[dict], dict]:
    """Consome os eventos, mantendo o log e repassando resultados. Devolve (log, resultados, fim)."""
    linhas, resultados, fim = [], [], {}
    for ev in eventos:
        if ev.tipo == "log":
            linhas.append(ev.texto)
            ao_log(linhas)
        elif ev.tipo == "resultado":
            resultados.append(ev.dados)
            if ao_resultado:
                ao_resultado(ev.dados)
        else:
            fim = {"mensagem": ev.texto, **ev.dados}
    return linhas, resultados, fim


# ---------------------------------------------------------------------------- linguagem do operador
_ETAPAS = [
    (r"Buscando chamados|\(API\) - \d+ chamado|2 \(API\)", "Consultando os pedidos de inativação na SULTS"),
    (r"Acessando https?://|Digitando usu|Digitando senha|Clicando em 'Entrar'|1º - Abrindo navegador",
     "Entrando na SULTS"),
    (r"'Recebido'|Aguardando a lista", "Abrindo a lista de chamados recebidos"),
    (r"Abrindo o chamado #(\d+)|\[\d+/\d+\] #(\d+)|\[\d+/\d+\] chamado #(\w+)", "Atendendo o chamado #{0}"),
    (r"12º - Clicando em 'Assumir'|robô vai assumir", "Assumindo o chamado"),
    (r"CPF captado|Valor lido no campo|6 - #\d+ CPF", "Lendo o CPF do colaborador"),
    (r"1[5-9]º|2[0-3]º", "Abrindo o cadastro de pessoas"),
    (r"2[45]º", "Procurando o CPF no cadastro da SULTS"),
    (r"26º", "Conferindo o nome do colaborador"),
    (r"27º|28º", "Inativando o acesso"),
    (r"29º|29\.[12]", "Confirmando a inativação"),
    (r"30º|31º", "Encerrando o chamado com a mensagem padrão"),
]


def etapa_amigavel(linha: str) -> str | None:
    """Traduz uma linha do log técnico em uma frase curta para o operador (ou None)."""
    msg = linha.split("|", 2)[-1].strip()
    for padrao, frase in _ETAPAS:
        m = re.search(padrao, msg)
        if m:
            numeros = [g for g in m.groups() if g] if m.groups() else []
            return frase.format(*(numeros or ["?"]))
    return None


def classificar(resultado: dict) -> dict:
    """Resultado de um chamado -> {icone, titulo, proximo, tipo} em linguagem simples.
    tipo: ok | aviso | corrigir | erro | info."""
    estado = resultado.get("estado", "")
    detalhe = resultado.get("detalhe") or resultado.get("mensagem") or ""
    fechado = resultado.get("chamado_fechado") or "nao"
    d = detalhe.lower()
    if estado == "ok":
        if fechado in ("resolvido", "concluido"):
            return {"icone": "✅", "tipo": "ok", "titulo": "Inativado e chamado encerrado",
                    "proximo": "Nada a fazer."}
        if "30º" in detalhe or "31º" in detalhe or resultado.get("erro_encerramento"):
            return {"icone": "⚠️", "tipo": "aviso", "titulo": "Inativado, mas o chamado não foi encerrado",
                    "proximo": "Encerre o chamado na SULTS (a API falhou)."}
        return {"icone": "✅", "tipo": "ok", "titulo": "Inativado (chamado continua aberto)",
                "proximo": "Encerre o chamado na SULTS ou ligue o encerramento automático."}
    if estado == "teste":
        return {"icone": "🧪", "tipo": "info", "titulo": "Teste OK: tudo pronto para inativar",
                "proximo": "Rode em \"Produção\" para inativar."}
    if estado == "ja_inativado":
        return {"icone": "☑️", "tipo": "aviso", "titulo": "Já estava inativado",
                "proximo": "Falta só encerrar o chamado (ligue o encerramento automático e rode de novo)."}
    if estado in ("lido", "na_fila"):
        return {"icone": "🔎", "tipo": "info", "titulo": "Consultado", "proximo": ""}
    if estado == "repetir":
        return {"icone": "🔁", "tipo": "erro", "titulo": "A SULTS não confirmou a inativação",
                "proximo": "Rode de novo; se repetir, confira o cadastro manualmente."}
    if "cpf inválido" in d or "cpf inv" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "CPF informado no chamado é inválido",
                "proximo": "Peça a correção ao solicitante."}
    if "não está cadastrado" in d or "nao esta cadastrado" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "CPF não cadastrado na SULTS",
                "proximo": "Confirme o CPF com o solicitante."}
    if "nome divergente" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "Nome do chamado diferente do cadastro",
                "proximo": "Confira se é a mesma pessoa; se for outra, peça a correção."}
    if "cpf corrigido na resposta" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "CPF corrigido na resposta, mas sem nome para conferir",
                "proximo": "Confira o CPF e rode com \"Conferir o nome\" desligado, ou peça o nome completo."}
    if "mais de um cpf" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "O chamado tem mais de um CPF",
                "proximo": "Peça ao solicitante um chamado por colaborador."}
    if "não encontrado no chamado" in d or "não apareceu no chamado" in d:
        return {"icone": "✏️", "tipo": "corrigir", "titulo": "CPF não encontrado no chamado",
                "proximo": "Peça ao solicitante para informar o CPF."}
    if "assumir" in d:
        return {"icone": "⛔", "tipo": "erro", "titulo": "Não consegui assumir o chamado",
                "proximo": "Assuma-o manualmente na SULTS e rode de novo."}
    if "login" in d or "senha" in d:
        return {"icone": "🔑", "tipo": "erro", "titulo": "Não consegui entrar na SULTS",
                "proximo": "Confira usuário e senha no .env do robô."}
    if estado == "parada":
        return {"icone": "⛔", "tipo": "erro", "titulo": "Parada de segurança (nada foi alterado)",
                "proximo": "Veja o detalhe e confira o chamado."}
    return {"icone": "❌", "tipo": "erro", "titulo": "Erro inesperado",
            "proximo": "Veja o registro técnico e tente de novo."}


MENSAGEM_CORRECAO = (
    "Olá! Não conseguimos concluir a inativação: {motivo}.\n"
    "Por favor, confira os dados do colaborador e responda este chamado com o CPF correto "
    "(apenas números) e o nome completo. Assim que recebermos, a inativação é feita."
)


def motivo_correcao(resultado: dict) -> str:
    titulo = classificar(resultado)["titulo"]
    return {
        "CPF informado no chamado é inválido": "o CPF informado não é válido",
        "CPF não cadastrado na SULTS": "o CPF informado não está cadastrado na SULTS",
        "Nome do chamado diferente do cadastro": "o nome informado não confere com o cadastro do CPF",
        "O chamado tem mais de um CPF": "o chamado tem mais de um CPF",
        "CPF não encontrado no chamado": "o CPF do colaborador não foi informado",
    }.get(titulo, "os dados do colaborador não conferem")


# ---------------------------------------------------------------------------- registros do robô
def ler_rastreio() -> pd.DataFrame:
    """historico/rastreabilidade.csv do robô (registro oficial)."""
    if not ARQ_RASTREIO.exists():
        return pd.DataFrame()
    df = pd.read_csv(ARQ_RASTREIO, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df["_inicio"] = pd.to_datetime(df.get("inicio", ""), format="%d/%m/%Y %H:%M:%S", errors="coerce")
    return df.sort_values("_inicio", ascending=False).reset_index(drop=True)


def rastreio_desde(momento: datetime) -> pd.DataFrame:
    df = ler_rastreio()
    if df.empty:
        return df
    return df[df["_inicio"] >= pd.Timestamp(momento).floor("s")]


def ler_encerrados() -> pd.DataFrame:
    """historico/chamados_encerrados.csv do robô: um registro por chamado encerrado com êxito."""
    if not ARQ_ENCERRADOS.exists():
        return pd.DataFrame()
    df = pd.read_csv(ARQ_ENCERRADOS, sep=";", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df["_data"] = pd.to_datetime(df.get("data_encerramento", ""), format="%d/%m/%Y %H:%M:%S", errors="coerce")
    return df.sort_values("_data", ascending=False).reset_index(drop=True)


def planilha_inativacoes() -> Path:
    """Planilha definitiva de inativações (gravada pelo robô; fora do Git)."""
    p = Path(config_robo().get("planilha_inativacoes") or "historico/Inativacoes_SULTS.xlsx")
    return p if p.is_absolute() else config.AGENTE_INATIVACAO_DIR / p
