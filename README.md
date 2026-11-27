# Sentinela_Sults

Robô RPA em Python (Playwright + API v2 do SULTS) e painel web (Streamlit) que tratam de ponta a ponta os chamados de
usuários do SULTS da Óticas Diniz. O robô lê o CPF do chamado, inativa a pessoa no SULTS, confere o resultado,
registra a rastreabilidade e encerra o chamado. O painel é a interface da equipe para operar e acompanhar.

Versão do produto: **3.2**.

## Componentes

| Pasta | Componente | Documentação |
|---|---|---|
| [`robo/`](robo/) | Robô de inativação (Playwright + API v2 do SULTS) | [robo/README.md](robo/README.md) |
| [`painel/`](painel/) | Painel de Automação SULTS (Streamlit) | [painel/README.md](painel/README.md) |

O painel chama o robô em processo separado. Por padrão ele procura o robô em
`C:\Agentes\Agente automação inativação usuários`; para outro local, defina a variável
`SULTS_AGENTE_INATIVACAO_DIR` apontando para a pasta `robo/`.

## Início rápido

```powershell
# Robô
cd robo
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env      # preencha usuário, senha e token (o .env nunca vai para o Git)
# usa o Microsoft Edge já instalado; ou dê dois cliques em executar_agente.bat (cria o .venv sozinho)

# Painel
cd ..\painel
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## Modos de execução

| Modo | O que acontece |
|---|---|
| **Teste** (padrão) | O robô faz todo o caminho e clica em **Não** na confirmação. Ninguém é inativado |
| **Produção** | Inativação real, com confirmação do operador |

## Segurança e LGPD

- Credenciais e token ficam **somente** no `.env` do robô, que está no `.gitignore`. O token nunca é escrito em log,
  print ou exceção.
- Não vão para o repositório: `.env`, `historico/`, `logs/`, `prints/` do robô e `dados/` do painel (histórico,
  fila e exportações da base SULTS), por conterem dados pessoais.
- Os CPFs, nomes e CNPJs presentes em exemplos e testes são **fictícios**.
