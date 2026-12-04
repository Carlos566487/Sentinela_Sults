"""Configurações do Sentinela_Sults · Painel de Automação SULTS.

Todos os caminhos podem ser trocados por variáveis de ambiente, sem mexer no código.
"""
from pathlib import Path
import os

# Identidade do projeto: mude AQUI e o nome muda no título da aba, no cabeçalho e no rodapé.
NOME_PROJETO = "Sentinela_Sults"            # nome oficial (documentos, logs, código)
NOME_COMPONENTE = "Painel de Automação SULTS"  # este componente; o outro é o robô de inativação
VERSAO = "3.14"                          # versão do produto (robô e painel andam juntos)
EMPRESA = "Diniz Franchising"

RAIZ = Path(__file__).resolve().parent          # ...\Sentinela_Sults\painel
PROJETO = RAIZ.parent                           # ...\Sentinela_Sults (pasta única do projeto)
DADOS = RAIZ / "dados"

# Planilha alimentada pelo fluxo "Forms → Controle SULTS" (Power Automate), sincronizada do SharePoint.
CONTROLE_ACESSO = Path(
    os.environ.get(
        "SULTS_CONTROLE_ACESSO",
        Path.home()
        / "DINIZ FRANCHISING ADMINISTRACAO LTDA"
        / "TI_FS - Documentos"
        / "TI_ARQUIVOS"
        / "Controle_Acesso_SULTS.xlsx",
    )
)
ABA_RESPOSTAS = "Respostas Forms"
ABA_UNIDADES = "Unidades"

# Diretório da planilha geral de usuários do SULTS (atualização manual):
# basta salvar aqui uma nova exportação "Pessoas" do SULTS; o painel usa sempre o arquivo mais recente.
BASE_SULTS_DIR = Path(os.environ.get("SULTS_BASE_DIR", DADOS / "base_sults"))
BASE_SULTS_ALERTA_DIAS = 7

# "simulacao" não altera nada no SULTS. "producao" usa o robô real (core/sults.py).
MODO = os.environ.get("SULTS_MODO", "simulacao").lower()
MODO_SIMULACAO = MODO != "producao"

DOMINIO_EMAIL = "franquias.oticasdiniz.com.br"

# Senha provisória (padrão da "Planilha para Preenchimento SULTS"): prefixo + 5 primeiras letras do primeiro nome,
# em minúsculas e sem acento. {ano} = ano corrente. Ex.: Maria da Silva -> DF@2026#maria
SENHA_PREFIXO = os.environ.get("SULTS_SENHA_PREFIXO", "DF@{ano}#")

# Planilha única de cadastros executados pelo sistema (base de cadastro e rastreabilidade). Tem CPF e senha
# provisória: fica em dados/ (fora do git). Pode apontar para outra pasta pela variável de ambiente.
PLANILHA_CADASTROS = Path(os.environ.get("SULTS_PLANILHA_CADASTROS", DADOS / "Cadastros_SULTS.xlsx"))

# Robô (Playwright + Edge + API): pasta "robo" ao lado desta. O painel o chama em processo separado,
# com o .env do robô e o ambiente Python único do projeto (.venv na raiz, criado por instalar.bat).
AGENTE_INATIVACAO_DIR = Path(os.environ.get("SULTS_AGENTE_INATIVACAO_DIR", PROJETO / "robo"))
AGENTE_INATIVACAO_SCRIPT = "agente_inativacao_sults.py"
AGENTE_PYTHON = Path(os.environ.get("SULTS_PYTHON", PROJETO / ".venv" / "Scripts" / "python.exe"))

# Mesmos status usados na aba Pedidos / Painel do Controle_Acesso_SULTS.xlsx
STATUS_PEDIDO = [
    "Pendente",
    "Em análise",
    "Cadastrado",
    "Liberado",
    "Recusado – dados incorretos",
]
STATUS_FINAIS = {"Cadastrado", "Liberado", "Recusado – dados incorretos"}

# Motivos do formulário → fila de tratamento
MOTIVOS = {
    "primeiro": "Primeiro acesso",
    "senha": "Esqueci minha senha",
    "bloqueado": "Usuário bloqueado",
    "mudanca": "Mudei de loja ou de cargo",
    "outros": "Outros motivos",
}

VISAO_PADRAO = "Colaborador - Universidade Diniz"
