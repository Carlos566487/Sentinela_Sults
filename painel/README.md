# Sentinela_Sults – Painel de Automação SULTS

O **Sentinela_Sults** é o projeto de automação dos chamados SULTS da Diniz Franchising (TI). Tem dois componentes:

| Componente | Onde | Papel |
|---|---|---|
| **Painel** (esta pasta) | `C:\Agentes\Sentinela_Sults\painel` | Interface web para a equipe operar e acompanhar |
| **Robô** | `C:\Agentes\Sentinela_Sults\robo` | Inativa, abre e encerra chamados na SULTS (API + navegador) |

Os dois ficam na mesma pasta do projeto (`C:\Agentes\Sentinela_Sults`) e usam o mesmo ambiente Python (`.venv` na
raiz). Versão do produto: **3.3**. O nome, o componente e a versão exibidos no painel ficam em `config.py` (`NOME_PROJETO`, `NOME_COMPONENTE`, `VERSAO`).

Painel web interno (Streamlit) para os três fluxos de chamados do SULTS:
**Criação de usuário**, **Inativação de usuário** e **Criação de acessos via planilha**.

## Como rodar

```powershell
cd C:\Agentes\Sentinela_Sults
.\instalar.bat          # uma vez: cria o .venv único (robô + painel)
.\iniciar_painel.bat    # abre o painel
```

Abre em http://localhost:8501. Informe seu nome em **Operador** (barra lateral) antes de executar ações.

## Fontes de dados

| Fonte | Onde | Uso |
|---|---|---|
| Pedidos de acesso | `TI_ARQUIVOS/Controle_Acesso_SULTS.xlsx` › aba *Respostas Forms* (tabela `tblRespostas`), gravada pelo fluxo **Forms → Controle SULTS** | Somente leitura |
| Unidades | mesma planilha › aba *Unidades* | Somente leitura |
| Base SULTS | pasta `dados/base_sults/` | Planilha geral, **atualização manual**: salve ali uma nova exportação *Pessoas* do SULTS (ou envie pela página *Fontes e regras*). Vale sempre o arquivo mais recente. |

O painel **não grava** no Controle_Acesso_SULTS.xlsx. Status, histórico e fila de inativação ficam em `dados/`:

- `status_pedidos.csv` — status por ID da resposta do Forms (Pendente, Em análise, Cadastrado, Liberado, Recusado)
- `historico.csv` — auditoria de todas as ações (CPF gravado mascarado)
- `fila_inativacao.csv` — pedidos de inativação registrados
- `regras_cargo.csv` — cargo do Forms → visão e qualificação no SULTS

Caminhos podem ser trocados pelas variáveis `SULTS_CONTROLE_ACESSO` e `SULTS_BASE_DIR`.

## Modo simulação × produção

Por padrão o painel roda em **simulação**: nenhuma ação chega ao SULTS.
Para produção, implemente os métodos de `ClienteRobo` em `core/sults.py` chamando o script de automação
existente e rode com `SULTS_MODO=producao`.

## Chamados na SULTS (visão geral)

Página **Chamados → Chamados na SULTS** (somente leitura, pela API, sem navegador): lê os chamados **abertos** e os
classifica em **Não assumidos** (sem responsável, Fila), **Recebidos** (assumidos pelo usuário do robô) e **Com outro
responsável**, e por **assunto** (Alteração de dados cadastrais, Criação de Acessos Via Planilha, Criação de Usuário,
Dataweb, Inativação de Usuário, Solicitação de Acesso – ABcomex, Suporte e Dúvidas – Plataforma Sults; o resto vai
para *Outros assuntos*). Por padrão, só o departamento Tecnologia.

Função: `core.robo_inativacao.chamados_sults(departamento="Tecnologia")` (use `None` para todos os departamentos).
A regra de classificação fica em `core/classificacao_chamados.py` (`classificar_chamados`), com testes em
`tests/test_classificacao.py` (`python -m unittest discover -s tests`).

## Abertura de chamados de criação de usuário (SULTS)

Na página **Criação de usuário**, fila *Primeiro acesso*, o cartão **Abrir chamados na SULTS** abre um chamado
**"Solicitação de Criação de Usuário"** (assunto 9, departamento Tecnologia 16) para cada pedido *Pronto para criar*
que ainda não tem chamado. Quem cria é o robô (`abertura_chamados.py`, pela API v2); o token não passa pelo painel.

1. Escolha **todos** os pedidos prontos sem chamado ou desligue a chave e selecione as linhas.
2. Escolha o **Modo**: **Teste** (mostra a prévia do chamado, nada é criado) ou **Produção** (com confirmação).
3. Clique em **Testar/Abrir N chamado(s)**. O resultado mostra cada pedido com o nº do chamado criado.

- A mensagem segue o formulário das lojas (nome, CPF, telefone, cargo, diretor, CNPJ e visão), então o chamado é lido
  pelas mesmas rotinas do robô.
- Sem duplicar: o título leva o nº do pedido (`· Forms 38`) e o robô confere o registro e a SULTS antes de criar.
- A tabela da fila ganha a coluna **Chamado SULTS** com o nº do chamado aberto.
- Direção, responsável e prazo são configurados no `.env` do robô (`CRIACAO_*`). Em `COMPANY_TO_ADMIN` (em nome da
  loja), o botão **Atualizar códigos das lojas na SULTS** aprende o código de cada unidade a partir de chamados antigos.
- Cada abertura vai para o **Histórico** do painel (ação *Abrir chamado na SULTS*).

## Robô de inativação (integrado)

A página **Inativação de usuário** usa o robô da pasta `..\robo` (variável `SULTS_AGENTE_INATIVACAO_DIR` para
mudar), em processo separado, com o `.venv` único do projeto e o `.env` do robô.

**Topo da página:** situação do robô (instalado, login, API, livre/trabalhando) e o **Modo de execução**:

| Modo | O que acontece |
|---|---|
| Teste (padrão) | O robô faz todo o caminho e clica em **Não** na confirmação. Ninguém é inativado e nenhuma mensagem é enviada (pedidos da Fila ainda são *assumidos*) |
| Produção | Inativação real, com confirmação |

**Aba Atender chamados (uso diário):**
1. *Pedidos aguardando*: consulta pela API (sem abrir o navegador, ~2 s) os pedidos de inativação abertos, com
   o robô ou na Fila, com CPF, colaborador, loja e uma **pré-checagem** (CPF inválido, fora da base, nome diferente,
   parou antes).
2. *Atender*: três escolhas lado a lado, com a contagem de pedidos em cada opção:
   **1 · De onde** (Só Recebido / Recebido + Fila), **2 · Quantos** (Só o próximo / Todos) e
   **3 · Depois de inativar** (Deixar aberto / Resolver / Resolver e concluir; padrão vem do `.env` do robô).
   Uma linha de resumo mostra o que vai acontecer antes do clique. O andamento aparece em frases simples.
3. *Resultado*: cada chamado com o resultado e o **próximo passo**; registro técnico num expansor.
4. *Pedir correção ao solicitante*: para CPF inválido, não cadastrado, ausente ou nome divergente, devolve o
   chamado como *Aguardando solicitante* com uma mensagem editável (só em *Produção*).

**Aba Conferência manual:** CPFs registrados à mão, cruzados com a base SULTS, enviados aos passos 15 a 29 do robô
(`core/runner_inativacao.py`). A *Demonstração* não vai à SULTS; pedidos `EXEMPLO-*` nunca vão ao robô.

**Aba Histórico e pendências:** chamados cujo último atendimento não terminou bem (só os ainda abertos na SULTS,
quando a API está ligada) e a rastreabilidade completa do robô. Em *Ferramentas avançadas*: o robô original
(1 chamado por execução) e, sem API, a consulta pela tela.

**Como o painel acessa a SULTS:**
- `core/runner_api.py`: consulta e devolução ao solicitante pela API, sem navegador.
- `core/runner_assumidos.py`: com a API, lista os pedidos pela API e abre cada chamado pelo endereço. Sem a API,
  lê a lista *Recebido* na tela, inclusive dentro dos web components (shadow DOM) da SULTS. Os pedidos que
  pararam antes vão para o fim da fila.
- **Uma execução por vez:** a trava fica em `dados/robo.lock` e é liberada sozinha se o processo terminar.
- **Tempo máximo:** depois de 40 min (`SULTS_ROBO_TEMPO_MAXIMO_MIN`), o robô e o Edge são encerrados.
- Se a página do painel for fechada no meio, o robô termina o que estava fazendo. A rastreabilidade oficial fica
  no `historico/` do robô.
- O painel força `MANTER_NAVEGADOR_ABERTO=false` e define `MODO_TESTE` e `FECHAR_CHAMADO` conforme a tela,
  sobrepondo o `.env`. O token da API nunca passa pelo painel.

## Estrutura

```
streamlit_app.py        navegação e barra lateral
config.py               caminhos, status, motivos
core/fontes.py          leitura das planilhas (com cache por data de modificação)
core/regras.py          cruzamentos: CPF/CNPJ, Unidades, Base SULTS, situação de cada pedido
core/validacao.py       CPF, CNPJ, telefone, nome, sugestão de login
core/armazenamento.py   CSVs do painel
core/sults.py           cliente simulado e ponto de encaixe do robô
core/robo_inativacao.py integração com o robô (trava, tempo máximo, linguagem do operador)
core/abertura_chamados.py abertura de chamados de criação de usuário (via robô/API)
core/runner_*.py        executores que rodam com o Python do robô (API, chamados, CPFs conferidos)
app_pages/              Central, Criação, Inativação, Planilha, Histórico, Fontes e regras
```

## Regra de login

Segue o padrão observado na base SULTS: `primeiro.ultimo`; se já existir, `primeiro_penultimo.ultimo`,
depois `primeiro.segundo.ultimo`, depois `primeiro.ultimo2`. Partículas (de, da, do, dos, das, e) são ignoradas.
E-mail corporativo = `login@franquias.oticasdiniz.com.br`.
