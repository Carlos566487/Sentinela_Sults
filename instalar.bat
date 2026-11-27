@echo off
rem Sentinela_Sults - cria/atualiza o ambiente Python unico do projeto (.venv) para o robo e o painel.
title Sentinela_Sults - instalacao
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Criando o ambiente Python do projeto...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo ERRO: Python nao encontrado. Instale o Python 3.10+ e rode de novo.
    pause
    exit /b 1
  )
)
echo Instalando/atualizando as dependencias (robo + painel)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo ERRO na instalacao das dependencias.
  pause
  exit /b 1
)
if not exist "robo\.env" (
  copy "robo\.env.example" "robo\.env" >nul
  echo Criado robo\.env a partir do modelo: preencha usuario, senha e token.
)
echo.
echo Pronto. Use iniciar_painel.bat (painel) ou executar_robo.bat (robo sozinho).
pause
