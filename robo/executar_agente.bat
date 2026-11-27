@echo off
rem Mantido por compatibilidade: usa o ambiente unico do projeto (..\.venv). Prefira executar_robo.bat na raiz.
title Sentinela_Sults
cd /d "%~dp0"
if not exist "..\.venv\Scripts\python.exe" call "..\instalar.bat"
"..\.venv\Scripts\python.exe" agente_inativacao_sults.py
exit /b %errorlevel%
