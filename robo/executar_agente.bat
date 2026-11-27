@echo off
title Sentinela_Sults
cd /d "%~dp0"
if not exist ".venv" (
  echo Instalando dependencias...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
python agente_inativacao_sults.py