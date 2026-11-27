@echo off
rem Sentinela_Sults - roda o robo de inativacao sozinho (sem o painel); um chamado por execucao.
title Sentinela_Sults - Robo
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call instalar.bat
cd robo
"..\.venv\Scripts\python.exe" agente_inativacao_sults.py
exit /b %errorlevel%
