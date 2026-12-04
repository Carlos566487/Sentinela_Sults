# Sentinela_Sults – Painel de Automação SULTS

O **Sentinela_Sults** é o projeto de automação dos chamados SULTS da Diniz Franchising (TI). Tem dois componentes:

| Componente | Onde | Papel |
|---|---|---|
| **Painel** (esta pasta) | `C:\Agentes\Sentinela_Sults\painel` | Interface web para a equipe operar e acompanhar |
| **Robô** | `C:\Agentes\Sentinela_Sults\robo` | Inativa, abre e encerra chamados na SULTS (API + navegador) |

Os dois ficam na mesma pasta do projeto (`C:\Agentes\Sentinela_Sults`) e usam o mesmo ambiente Python (`.venv` na
raiz). Versão do produto: **3.8**. O nome, o componente e a versão exibidos no painel ficam em `config.py` (`NOME_PROJETO`, `NOME_COMPONENTE`, `VERSAO`).

Painel web interno (Streamlit) para os três fluxos de chamados do SULTS:
**Cadastro de colaboradores** (Planilha 1 e Planilha 2) e **Inativação de usuário**.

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

## Cadastro de colaboradores (Planilha 1, Planilha 2 ou as duas)

Página **Cadastro de colaboradores** (substitui *Criação de usuário* e *Acessos via planilha*). No topo, **Fontes do
cadastro** permite escolher uma ou as duas planilhas:

| Fonte | De onde vem | Identificação |
|---|---|---|
| **Planilha 1** | Pedidos do Forms (`Controle_Acesso_SULTS.xlsx`, aba *Respostas Forms*, espelhada na aba *Pedidos*) | `Forms 38` |
| **Planilha 2** | *Planilha para Preenchimento SULTS* enviada pelo diretor no chamado *Solicitação de Criação de Acessos Via Planilha*. Na aba **Receber planilha**, informe o nº do chamado e escolha o arquivo; o painel mostra a prévia (linhas, pendências por linha) e só grava ao confirmar: ele fica em `dados/planilhas_chamados/` (fora do git) | `Chamado 4567 · linha 3` |

**Senha provisória (v3.7, padrão da Planilha 2):** `DF@<ano>#` + as 4 primeiras letras do **primeiro nome** (5 desde a v3.14), em
minúsculas e sem acento (ex.: Maria da Silva → `DF@2026#mari`; João → `DF@2026#joao`; Ana Lucia → `DF@2026#ana`). É a
mesma regra da fórmula da coluna SENHA da planilha, sem os defeitos dela (acentos e espaço no fim). As colunas de senha
da planilha são ignoradas e recalculadas. O prefixo fica em `config.SENHA_PREFIXO` (variável `SULTS_SENHA_PREFIXO`).
⚠️ A senha é previsível para quem conhece o padrão: oriente a troca no primeiro acesso.

**Planilha única de cadastros (v3.7):** `dados/Cadastros_SULTS.xlsx` (fora do git; outra pasta pela variável
`SULTS_PLANILHA_CADASTROS`). Cada cadastro concluído em **Produção** vira uma linha, chave = pedido (`38`,
`CH4567-L3`): origem, chamados do colaborador e do diretor, nome, CPF, celular, CNPJ, unidade, cargo, login, e-mail,
**senha provisória**, e-mail no cPanel, datas e operador. Repetir a conclusão atualiza a linha (não duplica) e mantém a
data do primeiro cadastro. A edição é no lugar: colunas e formatação criadas pela equipe são preservadas. Se a planilha
estiver aberta no Excel, as linhas ficam em `dados/cadastros_pendentes.json` e entram ao fechar (ao reabrir a página ou
pelo botão *Gravar pendentes*). A aba *Planilha de cadastros* mostra os registros, com busca, senhas ocultas por padrão e download.

**Tela (v3.8):** no topo, um quadro com as origens dos pedidos e os modos (cadastro e chamados, cada um com o efeito
numa linha curta). Abaixo, quatro abas: **Fila de cadastro** (passos 1 a 3 e a conferência de cada pedido),
**Receber planilha** (envio com prévia e confirmação + planilhas em atendimento com barra de progresso),
**Gerar e-mails** e **Planilha de cadastros**. Os botões de ação só liberam com o nome em *Operador*.

**Gerar e-mails (v3.8):** cria caixas `login@franquias.oticasdiniz.com.br` no cPanel para pessoas que não estão nas
planilhas (não cria usuário na SULTS nem abre chamado). Digite um nome por linha; login e senha em branco seguem o padrão
(login sugerido sem conflito com a SULTS e o cPanel; senha `DF@<ano>#` + 5 letras desde a v3.14). Modo **Teste** só confere;
**Produção** cria pelo robô (`abertura_chamados.py criar-emails`) e registra na planilha de cadastros com pedido
`EM-<login>` e origem *E-mail avulso*. A senha só aparece na tela e na planilha de cadastros, nunca em log.

**Cadastrar sem chamado (v3.8):** no quadro *2 e 3 · Cadastrar e concluir*, o seletor **Chamado do colaborador**
tem duas opções: *Exigir chamado aberto* (padrão) e *Cadastrar sem chamado*. Com a segunda, quem ainda não tem o
chamado do passo 1 pode ser concluído em lote (botão *Concluir N cadastro(s)*, com a tabela para marcar quem entra) ou
individualmente (*Concluir cadastro (sem chamado)* na conferência do pedido). O robô cria o e-mail, informa o diretor
(Planilha 2), grava o status *Cadastrado* e a linha na planilha de cadastros, e registra `sem_chamado` no histórico de
chamados; só não há chamado do colaborador para concluir. Quem já tem chamado continua tendo o chamado concluído. O
cadastro pela API também deixa de exigir o chamado quando a opção está ligada.

**Chamado do diretor (v3.8):** publicar nome, login e senha no chamado do diretor deixou de ser obrigatório. No
quadro *2 e 3*, o seletor **Chamado do diretor (Planilha 2)** vem em *Não publicar acesso* (padrão): o diretor não
recebe a senha, a equipe a entrega ao colaborador (a tabela aparece no resultado da conclusão e os dados ficam na
planilha de cadastros). *Publicar acesso* envia a interação pública com a situação **Em andamento** (a SULTS recusa
interação pública sem situação: "Necessário informar situação para interação pública"). Nos dois casos o resumo final,
sem senhas, conclui o chamado do diretor. Se uma conclusão parar depois de criar o e-mail, o painel reaproveita o login
da caixa já criada para aquele pedido, e o robô recusa um login diferente.

**Cadastro da pessoa na SULTS: pela tela ou pela API (v3.8):** em *Cadastro da pessoa na SULTS*, fora do Manual,
escolha **Pela tela** ou **Pela API**.
- **Pela tela** (`robo/cadastro_tela.py`): o robô abre o Edge **com janela** (a SULTS recusa navegador sem janela com
  "Requisição inválida"), entra com `SULTS_USUARIO`/`SULTS_SENHA`, confirma o login e cadastra pessoa, loja, cargo,
  login, senha provisória e visão. **Mapeado em 29/11/2026** (gravação + prints em `docs/telas/Cadastro_Colaboradores`):
  + Nova Pessoa > CPF > Verificar CPF > Nome, Email, Celular > Empresa (busca pelo CNPJ da loja) > Qualificação >
  Cargo > Visão > Usuário do Login > Senha manual > Salvar. Os dados vêm da fila (planilhas); a visão e a qualificação
  vêm das regras de cargo. O cargo da planilha é casado com a lista da SULTS ("Vendedora" = "Vendedor (a)"); se não
  houver um único cargo parecido, a linha volta como "Dados a corrigir". CPF que já existe na SULTS não é alterado
  (volta como pendência, com nome e código). No Teste, preenche a tela e não salva. A SULTS envia à pessoa, no e-mail
  corporativo, o login e a senha. Se a tela mudar, grave de novo com `robo/ferramentas/gravar_tela_cadastro.bat`.
- **Pela API** (`robo/cadastro_colaboradores.py`): cria só a pessoa. Depende do módulo Empresas liberado no token (em
  29/11/2026 respondia 502/404).
- No **Manual**, a equipe cria tudo na SULTS e o *Concluir* só registra (e-mail, status e planilha). O *Concluir* não
  cria a pessoa na SULTS.
- **Travas (29/11/2026):** em Teste/Produção o *Concluir* só aceita quem o robô já criou na SULTS (tem id da pessoa);
  a ordem é 1) *Cadastrar N pela tela* (botão principal) e 2) *Concluir*. No diálogo do lote, cada pessoa tem uma caixa
  *Cadastrar* (em Produção começa desmarcada) e um filtro por chamado. Ao receber planilha, CPF que já está em outro
  pedido (planilha de diretor, Forms ou planilha de cadastros) bloqueia o recebimento, para não gerar um segundo login
  e uma segunda caixa de e-mail.

**Processo de cada colaborador (as duas planilhas):**

1. **Abrir o chamado** *Solicitação de Criação de Usuário* antes do cadastro (um por colaborador; título `· Forms 38`
   ou `· Chamado 4567 L3`).
2. **Cadastrar** a pessoa e o login na SULTS: na tela da SULTS (modo **Manual**) ou, quando o módulo Empresas for
   liberado, pela API (**Teste**/**Produção**). Login e visão continuam sendo feitos na SULTS.
3. **Concluir o cadastro** (por pedido ou em lote, com login e senha provisória): com o cPanel configurado, o robô
   **cria a caixa `login@franquias.oticasdiniz.com.br` com a mesma senha provisória da SULTS**; depois publica o login
   no chamado do colaborador e o conclui. Na **Planilha 1** a senha aparece na tela (resposta sugerida ou lista) para
   a equipe enviar ao colaborador. Em Produção, o cadastro entra na **planilha única de cadastros**. Na **Planilha 2** ele também publica no chamado do diretor, em **interação pública**, nome,
   login, senha provisória e o nº do chamado do colaborador.
4. **Chamado do diretor:** quando todas as linhas da planilha têm desfecho (cadastrado, já possuía usuário ou
   recusado), o robô publica o resumo (sem senhas e sem CPF) e conclui o chamado do diretor. O botão *Concluir chamado
   do diretor* faz o mesmo manualmente.

**Modos:**

| Seletor | Opções |
|---|---|
| **Cadastro na SULTS** | **Manual** (cadastro na tela da SULTS) · **Teste** (o robô valida pela API, nada é criado) · **Produção** (cadastra a pessoa pela API v2) |
| **Chamados na SULTS** | **Teste** (prévia, nada é enviado e o status não muda) · **Produção** (abre e conclui chamados de verdade) |

**Dados usados no cadastro pela API** (decisão de 28/11/2026):

| Campo da API | Origem |
|---|---|
| Nome, CPF, celular | Planilha 1 ou Planilha 2 |
| E-mail | **Só o corporativo** `login@franquias.oticasdiniz.com.br` |
| Loja (`companyId`) | CNPJ da loja → coluna **Unidade ID** da Base SULTS |
| Cargo (`jobTitleId`) | Cargo → **Código do cargo na SULTS** em *Fontes e regras* |
| Vínculo | Qualificação da Planilha 2 ou da regra do cargo: Funcionário → `EMPLOYEE`, Proprietário → `OWNER`, Terceirizado → `CONTRACTOR` |

- Sem duplicar: chamados pelo título e pelo registro `robo/historico/chamados_abertos.csv`; avisos e conclusões dos
  chamados dos diretores em `robo/historico/chamados_origem.csv` (nenhum dos dois guarda senha).
- **E-mail no cPanel** (`CPANEL_FRANQUIAS_*` no `.env` do robô): antes de criar, o robô confere se o login está
  livre no cPanel (login de outra pessoa bloqueia); o botão *Atualizar e-mails* lê as caixas existentes para o painel
  sugerir logins livres. Caixas criadas ficam em `robo/historico/caixas_email.csv` (sem senha). Sem as variáveis, o
  cadastro segue sem criar e-mail.
- **Pré-requisito do cadastro pela API:** o módulo Empresas precisa ser liberado pela SULTS para a rede (em 28/11/2026
  ele respondia 502). Até lá use o modo **Manual**.
- Direção, responsável e prazo dos chamados ficam no `.env` do robô (`CRIACAO_*`).
- Tudo vai para o **Histórico** do painel (fluxo *Cadastro de colaboradores*).

## Robô de inativação (integrado)

A página **Inativação de usuário** usa o robô da pasta `..\robo` (variável `SULTS_AGENTE_INATIVACAO_DIR` para
mudar), em processo separado, com o `.venv` único do projeto e o `.env` do robô.

**Conferir o nome (01/12/2026):** ao lado do Modo de execução há a chave *Conferir o nome do colaborador*. Ligada, o robô compara o nome do chamado com o da SULTS e para se forem diferentes. Desligada, inativa **só pelo CPF**: o painel passa `CONFERIR_NOME=false` ao robô só naquela execução (o `.env` não muda; ele define o padrão da chave), o aviso "Nome diferente do cadastro" some da lista e o histórico anota "só pelo CPF (nome não conferido)".

**Exclusão do e-mail e planilha de inativações (01/12/2026):** a chave *Excluir o e-mail do colaborador no cPanel* (só com o cPanel configurado) faz o robô, depois da inativação confirmada, ler o e-mail na página da pessoa na SULTS e excluir a caixa `@franquias` **com as mensagens** (irreversível; em Produção a página mostra o aviso em vermelho; no Teste só informa "seria excluída"). O resultado de cada chamado mostra a situação do e-mail. A aba *Histórico e pendências* mostra a **Planilha de inativações** (gravada pelo robô a cada pessoa inativada em Produção, com chamado, datas, colaborador e solicitante), com as últimas 20 linhas (CPF mascarado) e o botão para baixar a planilha completa. O operador informado no painel vai para a planilha.

**Criação de usuário pelos chamados (04/12/2026):** nova página *Criação de usuário (chamados)*. **Consultar chamados** lê os pedidos da Fila e os recebidos, com nome, CPF, telefone, cargo, diretor, CNPJ e visão, e separa em **Novos** (assume, cadastra pela tela, cria o e-mail com a mesma senha, responde e encerra), **Devolver** (dados inválidos: resposta pública editável e Aguardando solicitante) e **Já cadastrados** (mesma loja: nova senha pela tela e no e-mail, resposta e encerramento; inativos são reativados antes; em outra loja aguardam prints). Cada chamado concluído entra na planilha de cadastros. **Mensagem de encerramento**: *Modelo WhatsApp* (texto de boas-vindas da Diniz, publicado no chamado e mostrado num bloco com botão de copiar) ou *Padrão*. Senha provisória com 5 letras do primeiro nome. Em *Fontes e regras > Base SULTS*: **Extrair agora** (API v1, precisa de `SULTS_API_TOKEN_V1`) e envio manual do relatório de diretores. A Base passou a ser só `Base_SULTS_*.xlsx`.

**Inativar o e-mail (03/12/2026):** a chave virou a escolha *E-mail do colaborador no cPanel*: **Manter**, **Inativar** (suspende a caixa: a pessoa não entra, não recebe e não envia; as mensagens ficam e dá para reativar no cPanel; em Produção a página mostra o aviso em laranja) ou **Excluir** (como na v3.12, com o aviso em vermelho). A planilha mostra a ação escolhida, e o histórico conta os e-mails inativados e os excluídos.

**Aguardando solicitante (01/12/2026):** a chave *Incluir chamados "Aguardando solicitante"* (só com a API) faz a lista e o robô tratarem também os chamados devolvidos ao solicitante. A tabela ganhou a coluna **Status**. Se o solicitante respondeu com o CPF, vale o da resposta mais recente (pré-checagem "Pronto (CPF da resposta do solicitante)"). Se ainda não respondeu, a pré-checagem avisa "ainda sem CPF na resposta", e o robô usa o CPF do formulário. O padrão vem de `INCLUIR_AGUARDANDO_SOLICITANTE` no `.env` do robô.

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
core/cadastro_colaboradores.py cadastro real de colaboradores (via robô/API, módulo Empresas)
core/planilha_diretor.py    Planilha 2: planilhas recebidas dos diretores e senha provisória
core/planilha_cadastros.py  Planilha única de cadastros executados (Cadastros_SULTS.xlsx)
core/runner_*.py        executores que rodam com o Python do robô (API, chamados, CPFs conferidos)
app_pages/              Central, Criação, Inativação, Planilha, Histórico, Fontes e regras
```

## Regra de login

Segue o padrão observado na base SULTS: `primeiro.ultimo`; se já existir, `primeiro_penultimo.ultimo`,
depois `primeiro.segundo.ultimo`, depois `primeiro.ultimo2`. Partículas (de, da, do, dos, das, e) são ignoradas.
E-mail corporativo = `login@franquias.oticasdiniz.com.br`.
