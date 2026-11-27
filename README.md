<div align="center">

<img src="painel/assets/logo_diniz_franchising.png" alt="Diniz Franchising" height="72">

# Sentinela_Sults

**Automação dos chamados de usuários do SULTS: robô RPA + painel web de operação**

![Versão](https://img.shields.io/badge/versão-3.3-B7002B)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Microsoft%20Edge-2EAD33?logo=playwright&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-painel-FF4B4B?logo=streamlit&logoColor=white)
![API](https://img.shields.io/badge/SULTS-API%20v2-1C1C21)
![Testes](https://img.shields.io/badge/testes-64%20passando-2EAD33)
![LGPD](https://img.shields.io/badge/LGPD-dados%20fora%20do%20Git-1C1C21)

Diniz Franchising · Tecnologia da Informação

</div>

---

## Sumário

1. [Visão geral](#1-visão-geral)
2. [Benefícios](#2-benefícios)
3. [Arquitetura](#3-arquitetura)
4. [Fluxo de inativação](#4-fluxo-de-inativação)
5. [Telas do painel](#5-telas-do-painel)
6. [Requisitos](#6-requisitos)
7. [Instalação](#7-instalação)
8. [Configuração](#8-configuração)
9. [Como usar](#9-como-usar)
10. [Travas de segurança](#10-travas-de-segurança)
11. [Rastreabilidade, logs e códigos de saída](#11-rastreabilidade-logs-e-códigos-de-saída)
12. [Estrutura do repositório](#12-estrutura-do-repositório)
13. [Testes](#13-testes)
14. [Segurança e LGPD](#14-segurança-e-lgpd)
15. [Solução de problemas](#15-solução-de-problemas)
16. [Histórico de versões](#16-histórico-de-versões)
17. [Responsáveis e suporte](#17-responsáveis-e-suporte)

---

## 1. Visão geral

O **Sentinela_Sults** trata de ponta a ponta os chamados **"Solicitação de inativação de Usuário"** abertos no
SULTS da Óticas Diniz. Ele encontra o chamado, assume, lê o CPF do colaborador, inativa a pessoa no SULTS,
**confere o resultado** e só então registra a resposta e encerra o chamado. Também **abre os chamados
"Solicitação de Criação de Usuário"** a partir dos pedidos da planilha de controle.

Tudo fica em **uma única pasta** (`C:\Agentes\Sentinela_Sults`, que é também a cópia deste repositório), com um
ambiente Python único (`.venv`) e dois componentes que trabalham juntos:

| Componente | Pasta | Tecnologia | Papel |
|---|---|---|---|
| **Robô de inativação** | [`robo/`](robo/) | Python · Playwright (Edge) · API v2 do SULTS | Executa o processo no SULTS: assume, inativa, confere e encerra |
| **Painel de Automação SULTS** | [`painel/`](painel/) | Python · Streamlit | Interface da equipe: mostra os pedidos, roda o robô e mostra o resultado com o próximo passo |

> **Em uma frase:** a equipe abre o painel, confere os pedidos aguardando, escolhe **Teste** ou **Produção** e
> clica em **Atender**. O robô faz o resto e devolve o resultado de cada chamado.

---

## 2. Benefícios

| Antes (manual) | Com o Sentinela_Sults |
|---|---|
| Abrir chamado por chamado, copiar o CPF, navegar até Colaboradores, inativar e voltar para responder | Um clique no painel atende todos os pedidos em sequência |
| Risco de inativar a pessoa errada por erro de digitação | CPF validado, nome conferido com o cadastro e confirmação pelo botão verde **"Ativar Pessoa"** |
| Sem registro padronizado do que foi feito | Rastreabilidade em CSV: chamado, CPF, início, fim, tentativas e resultado |
| Chamados com dados errados ficam parados | Devolução ao solicitante com mensagem pronta, com um clique |
| Visão dispersa da fila | Página **Chamados na SULTS** com os chamados por assunto e situação |

---

## 3. Arquitetura

```mermaid
flowchart LR
    subgraph Equipe["Equipe de TI"]
        U["Operador"]
    end

    subgraph Painel["painel/ · Streamlit"]
        P1["Inativação de usuário<br/>Teste · Produção"]
        P2["Chamados na SULTS<br/>somente leitura"]
        P3["Histórico e<br/>chamados encerrados"]
    end

    subgraph Robo["robo/ · Python"]
        R1["agente_inativacao_sults.py<br/>passos 1 a 32"]
        R2["sults_api.py<br/>cliente da API v2"]
        R3[("historico/<br/>rastreabilidade.csv")]
    end

    subgraph SULTS["SULTS · Óticas Diniz"]
        S1["Tela web<br/>Chamados · Colaboradores"]
        S2["API v2<br/>chamados e interações"]
    end

    U --> Painel
    P1 -- "processo separado<br/>trava de execução única" --> R1
    P2 --> R2
    R1 --> R2
    R1 -- "Microsoft Edge<br/>(Playwright)" --> S1
    R2 -- "HTTPS + token" --> S2
    R1 --> R3
    P3 --> R3
```

**Por que híbrido (API + navegador)?** A API v2 do SULTS permite **buscar, ler e encerrar** chamados, mas não tem
endpoints para **assumir** o chamado nem para **inativar** a pessoa. Essas duas ações são feitas pela tela, no
Microsoft Edge, e a API confere cada uma delas.

| Ação | Por onde | Conferência |
|---|---|---|
| Buscar os pedidos de inativação | API | — |
| Assumir o chamado da Fila | Tela | API confirma o responsável (até 5 tentativas) |
| Ler o CPF do colaborador | API (timeline); tela como alternativa | Dígitos verificadores |
| Inativar a pessoa | Tela | Botão verde **"Ativar Pessoa"** na tela |
| Responder e encerrar o chamado | API | Só com a garantia da inativação |

---

## 4. Fluxo de inativação

```mermaid
flowchart TD
    A([Início]) --> B["Buscar pedidos de inativação<br/>(API)"]
    B --> C{"Há pedidos?"}
    C -- não --> Z([Fim: nada a fazer])
    C -- sim --> D{"Chamado já está<br/>com o robô?"}
    D -- "não (Fila)" --> E["Assumir na tela"]
    E --> E2{"API confirma<br/>o responsável?"}
    E2 -- não --> PARADA
    E2 -- sim --> F
    D -- "sim (Recebido)" --> F["Ler o CPF do colaborador"]
    F --> G{"CPF válido e único?"}
    G -- não --> CORR["Parada: pedir correção<br/>ao solicitante"]
    G -- sim --> H["Registrar rastreabilidade<br/>(antes de alterar)"]
    H --> I["Abrir Colaboradores<br/>e verificar o CPF"]
    I --> J{"CPF cadastrado e<br/>nome confere?"}
    J -- não --> PARADA["Parada de segurança<br/>(ninguém é inativado)"]
    J -- sim --> K{"Modo"}
    K -- Teste --> T["Clica em 'Não'<br/>Teste OK"]
    K -- Produção --> L["Inativar Pessoa → Sim"]
    L --> M{"Botão verde<br/>'Ativar Pessoa'?"}
    M -- "não: nova tentativa (até 3x)" --> I
    M -- sim --> N["Responder e encerrar o chamado<br/>(API)"]
    N --> O([Fim: inativado e encerrado])

    classDef ok fill:#E7F5EC,stroke:#2EAD33,color:#1C1C21
    classDef stop fill:#FDECEF,stroke:#B7002B,color:#1C1C21
    classDef test fill:#EAF1FB,stroke:#3B6FB6,color:#1C1C21
    class O ok
    class PARADA,CORR stop
    class T test
```

### Interação entre painel, robô e SULTS

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operador
    participant P as Painel
    participant R as Robô
    participant API as SULTS API v2
    participant Web as SULTS (tela)

    Op->>P: Abre "Inativação de usuário"
    P->>API: Lista pedidos aguardando (somente leitura)
    API-->>P: Chamados, CPF e situação
    P-->>Op: Pedidos com pré-checagem
    Op->>P: Atender (Teste ou Produção)
    P->>R: Inicia o robô (trava de execução única)
    loop Para cada pedido
        R->>Web: Assumir (se estiver na Fila)
        R->>API: Confirma o responsável
        R->>Web: Verificar CPF, conferir nome, inativar
        Web-->>R: Botão verde "Ativar Pessoa"
        R->>API: Resposta ao solicitante e encerramento
        R-->>P: Resultado do chamado
    end
    P-->>Op: Resultado e próximo passo de cada chamado
```

### Situação do chamado ao longo do processo

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Fila: aberto pela loja
    Fila --> Recebido: robô assume
    Recebido --> Resolvido: inativado com garantia
    Resolvido --> Concluído: opção "Resolver e concluir"
    Recebido --> AguardandoSolicitante: dados errados (pedir correção)
    AguardandoSolicitante --> Recebido: solicitante corrige
    Recebido --> Recebido: parada de segurança (tratar manualmente)
    Concluído --> [*]
```

---

## 5. Telas do painel

### Inativação de usuário

Situação do robô, **Modo de execução** (Teste/Produção), pedidos aguardando com pré-checagem e o cartão
**Atender** com três escolhas: **De onde**, **Quantos** e **Depois de inativar**. A linha de resumo mostra o que vai
acontecer antes do clique.

![Painel · Inativação de usuário](docs/imagens/painel_inativacao.png)

### Chamados na SULTS

Leitura dos chamados abertos pela API (nada é alterado), classificados em **Não assumidos**, **Recebidos** e
**Com outro responsável**, e por assunto.

![Painel · Chamados na SULTS](docs/imagens/painel_chamados.png)

### Central

Visão geral dos pedidos de acesso, alertas da planilha de controle e últimas ações.

![Painel · Central](docs/imagens/painel_central.png)

> As imagens foram recortadas para não exibir dados pessoais.

---

## 6. Requisitos

| Item | Versão / observação |
|---|---|
| Windows | 10 ou 11 |
| Python | 3.10 ou superior |
| Microsoft Edge | Já instalado no Windows (o robô não baixa outro navegador) |
| Usuário SULTS do robô | Com acesso a Chamados e a Unidades › Colaboradores |
| Token da API v2 do SULTS | Gerado em *Segurança › API › Gestão de Tokens v2* (opcional, mas recomendado) |
| Planilha de controle | `Controle_Acesso_SULTS.xlsx` no SharePoint da TI (usada pelo painel) |

---

## 7. Instalação

```powershell
cd C:\Agentes
git clone https://github.com/Carlos566487/Sentinela_Sults.git
cd Sentinela_Sults
.\instalar.bat                  # cria o .venv único e instala robô + painel (versões fixas)
notepad robo\.env               # preencha conforme a seção 8 (criado a partir do .env.example)
```

| Atalho (raiz) | O que faz |
|---|---|
| `instalar.bat` | Cria/atualiza o ambiente Python único (`.venv`) com as dependências do robô e do painel |
| `iniciar_painel.bat` | Abre o painel em **http://localhost:8501** |
| `executar_robo.bat` | Roda o robô sozinho, sem o painel (um chamado por execução; útil no Agendador de Tarefas) |

Informe seu nome em **Operador**, na barra lateral do painel, antes de executar ações.

> As versões das bibliotecas são fixas em `robo/requirements.txt` e `painel/requirements.txt` (validadas em
> produção). Atualize-as só depois de rodar os testes (seção 13): o pandas 3.1, por exemplo, quebra a leitura da
> planilha.

---

## 8. Configuração

Toda a configuração do robô fica no arquivo **`robo/.env`** (nunca vai para o Git). Modelo completo em
[`robo/.env.example`](robo/.env.example).

```ini
# Acesso à tela
SULTS_URL=https://oticasdiniz.sults.com.br/
SULTS_USUARIO=seu.usuario
SULTS_SENHA=sua_senha

# API v2 (modo híbrido)
USAR_API=true
SULTS_API_TOKEN=                 # nunca aparece em log, print ou exceção
SULTS_API_USUARIO_ID=            # id do usuário do robô  -> ferramentas/descobrir_ids.py
SULTS_CATEGORIA_INATIVACAO_ID=   # id do assunto          -> ferramentas/descobrir_ids.py

# Comportamento
MODO_TESTE=false                 # o painel define por execução (Teste/Produção)
CONFERIR_NOME=true
MAX_TENTATIVAS=3
MAX_VOLTAS=20
FECHAR_CHAMADO=resolver          # nao | resolver | concluir
MENSAGEM_ENCERRAMENTO=Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS.
```

Variáveis do painel (opcionais):

| Variável | Padrão | Uso |
|---|---|---|
| `SULTS_AGENTE_INATIVACAO_DIR` | `robo/` (ao lado de `painel/`) | Pasta do robô |
| `SULTS_PYTHON` | `.venv\Scripts\python.exe` (raiz) | Python usado para rodar o robô |
| `SULTS_CONTROLE_ACESSO` | SharePoint da TI › `Controle_Acesso_SULTS.xlsx` | Planilha de pedidos de acesso |
| `SULTS_BASE_DIR` | `painel/dados/base_sults` | Exportações "Pessoas" do SULTS |
| `SULTS_ROBO_TEMPO_MAXIMO_MIN` | `40` | Tempo máximo de uma execução do robô |

O nome, o componente e a versão exibidos no painel ficam em [`painel/config.py`](painel/config.py)
(`NOME_PROJETO`, `NOME_COMPONENTE`, `VERSAO`).

---

## 9. Como usar

### Rotina recomendada

```mermaid
flowchart LR
    A["1 · Abrir o painel<br/>e informar o Operador"] --> B["2 · Conferir<br/>Pedidos aguardando"]
    B --> C["3 · Rodar em Teste<br/>'Só o próximo'"]
    C --> D{"Teste OK?"}
    D -- sim --> E["4 · Rodar em Produção<br/>'Todos'"]
    D -- não --> F["Seguir o 'Próximo passo'<br/>indicado no resultado"]
    E --> G["5 · Tratar as paradas<br/>ou pedir correção"]
```

### Cartão "Atender"

| Escolha | Opções | Quando usar |
|---|---|---|
| **1 · De onde** | Só Recebido · Recebido + Fila | *Recebido + Fila* para atender também os chamados ainda sem responsável (o robô assume) |
| **2 · Quantos** | Só o próximo · Todos | *Só o próximo* para conferir um caso antes de rodar o resto |
| **3 · Depois de inativar** | Deixar aberto · Resolver · Resolver e concluir | Define o que acontece com o chamado depois da inativação confirmada |

### Modos de execução

| Modo | O que acontece | Chamado |
|---|---|---|
| **Teste** (padrão) | O robô faz todo o caminho e clica em **Não** na confirmação. Ninguém é inativado e nenhuma mensagem é enviada | Não é encerrado. Os chamados da Fila **são assumidos** |
| **Produção** | Inativação real, após marcar a confirmação | Respondido e encerrado conforme a escolha 3 |

### Resultados possíveis

| Resultado | Significado | Próximo passo |
|---|---|---|
| ✅ Inativado e encerrado | Pessoa inativada com garantia; chamado respondido | Nenhum |
| 🧪 Teste OK | Caminho completo validado; ninguém foi inativado | Rodar em **Produção** |
| ✏️ Precisa de correção | CPF inválido, ausente ou duplicado; nome divergente | **Pedir correção ao solicitante** |
| ⛔ Parada de segurança | CPF não cadastrado ou responsável não confirmado | Tratar o chamado manualmente |
| ⚠️ Inativado, chamado não encerrado | A API falhou ao encerrar | Encerrar manualmente na SULTS |

### Pelo terminal (sem o painel)

```powershell
.\executar_robo.bat
# ou: cd robo ; ..\.venv\Scripts\python agente_inativacao_sults.py
```

---

## 10. Travas de segurança

O robô **para sem inativar ninguém** quando:

| Situação | Por quê |
|---|---|
| CPF ausente, duplicado ou com dígitos verificadores inválidos | Evita inativar a pessoa errada |
| CPF não cadastrado no SULTS | O robô nunca cria cadastro novo |
| Nome do chamado diferente do cadastro (`CONFERIR_NOME=true`) | Pode ser erro de digitação no chamado |
| A API não confirma o robô como responsável depois de "Assumir" | Não age sobre chamado que não ficou com ele |
| Botão "Assumir" não encontrado | Salva o HTML da tela para diagnóstico |

Outras garantias:

- **"Ativar Pessoa" × "Inativar Pessoa":** o texto do botão precisa ser exato.
- **Encerramento só com garantia:** o chamado só é respondido e encerrado depois de o botão verde "Ativar Pessoa"
  aparecer (passo 29.1).
- **Repetição limitada:** até `MAX_TENTATIVAS` (padrão 3) tentativas de confirmação.
- **Execução única:** o painel usa uma trava (`dados/robo.lock`) para que dois operadores não rodem o robô ao mesmo
  tempo, e encerra a execução que passar de `SULTS_ROBO_TEMPO_MAXIMO_MIN`.
- **Fila não trava:** chamados que pararam antes vão para o fim da fila e não bloqueiam os demais.

---

## 11. Rastreabilidade, logs e códigos de saída

**Rastreabilidade** (`robo/historico/rastreabilidade.csv`, separado por `;`, abre no Excel). A linha é gravada
**antes** de qualquer alteração no SULTS e atualizada no final. Exemplo com dados fictícios:

```text
id_tratamento;chamado;cpf_formatado;colaborador;inicio;fim;tentativas;resultado;modo;origem_cpf;chamado_fechado
20261009-101530-2694;2694;100.200.300-88;Teste de Implantacao;09/10/2026 10:15:38;09/10/2026 10:16:02;1;inativado;api;api;resolvido
```

**Log do dia** (`robo/logs/execucao_AAAAMMDD.log`, CPF sempre mascarado). Exemplo no modo API:

```text
0º - Modo ativo: API + navegador (FECHAR_CHAMADO=resolver)
8º (API) - 2 chamado(s) de inativação: 0 já assumido(s) pelo robô, 2 na Fila
9º (API) - Chamado escolhido: #3030 (na Fila, aberto em 2026-11-18T13:50:00Z)
12º - API confirma: chamado #3030 assumido pelo robô
13º - CPF captado (origem: api): 200.***.***-94 | Colaborador: ... | CNPJ loja: 11222333000181
29.1 - Pessoa inativada com sucesso -> passo 30
30º - Interação 9812 registrada; chamado #3030 resolvido
32º - FIM - processo finalizado: pessoa inativada (FECHAR_CHAMADO=resolver)
```

**Códigos de saída** (úteis no Agendador de Tarefas):

| Código | Significado |
|---|---|
| `0` | Sucesso, nada a processar ou modo Teste |
| `1` | Erro inesperado (ver log e print) ou API indisponível |
| `2` | Usuário/senha ausentes no `.env` ou token recusado (401) |
| `3` | Parada de segurança (verificar o chamado manualmente) |
| `4` | Inativação não confirmada após `MAX_TENTATIVAS` |
| `5` | Pessoa inativada, mas a API falhou ao encerrar o chamado |

---

## 12. Estrutura do repositório

```text
C:\Agentes\Sentinela_Sults/
├── README.md                      # este documento
├── instalar.bat                   # cria o .venv único (robô + painel)
├── iniciar_painel.bat             # abre o painel (porta 8501)
├── executar_robo.bat              # roda o robô sem o painel
├── requirements.txt               # junta robo/ e painel/ (requirements-dev.txt: + pytest)
├── .venv/                         # ambiente Python único            (fora do Git)
├── docs/imagens/                  # telas usadas no README
├── robo/                          # robô
│   ├── agente_inativacao_sults.py # inativação completa (passos 1 a 32)
│   ├── abertura_chamados.py       # abertura de chamados de criação de usuário
│   ├── sults_api.py               # cliente da API v2 do SULTS
│   ├── .env / .env.example        # configuração e segredos         (.env fora do Git)
│   ├── historico/                 # rastreabilidade, encerrados, abertos (fora do Git)
│   ├── logs/  prints/             # log diário e capturas de tela  (fora do Git)
│   ├── ferramentas/descobrir_ids.py
│   ├── docs/                      # referência da API e especificação
│   ├── tests/                     # testes automatizados (57)
│   └── README.md                  # manual técnico detalhado do robô
└── painel/                        # Painel de Automação SULTS
    ├── streamlit_app.py           # entrada do painel e navegação
    ├── config.py                  # caminhos (relativos), nome e versão do projeto
    ├── app_pages/                 # páginas (Central, Criação, Inativação, Chamados...)
    ├── core/                      # integração com o robô, API, regras e marca
    ├── dados/                     # histórico, fila, base SULTS, regras de cargo (só regras no Git)
    ├── .streamlit/config.toml     # tema com a identidade visual Diniz
    ├── tests/                     # testes automatizados (7)
    └── README.md                  # manual do painel

Fora da pasta, por definição: a planilha Controle_Acesso_SULTS.xlsx (SharePoint da TI, alimentada pelo
Power Automate). O painel a lê no caminho sincronizado do OneDrive (variável SULTS_CONTROLE_ACESSO).
```

Documentação detalhada: [manual do robô](robo/README.md) · [manual do painel](painel/README.md) ·
[referência da API SULTS](robo/docs/API_SULTS.md).

---

## 13. Testes

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt   # uma vez (pytest)

# Robô (inclui testes com o Edge em modo headless)
cd robo
..\.venv\Scripts\python -m unittest discover -s tests -t .

# Painel
cd ..\painel
..\.venv\Scripts\python -m pytest -q tests
```

| Suíte | Testes | O que cobre |
|---|---|---|
| `robo/tests/test_sults_api.py` | 24 | Cliente da API, leitura do CPF, escolha do modo, encerramento e rastreabilidade |
| `robo/tests/test_revisao.py` | 13 | CPF inválido, fila que não trava, pedido de correção, shadow DOM, "Assumir" na Fila e confirmação "Sim" |
| `robo/tests/test_abertura_chamados.py` | 20 | Criação de chamado (corpo, sem repetição insegura, 429), mensagem no modelo do formulário, sem duplicar |
| `painel/tests/test_classificacao.py` | 5 | Classificação dos chamados por assunto e situação |
| `painel/tests/test_abertura_chamados.py` | 2 | Linhas enviadas ao robô e leitura dos chamados abertos |

---

## 14. Segurança e LGPD

- **Credenciais e token só no `.env`**, que está no `.gitignore`. O token **nunca** é escrito em log, print ou
  exceção.
- **Fora do repositório:** `.env`, `robo/historico/`, `robo/logs/`, `robo/prints/` e `painel/dados/` (histórico,
  fila e exportações da base SULTS), por conterem dados pessoais.
- **CPF mascarado** em logs, telas e mensagens (`100.***.***-88`). O CPF completo existe apenas na rastreabilidade
  local, para auditoria.
- **Dados de exemplo fictícios:** CPFs, nomes e CNPJs presentes em documentos e testes não pertencem a pessoas
  reais.
- **Ação mínima:** o robô só consulta a tela de cadastro e só altera a situação da pessoa (ativa/inativa).

---

## 15. Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "Requisição inválida" ao abrir o SULTS | Edge em modo oculto (`HEADLESS=true`) | Use `HEADLESS=false` |
| "Botão 'Assumir' não encontrado" | Mudança de layout da Fila | Envie o `logs/diagnostico_fila_assumir_*.html` para o suporte |
| "CPF inválido no chamado" | CPF digitado errado pelo solicitante | Use **Pedir correção ao solicitante** no painel |
| "Nome divergente" | Nome do chamado diferente do cadastro | Confira e trate manualmente |
| Código de saída 5 | Falha da API ao encerrar | Encerre o chamado manualmente na SULTS |
| "Robô trabalhando" não some | Execução anterior em andamento | Aguarde ou espere o tempo máximo; a trava é liberada sozinha |

Mais casos no [manual do robô](robo/README.md#13-solução-de-problemas).

---

## 16. Histórico de versões

```mermaid
timeline
    title Evolução do Sentinela_Sults
    1.x : Login, Chamados, Fila e Recebido
    2.x : Inativação completa (passos 12 a 29)
        : Travas de segurança e modo de teste
        : Rastreabilidade em CSV
    3.0 : Modo híbrido API + navegador
        : Encerramento do chamado pela API
    3.1 : Projeto batizado de Sentinela_Sults
    3.2 : Assumir na Fila com shadow DOM
        : Pedido de correção ao solicitante
        : Painel com modos Teste e Produção
    3.3 : Abertura de chamados de criação de usuário
        : Pasta única e ambiente Python único
```

| Versão | Destaques |
|---|---|
| **3.3** | **Abertura de chamados "Solicitação de Criação de Usuário"** pela API a partir da planilha (robô e painel), sem duplicar e sem repetição insegura. **Pasta única** `C:\Agentes\Sentinela_Sults` (robô + painel + dados), ambiente Python único, caminhos relativos, atalhos `instalar.bat` / `iniciar_painel.bat` / `executar_robo.bat` e versões de bibliotecas fixas |
| 3.2 | Correções de produção: leitura do CPF e do "Assumir" dentro dos web components do SULTS; parada imediata para CPF inválido; devolução ao solicitante; fila que não trava. Painel com modos **Teste/Produção**, cartão **Atender** em três escolhas e página **Chamados na SULTS** |
| 3.1 | Projeto batizado de **Sentinela_Sults** |
| 3.0 | Modo híbrido API + navegador; encerramento do chamado pela API; código de saída 5 |
| 2.x | Inativação completa, travas de segurança, modo de teste e rastreabilidade |
| 1.x | Navegação inicial: login, Chamados, Fila e Recebido |

Histórico completo no [manual do robô](robo/README.md#16-histórico-de-versões).

---

## 17. Responsáveis e suporte

| Papel | Área |
|---|---|
| Produto e operação | Diniz Franchising · Tecnologia da Informação |
| Sistema integrado | SULTS (Chamados e Unidades › Colaboradores) |

Para dúvidas ou falhas, abra uma *issue* neste repositório com o trecho do log (CPF já mascarado) e, se houver,
o arquivo de diagnóstico HTML. **Nunca anexe o `.env`, a rastreabilidade ou prints com dados pessoais.**

<div align="center">
<sub>Sentinela_Sults · Diniz Franchising · Uso interno</sub>
</div>
