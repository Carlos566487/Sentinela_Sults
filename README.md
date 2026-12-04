<div align="center">

<img src="painel/assets/logo_diniz_franchising.png" alt="Diniz Franchising" height="72">

# Sentinela_Sults

**Automação do ciclo de usuários do SULTS (cadastro, criação por chamado, inativação e e-mail corporativo): robô RPA + painel web de operação**

![Versão](https://img.shields.io/badge/versão-3.14-B7002B)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Microsoft%20Edge-2EAD33?logo=playwright&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-painel-FF4B4B?logo=streamlit&logoColor=white)
![API](https://img.shields.io/badge/SULTS-API%20v2-1C1C21)
![Testes](https://img.shields.io/badge/testes-244%20passando-2EAD33)
![LGPD](https://img.shields.io/badge/LGPD-dados%20fora%20do%20Git-1C1C21)

Diniz Franchising · Tecnologia da Informação

</div>

---

## Sumário

1. [Visão geral](#1-visão-geral)
2. [Principais funções](#2-principais-funções)
3. [Benefícios](#3-benefícios)
4. [Arquitetura](#4-arquitetura)
5. [Fluxo de inativação](#5-fluxo-de-inativação)
6. [Fluxo de cadastro de colaboradores](#6-fluxo-de-cadastro-de-colaboradores)
7. [Telas do painel](#7-telas-do-painel)
8. [Requisitos](#8-requisitos)
9. [Instalação](#9-instalação)
10. [Configuração](#10-configuração)
11. [Como usar](#11-como-usar)
12. [Travas de segurança](#12-travas-de-segurança)
13. [Rastreabilidade, logs e códigos de saída](#13-rastreabilidade-logs-e-códigos-de-saída)
14. [Estrutura do repositório](#14-estrutura-do-repositório)
15. [Testes](#15-testes)
16. [Segurança e LGPD](#16-segurança-e-lgpd)
17. [Solução de problemas](#17-solução-de-problemas)
18. [Histórico de versões](#18-histórico-de-versões)
19. [Responsáveis e suporte](#19-responsáveis-e-suporte)

---

## 1. Visão geral

O **Sentinela_Sults** automatiza o ciclo de usuários do SULTS da Óticas Diniz, da entrada à saída do colaborador:

- **Inativação:** trata de ponta a ponta os chamados **"Solicitação de inativação de Usuário"**. Encontra o
  chamado, assume, lê o CPF do colaborador, inativa a pessoa no SULTS, **confere o resultado** e só então registra
  a resposta e encerra o chamado. Opcionalmente inativa **só pelo CPF**, trata também os chamados
  **"Aguardando solicitante"** (com o CPF corrigido lido da resposta do solicitante) e **inativa (suspende) ou
  exclui o e-mail corporativo** do colaborador no cPanel. Cada inativação fica registrada na **planilha definitiva
  de inativações**.
- **Criação de usuário por chamado:** atende os chamados **"Solicitação de Criação de Usuário"** abertos pelas lojas.
  Lê o formulário, confere o CPF na Base SULTS e decide o caminho: cadastra o colaborador novo, ou reativa e
  redefine a senha de quem já tem cadastro, sempre com a **mesma senha** na SULTS e no e-mail corporativo, e
  responde ao solicitante com a mensagem de boas-vindas no padrão da Diniz.
- **Cadastro:** recebe os pedidos de novos colaboradores (Forms e planilhas enviadas pelos diretores em chamado),
  confere os dados, **cadastra a pessoa e o login na SULTS** (pela API ou pela tela, como a equipe faria à mão),
  cria o **e-mail corporativo no cPanel**, abre e conclui os chamados **"Solicitação de Criação de Usuário"** e
  registra tudo na planilha de cadastros.

Tudo fica em **uma única pasta** (`C:\Agentes\Sentinela_Sults`, que é também a cópia deste repositório), com um
ambiente Python único (`.venv`) e dois componentes que trabalham juntos:

| Componente | Pasta | Tecnologia | Papel |
|---|---|---|---|
| **Robô** | [`robo/`](robo/) | Python · Playwright (Edge) · API v2 do SULTS · API do cPanel | Executa os processos no SULTS: inativa e encerra chamados; cadastra pessoas e logins; cria e-mails; abre e conclui chamados de criação |
| **Painel de Automação SULTS** | [`painel/`](painel/) | Python · Streamlit | Interface da equipe: mostra os pedidos, roda o robô e mostra o resultado com o próximo passo |

> **Em uma frase:** a equipe abre o painel, confere os pedidos, escolhe **Teste** ou **Produção** e clica em
> **Atender** (inativação e criação por chamado) ou **Cadastrar** (cadastro por planilha). O robô faz o resto e
> devolve o resultado de cada pedido.

---

## 2. Principais funções

| Função | O que entrega |
|---|---|
| **Inativação de usuários** | Atende os chamados de inativação de ponta a ponta: identifica o colaborador pelo CPF, inativa o acesso na SULTS, confirma o resultado na tela e encerra o chamado com a resposta padrão. |
| **E-mail do colaborador desligado** | Inativa (suspende) ou exclui a caixa de e-mail corporativo no cPanel logo após a inativação confirmada, com conferência do CPF. |
| **Criação de usuário por chamado** | Lê os pedidos das lojas, confere o CPF na Base SULTS e cadastra o colaborador novo ou reativa e redefine a senha de quem já possui cadastro. |
| **Cadastro por planilha** | Recebe pedidos do Forms e planilhas dos diretores, valida os dados e cadastra pessoa, vínculo com a loja, cargo, visão e login na SULTS. |
| **E-mail corporativo** | Cria a caixa no cPanel ou redefine a senha, sempre com a mesma senha provisória do acesso à SULTS. |
| **Comunicação com o solicitante** | Responde no chamado com a mensagem de boas-vindas no padrão da Diniz, pronta também para envio por WhatsApp, e devolve ao solicitante os pedidos com dados inválidos. |
| **Base SULTS atualizada** | Extrai pela API a base de colaboradores e diretores ativos, ou recebe a exportação manual, para conferir cada pedido. |
| **Visão da fila** | Mostra os chamados abertos por assunto e situação, sem alterar nada na SULTS. |
| **Rastreabilidade e controle** | Registra cada ação em histórico, log diário e planilhas definitivas de cadastros e de inativações. |
| **Operação segura** | Modo Teste sem efeito real, travas de conferência em cada etapa, credenciais apenas no `.env` e senhas fora de logs. |

---

## 3. Benefícios

| Antes (manual) | Com o Sentinela_Sults |
|---|---|
| Abrir chamado por chamado, copiar o CPF, navegar até Colaboradores, inativar e voltar para responder | Um clique no painel atende todos os pedidos em sequência |
| Risco de inativar a pessoa errada por erro de digitação | CPF validado, nome conferido com o cadastro e confirmação pelo botão verde **"Ativar Pessoa"** |
| Sem registro padronizado do que foi feito | Rastreabilidade em CSV: chamado, CPF, início, fim, tentativas e resultado |
| Chamados com dados errados ficam parados | Devolução ao solicitante com mensagem pronta, com um clique |
| Visão dispersa da fila | Página **Chamados na SULTS** com os chamados por assunto e situação |
| Cadastro manual tela a tela, com risco de esquecer o login, o e-mail ou o chamado | O robô cria pessoa, vínculo com a loja, cargo, visão e login; o painel cria o e-mail e conclui os chamados |
| Caixa de e-mail do ex-colaborador esquecida no servidor | Exclusão da caixa no cPanel logo depois da inativação confirmada, conferida pelo CPF |
| Sem um registro único das inativações | **Planilha definitiva**: chamado, datas, colaborador e solicitante de cada inativação |
| Pedido de criação de usuário tratado à mão: conferir o CPF, cadastrar ou trocar a senha, criar o e-mail e redigir a resposta | O robô decide o caminho pelo CPF, executa tudo com a mesma senha e responde com a mensagem padrão da Diniz |
| Base de colaboradores desatualizada | Extração da Base SULTS pela API em um clique |
| Mesma pessoa pedida duas vezes gera dois logins e duas caixas de e-mail | CPF já recebido em outro pedido **bloqueia** o recebimento da planilha |
| Pedido marcado como concluído sem a pessoa existir na SULTS | **Concluir** só libera quem o robô já criou na SULTS |

---

## 4. Arquitetura

```mermaid
flowchart LR
    subgraph Equipe["Equipe de TI"]
        U["Operador"]
    end

    subgraph Painel["painel/ · Streamlit"]
        P1["Inativação de usuário<br/>Teste · Produção"]
        P2["Chamados na SULTS<br/>somente leitura"]
        P3["Histórico e<br/>chamados encerrados"]
        P4["Cadastro de colaboradores<br/>fila · planilhas · e-mails"]
        P5["Criação de usuário<br/>chamados das lojas"]
    end

    subgraph Robo["robo/ · Python"]
        R1["agente_inativacao_sults.py<br/>passos 1 a 32"]
        R2["sults_api.py<br/>cliente da API v2"]
        R3[("historico/<br/>rastreabilidade.csv")]
        R4["cadastro_tela.py<br/>cadastro_colaboradores.py"]
        R5["abertura_chamados.py<br/>cpanel_api.py"]
        R6["criacao_usuario.py<br/>mensagem_acesso.py · base_sults.py"]
    end

    subgraph SULTS["SULTS · Óticas Diniz"]
        S1["Tela web<br/>Chamados · Colaboradores"]
        S2["API v2<br/>chamados e interações"]
    end

    CP["cPanel<br/>e-mail corporativo"]

    U --> Painel
    P1 -- "processo separado<br/>trava de execução única" --> R1
    P2 --> R2
    R1 --> R2
    R1 -- "Microsoft Edge<br/>(Playwright)" --> S1
    R2 -- "HTTPS + token" --> S2
    R1 --> R3
    P3 --> R3
    P4 -- "processo separado" --> R4
    P4 --> R5
    R4 -- "Microsoft Edge<br/>(Nova Pessoa)" --> S1
    R4 --> R2
    R5 --> R2
    R5 -- "HTTPS + token" --> CP
    P5 -- "processo separado" --> R6
    R6 -- "Microsoft Edge<br/>(pessoa e senha)" --> S1
    R6 --> R2
    R6 --> R5
```

**Por que híbrido (API + navegador)?** A API v2 do SULTS permite **buscar, ler e encerrar** chamados, mas não tem
endpoints para **assumir** o chamado nem para **inativar** a pessoa. Essas duas ações são feitas pela tela, no
Microsoft Edge, e a API confere cada uma delas.

| Ação | Por onde | Conferência |
|---|---|---|
| Buscar os pedidos de inativação | API | — |
| Assumir o chamado da Fila | Tela | API confirma o responsável (até 5 tentativas) |
| Ler o CPF do colaborador | API (timeline: formulário e respostas do solicitante); tela como alternativa | Dígitos verificadores |
| Inativar a pessoa | Tela | Botão verde **"Ativar Pessoa"** na tela |
| Responder e encerrar o chamado | API | Só com a garantia da inativação |
| Inativar ou excluir o e-mail do colaborador (opcional) | API do cPanel (e-mail lido na página da pessoa) | CPF da página = CPF do chamado; caixa fica suspensa ou some |
| Registrar na planilha de inativações | Arquivo local (`robo/historico/`) | Uma linha por pessoa inativada em Produção |
| Cadastrar pessoa e login | Tela (Nova Pessoa) ou API (módulo Empresas) | Id da pessoa no endereço salvo |
| Criar o e-mail corporativo | API do cPanel | Sem duplicar caixa nem usar login de outra pessoa |
| Abrir e concluir chamados de criação | API | Sem duplicar (busca por título antes de abrir) |
| Ler os chamados de criação das lojas | API (formulário e respostas do solicitante) | CPF, CNPJ, nome e telefone validados |
| Reativar a pessoa e definir a nova senha | Tela (Editar pessoa já existente) | Botão *Inativar Pessoa* após reativar; quadro de senha fechado após salvar |
| Nova senha do e-mail corporativo | API do cPanel (`passwd_pop`) | Mesma senha da SULTS |
| Extrair a Base SULTS | API v1 (somente leitura) | Uma linha por pessoa e loja |

---

## 5. Fluxo de inativação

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
    D -- "sim (Recebido)" --> F["Ler o CPF do colaborador<br/>(resposta do solicitante vale<br/>sobre o formulário)"]
    F --> G{"CPF válido e único?"}
    G -- não --> CORR["Parada: pedir correção<br/>ao solicitante"]
    G -- sim --> H["Registrar rastreabilidade<br/>(antes de alterar)"]
    H --> I["Abrir Colaboradores<br/>e verificar o CPF"]
    I --> J{"CPF cadastrado e nome confere?<br/>(nome só com 'Conferir o nome' ligado)"}
    J -- não --> PARADA["Parada de segurança<br/>(ninguém é inativado)"]
    J -- sim --> K{"Modo"}
    K -- Teste --> T["Clica em 'Não'<br/>Teste OK"]
    K -- Produção --> L["Inativar Pessoa → Sim"]
    L --> M{"Botão verde<br/>'Ativar Pessoa'?"}
    M -- "não: nova tentativa (até 3x)" --> I
    M -- sim --> EM["Inativar ou excluir o e-mail no cPanel (opcional)<br/>+ linha na planilha de inativações"]
    EM --> N["Responder e encerrar o chamado<br/>(API)"]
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

### Opções da inativação (v3.10 e v3.11)

| Chave no painel | Padrão (`robo/.env`) | Efeito |
|---|---|---|
| **Conferir o nome do colaborador** | `CONFERIR_NOME=true` | Ligada: o robô compara o nome do chamado com o nome que a SULTS mostra para o CPF e para se forem diferentes. **Desligada: inativa só pelo CPF** (o histórico anota "só pelo CPF (nome não conferido)") |
| **E-mail do colaborador no cPanel** (v3.13): Manter, Inativar ou Excluir | `EMAIL_INATIVACAO=nao` | Depois da inativação confirmada: **Inativar** suspende a caixa `@franquias` (acesso, recebimento e envio), sem apagar nada e com volta pelo cPanel; **Excluir** apaga a caixa **com as mensagens**, sem volta (ver abaixo) |
| **Incluir chamados "Aguardando solicitante"** | `INCLUIR_AGUARDANDO_SOLICITANTE=false` | Ligada (só com a API): a lista e o robô também tratam os chamados devolvidos ao solicitante. A tabela mostra a coluna **Status** |

A escolha vale só para aquela execução: o painel a passa ao robô como variável de ambiente e o `.env` não é
alterado.

**CPF corrigido na resposta do solicitante.** Quando o chamado é devolvido para correção, o solicitante responde
em texto livre. O robô passa a ler o CPF dessas respostas (públicas, depois do formulário, de quem não é o robô) e
o CPF válido **mais recente** vale sobre o do formulário. Dois CPFs diferentes na mesma resposta = parada para
conferência. Na pré-checagem do painel:

| Pré-checagem | Significado |
|---|---|
| ✅ Pronto (CPF da resposta do solicitante) | A correção foi encontrada na resposta |
| ⏳ Aguardando solicitante: ainda sem CPF na resposta | Ainda sem resposta com CPF; o robô usaria o CPF do formulário |

> ⚠️ Com "Conferir o nome" desligado, um chamado devolvido por **nome divergente** seria inativado pelo CPF.
> Confira antes de rodar em Produção.

### Inativação ou exclusão do e-mail e planilha de inativações (v3.12 e v3.13)

**O que fazer com o e-mail.** O painel oferece três opções:

| Opção | `EMAIL_INATIVACAO` | O que acontece no cPanel |
|---|---|---|
| Manter | `nao` | Nada |
| Inativar | `suspender` | `Email/suspend_login`, `suspend_incoming` e `suspend_outgoing`: a pessoa não entra, não recebe e não envia. As mensagens ficam guardadas; dá para reativar no cPanel |
| Excluir | `excluir` | `Email/delete_pop` sem `flags=passwd`: a caixa e **todas as mensagens** são apagadas. Não há como desfazer |

**De onde vem o e-mail.** A API da SULTS não devolve o e-mail pelo CPF, então o robô o lê na **página da pessoa** que o
passo 29.1 deixa aberta (a mesma em que confere o botão verde "Ativar Pessoa"). Nada nos passos 15 a 29 mudou.

| Trava | Efeito |
|---|---|
| Só depois da garantia do 29.1 | Sem pessoa inativada, nada acontece com o e-mail |
| CPF da página = CPF do chamado | Senão: "CPF da tela diferente do chamado: nada feito" |
| E-mail do cadastro daquela pessoa, nunca deduzido do nome | Evita apagar a caixa de um homônimo |
| Só o domínio do cPanel (`@franquias…`); uma única caixa | Mais de uma: "nada feito", para conferência |
| A caixa existe antes; depois fica suspensa (acesso e recebimento) ou deixa de existir | Senão: "Erro no cPanel", com o motivo |
| Caixa já suspensa | Não suspende de novo; registra "já estava suspensa" |
| Modo **Teste** | Só informa "seria inativada" ou "seria excluída"; nada muda |

Uma falha no e-mail nunca desfaz nem interrompe a inativação: vira a situação do e-mail no resultado e na planilha.

**Planilha definitiva** (`robo/historico/Inativacoes_SULTS.xlsx`, fora do Git). Uma linha por pessoa inativada em
**Produção**, em todos os caminhos (Atender chamados, CPFs conferidos e robô original), qualquer que seja a opção do e-mail:

| Grupo | Colunas |
|---|---|
| Chamado | Chamado, Chamado aberto em, Assunto do chamado |
| Datas | Registrado em, Data da inativação, Data da ação no e-mail |
| E-mail | Ação no e-mail, Situação do e-mail, E-mail tratado, E-mails na SULTS |
| Colaborador | Colaborador, CPF, Login SULTS, CNPJ da loja |
| Solicitante | Solicitante, Id do solicitante, Unidade do solicitante (lidos pela API) |
| Execução | Modo, Operador, Id de rastreio, Observação |

Se a planilha estiver aberta no Excel, a linha vai para `Inativacoes_SULTS.pendentes.csv` e entra na próxima gravação.
No painel, a aba *Histórico e pendências* mostra as últimas linhas (CPF mascarado) e o botão para baixar a planilha.
Na v3.13 as colunas "Data da exclusão do e-mail" e "E-mail excluído" passaram a se chamar "Data da ação no e-mail" e
"E-mail tratado", e entrou "Ação no e-mail". Uma planilha da v3.12 é convertida sozinha na próxima gravação.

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
    AguardandoSolicitante --> Resolvido: chave "Incluir Aguardando solicitante" (CPF da resposta)
    Recebido --> Recebido: parada de segurança (tratar manualmente)
    Concluído --> [*]
```

---

## 6. Fluxo de cadastro de colaboradores

Página **Cadastro de colaboradores** do painel. Os pedidos chegam por dois caminhos e vão para uma fila única:

| Origem | Como chega | Identificação no painel |
|---|---|---|
| **Forms** | Planilha de controle (Power Automate) | Número do pedido |
| **Planilha do diretor** | Anexo de um chamado; recebida na aba *Receber planilha*, com prévia e conferência linha a linha | `CH<chamado>-L<linha>` |

```mermaid
flowchart TD
    A([Pedido recebido]) --> B["Conferência no painel<br/>CPF, nome completo, celular, e-mail,<br/>CNPJ da loja, cargo"]
    B --> B2{"CPF já recebido<br/>em outro pedido?"}
    B2 -- sim --> X["Recebimento bloqueado<br/>(evita 2º login e 2º e-mail)"]
    B2 -- não --> C["Fila de cadastro<br/>login e senha provisória sugeridos"]
    C --> D["1 · Cadastrar na SULTS<br/>(robô: tela ou API)"]
    D --> E{"Resultado"}
    E -- criado --> F["2 · Concluir<br/>e-mail no cPanel · chamado · status Cadastrado"]
    E -- "CPF já existe na SULTS" --> P["Pendência: nada é alterado<br/>(conferir a pessoa existente)"]
    E -- "dado inválido" --> Q["Corrigir o dado e rodar de novo<br/>(nada foi salvo)"]
    F --> G([Planilha de cadastros atualizada])

    classDef ok fill:#E7F5EC,stroke:#2EAD33,color:#1C1C21
    classDef stop fill:#FDECEF,stroke:#B7002B,color:#1C1C21
    class G ok
    class X,P,Q stop
```

### Cadastro pela tela (`robo/cadastro_tela.py`)

O robô faz no Microsoft Edge o mesmo caminho que a equipe faz à mão. Os passos foram mapeados a partir de uma
gravação do Playwright e dos prints da tela (que ficam fora do Git por conterem dados pessoais):

| Passo | Tela da SULTS | O que o robô faz |
|---|---|---|
| `abrir_cadastro` | + Nova Pessoa (`/pessoa/i/novo/2`) | Abre pelo endereço direto; se não abrir, vai pelo menu Unidades › Colaboradores |
| `buscar_cpf` | CPF › Verificar CPF | Pessoa nova: segue. **CPF já existente: para sem alterar nada** e informa nome e código |
| `preencher_pessoa` | Nome, Email, Celular | Digita e confere o que ficou no campo (máscaras) |
| `vincular_unidade` | Empresa › Qualificação › Cargo | Ver abaixo; qualificação padrão **Funcionário**; cargo da planilha casado com a lista da SULTS |
| `criar_login` | Visão › Usuário do Login › Senha manual | Visão padrão `CADASTRO_VISAO_PADRAO`; a senha provisória **nunca** vai para log ou print |
| `salvar` / `confirmar` | Salvar | Só em Produção; o id da pessoa sai do endereço `/pessoa/i/editar/rapido/2/<id>`. A SULTS envia login e senha ao e-mail da pessoa |

**Empresa pelo CNPJ (correção v3.9.1).** Clica em "Selecione uma empresa." › clica na caixa **Pesquisar...** ›
digita o CNPJ › clica na **lupa ao lado da caixa** › espera a lista inicial ser trocada pelo resultado › confirma
clicando na opção da loja (círculo à direita) › segue para a Qualificação. Antes da correção o robô clicava no
primeiro botão da janela, que é o **X de fechar**, e todos os cadastros paravam em "loja não encontrada". Se a
pesquisa trouxer mais de uma loja, o pedido volta como "dado inválido" com os nomes encontrados.

No modo **Teste** o robô preenche a tela inteira e **não clica em Salvar**.

### Travas do cadastro (v3.9)

| Trava | Por quê |
|---|---|
| **Concluir só depois do Cadastrar** (Teste/Produção) | O Concluir cria o e-mail, fecha o chamado e marca "Cadastrado". Sem a pessoa na SULTS, o pedido ficava marcado como feito sem existir |
| **CPF já recebido bloqueia a planilha** | O CPF que já está em outro pedido (planilha de diretor, Forms ou planilha de cadastros) impede o recebimento; o aviso mostra o chamado e a linha de origem |
| **Seleção no lote** | O diálogo "Cadastrar na SULTS" tem uma caixa por pessoa e filtro por chamado; em Produção começa sem ninguém marcado (recomendado: uma pessoa primeiro) |
| **CPF já existente na SULTS** | Volta como pendência, sem alterar o cadastro existente |
| **Dado inválido** (loja, cargo ou visão inexistente; campo recusado) | Nada é salvo; o lote continua com o próximo |

### Depois do cadastro

- **E-mail corporativo** (`robo/cpanel_api.py`): caixa `login@<domínio>` criada com a mesma senha provisória da
  SULTS, sem duplicar e sem usar o login de outra pessoa. Também há geração de e-mails avulsos.
- **Chamados:** o chamado "Solicitação de Criação de Usuário" de cada colaborador é aberto e concluído pela API;
  na planilha do diretor, o chamado dele recebe nome, login e senha provisória e é concluído no fim.
- **Planilha de cadastros** (`painel/dados/Cadastros_SULTS.xlsx`, fora do Git): login, e-mail e senha provisória
  de cada cadastro. A senha **não** vai para log nem histórico.

### Atendimento dos chamados de criação de usuário (v3.14)

Página **Criação de usuário (chamados)** e `robo/criacao_usuario.py`. A consulta lê pela API os chamados do assunto
*Solicitação de Criação de Usuário* que estão na **Fila** ou **recebidos** pelo robô e extrai do formulário: nome
completo, CPF, telefone de contato, cargo/função, diretor responsável, CNPJ da loja, a visão pedida e o número do
chamado. Se o solicitante respondeu corrigindo o CPF, vale o CPF da resposta mais recente.

| Caminho | Quando | O que acontece |
|---|---|---|
| **Novo** | CPF fora da Base SULTS | Assume o chamado (se estiver na Fila), cadastra pessoa e login **pela tela**, cria o e-mail no cPanel com a **mesma senha** e responde no chamado (resposta **pública**: usuário, e-mail e senha provisória); encerra conforme `FECHAR_CHAMADO` |
| **Já cadastrado** | CPF na Base SULTS, mesma loja | Assume, abre a pessoa (Verificar CPF > Editar pessoa já existente), se estiver **inativa** clica em **Ativar Pessoa** (print 7_G, conferido pelo botão *Inativar Pessoa*), **Alterar Senha > Definir Senha Manualmente > Salvar** (prints 7_A a 7_F), troca a senha do e-mail no cPanel ou cria a caixa, com a **mesma senha**, responde e encerra |
| **Já cadastrado (aguarda prints)** | Pessoa em **outra loja** | O robô para sem alterar nada: a troca de vínculo ainda não foi mapeada |
| **Devolver ao solicitante** | CPF, CNPJ, nome ou telefone inválido | Resposta pública pedindo a correção e situação *Aguardando solicitante* |
| **Conferir** | Visão pedida sem correspondência, CPF repetido em dois chamados, formulário não lido | Nada é feito |

Travas: a tela confere o CPF na SULTS ("Verificar CPF") antes de cadastrar, mesmo que a Base esteja desatualizada
(CPF existente volta *Já existe* e nada é alterado); a resposta só é enviada depois de a caixa ser criada; um
chamado já atendido não é repetido (`historico/criacao_atendidos.csv`, sem senha); no **Teste** a tela é
preenchida sem salvar e nada é assumido, criado ou respondido. A senha só aparece na resposta do chamado e na
planilha de cadastros, nunca em log, histórico ou resultado.

**Mensagem de encerramento (v3.14):** a página oferece **Modelo WhatsApp** (padrão *mensagem-de-fechamento-de-chamado*: boas-vindas, dados de acesso do e-mail e da Minha Diniz/SULTS, os 3 links, o app e o suporte de TI) ou **Padrão** (resumo). O modelo é texto fixo (`robo/mensagem_acesso.py`, sem IA): só nome, e-mail, login e senhas mudam, copiados exatamente como gerados; faltando um dado, a mensagem não é gerada e o robô usa a padrão. É publicado no chamado e aparece no painel num bloco com botão de copiar. O telefone do suporte fica no `.env` do robô (`MENSAGEM_TELEFONE_SUPORTE`, obrigatório); `MENSAGEM_ATENDENTE` é opcional (vazio: "Sou do time de TI da Diniz Franchising...").

**Senha provisória (v3.14):** `DF@<ano>#` + as **5** primeiras letras do primeiro nome, sem acento (Maria →
`DF@2026#maria`), igual na SULTS e no e-mail.

**Base SULTS (v3.14):** em *Fontes e regras > Base SULTS*, **Extrair agora** lê pela API v1 (`SULTS_API_TOKEN_V1`)
as pessoas ativas e grava `Base_SULTS_<data>_API.xlsx` com as abas *Pessoas* e *Diretores* (login e visão copiados
da última exportação manual, pelo CPF). O envio manual continua, agora também para o **relatório de diretores**.
Correção: o painel passou a ler só os arquivos `Base_SULTS_*.xlsx` da pasta; desde 28/11 ele usava a planilha do
Power Automate, que não tem CPF, como se fosse a base.

---

## 7. Telas do painel

### Inativação de usuário

Situação do robô, **Modo de execução** (Teste/Produção), as chaves **Conferir o nome do colaborador** e
**Incluir chamados "Aguardando solicitante"**, pedidos aguardando com pré-checagem e status, e o cartão **Atender**
com três escolhas: **De onde**, **Quantos** e **Depois de inativar**. A linha de resumo mostra o que vai acontecer
antes do clique.

![Painel · Inativação de usuário](docs/imagens/painel_inativacao.png)

### Cadastro de colaboradores

Abas **Fila** (pedidos prontos, conferência individual e em lote), **Receber planilha** (prévia da planilha do
diretor com as pendências de cada linha), **Gerar e-mails** (caixas avulsas no cPanel) e **Planilha de cadastros**.
Escolhas de execução: modo do cadastro (**Manual**, **Teste**, **Produção**) e meio (**Pela tela** ou **API**).
Ordem de trabalho: **1) Cadastrar na SULTS**, **2) Concluir**.

### Criação de usuário (chamados)

**Consultar chamados** lê os pedidos das lojas e mostra, para cada um, o caminho decidido pelo CPF: **Novos**,
**Já cadastrados** e **Devolver ao solicitante**. Escolhas de execução: **Teste** ou **Produção** e a **mensagem de
encerramento** (**Modelo WhatsApp** ou **Padrão**). Cada atendimento concluído traz a mensagem pronta para copiar.

### Fontes e regras

Base SULTS (**Extrair agora** pela API ou envio manual), relatório de diretores, fontes de dados e regras de cargo e
visão.

### Chamados na SULTS

Leitura dos chamados abertos pela API (nada é alterado), classificados em **Não assumidos**, **Recebidos** e
**Com outro responsável**, e por assunto.

![Painel · Chamados na SULTS](docs/imagens/painel_chamados.png)

### Central

Visão geral dos pedidos de acesso, alertas da planilha de controle e últimas ações.

![Painel · Central](docs/imagens/painel_central.png)

> As imagens foram recortadas para não exibir dados pessoais.

---

## 8. Requisitos

| Item | Versão / observação |
|---|---|
| Windows | 10 ou 11 |
| Python | 3.10 ou superior |
| Microsoft Edge | Já instalado no Windows (o robô não baixa outro navegador) |
| Usuário SULTS do robô | Com acesso a Chamados e a Unidades › Colaboradores |
| Token da API v2 do SULTS | Gerado em *Segurança › API › Gestão de Tokens v2* (opcional, mas recomendado) |
| Token da API v1 do SULTS | Somente leitura, para extrair a Base SULTS (`SULTS_API_TOKEN_V1`; opcional) |
| Acesso ao cPanel | Token da API do cPanel para criar, suspender, excluir e redefinir caixas de e-mail |
| Planilha de controle | `Controle_Acesso_SULTS.xlsx` no SharePoint da TI (usada pelo painel) |

---

## 9. Instalação

```powershell
cd C:\Agentes
git clone https://github.com/Carlos566487/Sentinela_Sults.git
cd Sentinela_Sults
.\instalar.bat                  # cria o .venv único e instala robô + painel (versões fixas)
notepad robo\.env               # preencha conforme a seção 10 (criado a partir do .env.example)
```

| Atalho (raiz) | O que faz |
|---|---|
| `instalar.bat` | Cria/atualiza o ambiente Python único (`.venv`) com as dependências do robô e do painel |
| `iniciar_painel.bat` | Abre o painel em **http://localhost:8501** |
| `executar_robo.bat` | Roda o robô sozinho, sem o painel (um chamado por execução; útil no Agendador de Tarefas) |

Informe seu nome em **Operador**, na barra lateral do painel, antes de executar ações.

> As versões das bibliotecas são fixas em `robo/requirements.txt` e `painel/requirements.txt` (validadas em
> produção). Atualize-as só depois de rodar os testes (seção 15): o pandas 3.1, por exemplo, quebra a leitura da
> planilha.

---

## 10. Configuração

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
CONFERIR_NOME=true               # padrão da chave "Conferir o nome" (false = inativa só pelo CPF)
INCLUIR_AGUARDANDO_SOLICITANTE=false   # padrão da chave "Incluir Aguardando solicitante"
EMAIL_INATIVACAO=nao             # nao | suspender (inativa a caixa) | excluir (apaga caixa e mensagens)
PLANILHA_INATIVACOES=historico/Inativacoes_SULTS.xlsx
MAX_TENTATIVAS=3
MAX_VOLTAS=20
FECHAR_CHAMADO=resolver          # nao | resolver | concluir
MENSAGEM_ENCERRAMENTO=Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS.

# Cadastro de colaboradores
CRIACAO_CATEGORIA_ID=9           # assunto "Solicitação de Criação de Usuário"
CRIACAO_DEPARTAMENTO_ID=16
CRIACAO_DIRECAO=COMPANY_TO_ADMIN
CADASTRO_TIPO_PADRAO=EMPLOYEE    # cadastro pela API (módulo Empresas)
CADASTRO_VISAO_PADRAO=Colaborador - Universidade Diniz   # cadastro pela tela

# E-mail corporativo (cPanel). Sem estas variáveis o cadastro segue sem criar e-mail
CPANEL_FRANQUIAS_URL=
CPANEL_FRANQUIAS_USUARIO=
CPANEL_FRANQUIAS_TOKEN=          # só no .env; nunca em log
CPANEL_FRANQUIAS_DOMINIO=
```

> O cadastro pela tela exige `HEADLESS=false`: a SULTS recusa navegador sem janela ("Requisição inválida").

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

## 11. Como usar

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

### Cadastro de colaboradores

1. Receba a planilha do diretor (aba *Receber planilha*) e corrija as pendências apontadas na prévia.
2. Na **Fila**, escolha **Produção** e **Pela tela** e clique em **Cadastrar N pela tela**.
3. No diálogo, filtre o chamado e marque **uma** pessoa; confira na SULTS e depois rode as demais.
4. Use **Concluir** por último (e-mail, chamado e status Cadastrado).

### Pelo terminal (sem o painel)

```powershell
.\executar_robo.bat
# ou: cd robo ; ..\.venv\Scripts\python agente_inativacao_sults.py
```

---

## 12. Travas de segurança

O robô **para sem inativar ninguém** quando:

| Situação | Por quê |
|---|---|
| CPF ausente, duplicado ou com dígitos verificadores inválidos | Evita inativar a pessoa errada |
| CPF não cadastrado no SULTS | O robô nunca cria cadastro novo |
| Nome do chamado diferente do cadastro (com "Conferir o nome" ligado) | Pode ser erro de digitação no chamado |
| Resposta do solicitante com dois CPFs diferentes | Não dá para saber qual é o correto |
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
- **Cadastro:** veja as [travas do cadastro](#travas-do-cadastro-v39) (Concluir só depois do Cadastrar, CPF
  repetido, seleção no lote, CPF já existente na SULTS).

---

## 13. Rastreabilidade, logs e códigos de saída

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
| `6` | Cadastro pela tela: passo ainda não mapeado (`cadastro_tela.py`) |

---

## 14. Estrutura do repositório

```text
C:\Agentes\Sentinela_Sults/
├── README.md                      # este documento
├── instalar.bat                   # cria o .venv único (robô + painel)
├── iniciar_painel.bat             # abre o painel (porta 8501)
├── executar_robo.bat              # roda o robô sem o painel
├── requirements.txt               # junta robo/ e painel/ (requirements-dev.txt: + pytest)
├── .venv/                         # ambiente Python único            (fora do Git)
├── docs/imagens/                  # telas usadas no README
├── docs/apis/                     # análises das APIs da SULTS e do cPanel
├── docs/telas/                    # prints do mapeamento da tela  (fora do Git: dados pessoais)
├── robo/                          # robô
│   ├── agente_inativacao_sults.py # inativação completa (passos 1 a 32)
│   ├── abertura_chamados.py       # chamados de criação: abrir, encerrar, concluir o do diretor, e-mails
│   ├── cadastro_tela.py           # cadastro de pessoa e login pela tela (Edge)
│   ├── cadastro_colaboradores.py  # cadastro de pessoa pela API v2 (módulo Empresas)
│   ├── cpanel_api.py              # e-mail corporativo no cPanel (criar, nova senha, suspender, excluir)
│   ├── criacao_usuario.py         # chamados "Solicitação de Criação de Usuário" (listar, atender, devolver)
│   ├── base_sults.py              # extração da Base SULTS pela API v1 (pessoas e diretores)
│   ├── mensagem_acesso.py         # mensagem de liberação de acesso (modelo WhatsApp)
│   ├── inativacao_email.py        # depois da inativação: e-mail (inativar/excluir) e planilha definitiva
│   ├── sults_api.py               # cliente da API v2 do SULTS
│   ├── .env / .env.example        # configuração e segredos         (.env fora do Git)
│   ├── historico/                 # rastreabilidade, planilha de inativações... (fora do Git)
│   ├── logs/  prints/             # log diário e capturas de tela  (fora do Git)
│   ├── ferramentas/               # descobrir_ids.py, gravar_tela_cadastro.bat (gravador do Playwright)
│   ├── mapeamento/                # gravações da tela              (fora do Git)
│   ├── docs/                      # referência da API e especificação
│   ├── tests/                     # testes automatizados (202)
│   └── README.md                  # manual técnico detalhado do robô
└── painel/                        # Painel de Automação SULTS
    ├── streamlit_app.py           # entrada do painel e navegação
    ├── config.py                  # caminhos (relativos), nome e versão do projeto
    ├── app_pages/                 # páginas (Central, Cadastro, Inativação, Chamados...)
    ├── core/                      # integração com o robô, API, regras e marca
    ├── dados/                     # histórico, fila, base SULTS, regras de cargo (só regras no Git)
    ├── .streamlit/config.toml     # tema com a identidade visual Diniz
    ├── tests/                     # testes automatizados (42)
    └── README.md                  # manual do painel

Fora da pasta, por definição: a planilha Controle_Acesso_SULTS.xlsx (SharePoint da TI, alimentada pelo
Power Automate). O painel a lê no caminho sincronizado do OneDrive (variável SULTS_CONTROLE_ACESSO).
```

Documentação detalhada: [manual do robô](robo/README.md) · [manual do painel](painel/README.md) ·
[referência da API SULTS](robo/docs/API_SULTS.md) ·
[mapeamento do cadastro pela tela](robo/docs/MAPEAMENTO_CADASTRO_TELA.md).

---

## 15. Testes

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt   # uma vez (pytest)

# Robô (inclui testes com o Edge em modo headless)
cd robo
..\.venv\Scripts\python -m pytest -q tests

# Painel
cd ..\painel
..\.venv\Scripts\python -m pytest -q tests
```

| Suíte | Testes | O que cobre |
|---|---|---|
| `robo/tests/test_sults_api.py` | 30 | Cliente da API, leitura do CPF (formulário e **resposta do solicitante**), status "Aguardando solicitante", escolha do modo, encerramento e rastreabilidade |
| `robo/tests/test_revisao.py` | 13 | CPF inválido, fila que não trava, pedido de correção, shadow DOM, "Assumir" na Fila e confirmação "Sim" |
| `robo/tests/test_abertura_chamados.py` | 26 | Criação de chamado (corpo, sem repetição insegura, 429), mensagem no modelo do formulário, sem duplicar |
| `robo/tests/test_inativacao_email.py` | 17 | Exclusão do e-mail (travas, Teste, falha incerta, `delete_pop` por POST sem `flags`), planilha definitiva (cabeçalho, acréscimo, Excel aberto) e solicitante |
| `robo/tests/test_cadastro_tela.py` | 13 | Cadastro pela tela: CPF existente, dado inválido segue para o próximo, cargo, celular, e-mail, CNPJ |
| `robo/tests/test_cadastro_colaboradores.py` | 21 | Cadastro pela API (módulo Empresas) |
| `robo/tests/test_cpanel.py` | 23 | E-mail corporativo no cPanel, sem duplicar |
| `robo/tests/test_encerramento_cadastro.py` | 20 | Encerramento do cadastro e chamado do diretor |
| `painel/tests/test_planilha_diretor.py` | 14 | Leitura e registro das planilhas dos diretores |
| `painel/tests/test_cadastro_colaboradores.py` | 6 | Dados enviados ao cadastro |
| `painel/tests/test_planilha_cadastros.py` | 5 | Planilha de cadastros |
| `painel/tests/test_classificacao.py` | 5 | Classificação dos chamados por assunto e situação |
| `painel/tests/test_cadastro_tela.py` | 2 | Tradução dos resultados do cadastro pela tela |
| `painel/tests/test_abertura_chamados.py` | 2 | Linhas enviadas ao robô e leitura dos chamados abertos |

---

## 16. Segurança e LGPD

- **Credenciais e token só no `.env`**, que está no `.gitignore`. O token **nunca** é escrito em log, print ou
  exceção.
- **Fora do repositório:** `.env`, `robo/historico/`, `robo/logs/`, `robo/prints/` e `painel/dados/` (histórico,
  fila e exportações da base SULTS), por conterem dados pessoais.
- **CPF mascarado** em logs, telas e mensagens (`100.***.***-88`). O CPF completo existe apenas na rastreabilidade
  local, para auditoria.
- **Dados de exemplo fictícios:** CPFs, nomes e CNPJs presentes em documentos e testes não pertencem a pessoas
  reais.
- **Ação mínima:** na inativação, o robô só consulta a tela de cadastro e só altera a situação da pessoa
  (ativa/inativa). No cadastro, nunca altera uma pessoa que já existe na SULTS.
- **Planilha de inativações** (`robo/historico/`, fora do Git) guarda o CPF completo para auditoria; o painel mostra
  o CPF mascarado.
- **Exclusão de e-mail** só com a chave ligada, só do domínio do cPanel e só depois de conferir o CPF da página.
- **Senha provisória** só na planilha de cadastros (fora do Git); nunca em log, print, histórico ou mensagem de erro.
- **Prints e gravações** do mapeamento da tela (`docs/telas/`, `robo/mapeamento/`) ficam fora do Git.

---

## 17. Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "Requisição inválida" ao abrir o SULTS | Edge em modo oculto (`HEADLESS=true`) | Use `HEADLESS=false` |
| "Botão 'Assumir' não encontrado" | Mudança de layout da Fila | Envie o `logs/diagnostico_fila_assumir_*.html` para o suporte |
| "CPF inválido no chamado" | CPF digitado errado pelo solicitante | Use **Pedir correção ao solicitante** no painel |
| "Nome divergente" | Nome do chamado diferente do cadastro | Confira e trate manualmente |
| Código de saída 5 | Falha da API ao encerrar | Encerre o chamado manualmente na SULTS |
| "Robô trabalhando" não some | Execução anterior em andamento | Aguarde ou espere o tempo máximo; a trava é liberada sozinha |
| Cadastro: "loja com CNPJ ... não encontrada" em todos os pedidos | Versão anterior à 3.9.1 (fechava a janela de pesquisa) | Atualize; se for um pedido só, confira o CNPJ da loja |
| Cadastro: "CPF já cadastrado na SULTS" | A pessoa já existe | Confira o cadastro existente; nada foi alterado |
| Planilha do diretor bloqueada por "CPF já recebido" | A pessoa já está em outro pedido | Tire a linha da planilha ou remova o pedido anterior |
| Concluir desativado | A pessoa ainda não foi criada na SULTS | Use primeiro **Cadastrar na SULTS** |
| E-mail "Caixa não existe no cPanel" | A pessoa não tinha caixa `@franquias` (ou já foi apagada) | Nada a fazer |
| E-mail "CPF da tela diferente do chamado" ou "Mais de um e-mail do domínio" | Trava de segurança | Confira o cadastro e exclua à mão se for o caso |
| Linhas "aguardando gravação" na planilha de inativações | A planilha estava aberta no Excel | Feche o Excel; entram na próxima inativação |
| Chamado "Aguardando solicitante" não aparece | Chave desligada ou API desligada | Ligue **Incluir chamados "Aguardando solicitante"** |

Mais casos no [manual do robô](robo/README.md#13-solução-de-problemas).

---

## 18. Histórico de versões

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
    3.4-3.8 : Cadastro de colaboradores (API, planilhas)
            : E-mail corporativo no cPanel
    3.9 : Cadastro pela tela da SULTS
        : Travas do cadastro
    3.10-3.11 : Inativação só pelo CPF
              : Chamados Aguardando solicitante
    3.12 : Exclusão do e-mail na inativação
         : Planilha definitiva de inativações
    3.13 : Opção de inativar (suspender) o e-mail
    3.14 : Atendimento dos chamados de criação de usuário
```

| Versão | Destaques |
|---|---|
| **3.14** | **Atendimento dos chamados "Solicitação de Criação de Usuário"** (nova página): leitura do formulário pela API, confronto com a Base SULTS e caminho **Novo** completo (assume, cadastra pela tela, cria o e-mail com a mesma senha, responde e encerra); **Devolver ao solicitante** para CPF inválido; **Já cadastrado** à espera dos prints da troca de senha. **Base SULTS pela API v1** e envio manual do relatório de diretores. Senha provisória com **5 letras**. Nova senha de e-mail no cPanel (`passwd_pop`). Correção: o painel lia a planilha errada como Base SULTS |
| 3.13 | **Opção de inativar o e-mail** no cPanel, ao lado da exclusão: o painel oferece *Manter*, *Inativar* (suspende acesso, recebimento e envio, sem apagar nada e com volta) ou *Excluir* (`EMAIL_INATIVACAO=nao\|suspender\|excluir`), com as mesmas travas. A planilha ganhou a coluna *Ação no e-mail* |
| 3.12 | **Exclusão do e-mail do colaborador na inativação** (chave no painel, `EMAIL_INATIVACAO`): depois da garantia do 29.1, o e-mail é lido na página da pessoa e a caixa `@franquias` é excluída no cPanel com as mensagens, com travas de CPF, domínio e conferência. **Planilha definitiva de inativações** com chamado, datas, colaborador e solicitante, gravada a cada pessoa inativada em Produção e disponível no painel |
| 3.11 | **Inativação: chamados "Aguardando solicitante"**. Chave no painel (`INCLUIR_AGUARDANDO_SOLICITANTE`) que inclui esses chamados na lista e no robô (só com a API), coluna **Status** na lista e leitura do **CPF corrigido na resposta do solicitante** (o mais recente vale sobre o do formulário; dois CPFs na mesma resposta = parada) |
| 3.10 | **Inativação só pelo CPF, opcional**: chave *Conferir o nome do colaborador* no painel (`CONFERIR_NOME` por execução); histórico anota quando o nome não foi conferido |
| 3.9.1 | **Correção da busca da Empresa pelo CNPJ** no cadastro pela tela: o robô clicava no X de fechar a janela de pesquisa; agora usa a caixa Pesquisar, a lupa ao lado, espera o resultado e confirma na opção da loja |
| 3.9 | **Cadastro pela tela mapeado** (Nova Pessoa › CPF › dados › Empresa › Qualificação › Cargo › Visão › Login › Senha › Salvar). Travas: **Concluir só depois do Cadastrar**, **CPF repetido bloqueia a planilha**, seleção por pessoa no lote, CPF existente na SULTS sem alteração |
| 3.8 | Cadastro em abas (fila, receber planilha, gerar e-mails, planilha de cadastros); e-mails avulsos no cPanel; cadastro direto sem chamado; início do cadastro pela tela e gravador de telas |
| 3.7 | Senha provisória no padrão da planilha do diretor; planilha única de cadastros; chamados de criação como COMPANY_TO_ADMIN |
| 3.6 | E-mail corporativo do colaborador no cPanel, com a mesma senha provisória |
| 3.5 | Cadastro pelas duas planilhas (Forms e diretor), com chamado por colaborador e conclusão do chamado do diretor |
| 3.4 | Cadastro real de colaboradores pela API v2 (módulo Empresas) |
| 3.3 | **Abertura de chamados "Solicitação de Criação de Usuário"** pela API a partir da planilha (robô e painel), sem duplicar e sem repetição insegura. **Pasta única** `C:\Agentes\Sentinela_Sults` (robô + painel + dados), ambiente Python único, caminhos relativos, atalhos `instalar.bat` / `iniciar_painel.bat` / `executar_robo.bat` e versões de bibliotecas fixas |
| 3.2 | Correções de produção: leitura do CPF e do "Assumir" dentro dos web components do SULTS; parada imediata para CPF inválido; devolução ao solicitante; fila que não trava. Painel com modos **Teste/Produção**, cartão **Atender** em três escolhas e página **Chamados na SULTS** |
| 3.1 | Projeto batizado de **Sentinela_Sults** |
| 3.0 | Modo híbrido API + navegador; encerramento do chamado pela API; código de saída 5 |
| 2.x | Inativação completa, travas de segurança, modo de teste e rastreabilidade |
| 1.x | Navegação inicial: login, Chamados, Fila e Recebido |

Histórico completo no [manual do robô](robo/README.md#16-histórico-de-versões).

---

## 19. Responsáveis e suporte

| Papel | Área |
|---|---|
| Produto e operação | Diniz Franchising · Tecnologia da Informação |
| Sistema integrado | SULTS (Chamados e Unidades › Colaboradores) |

Para dúvidas ou falhas, abra uma *issue* neste repositório com o trecho do log (CPF já mascarado) e, se houver,
o arquivo de diagnóstico HTML. **Nunca anexe o `.env`, a rastreabilidade ou prints com dados pessoais.**

<div align="center">
<sub>Sentinela_Sults · Diniz Franchising · Uso interno</sub>
</div>
