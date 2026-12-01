@echo off
rem Grava o cadastro de um colaborador na tela da SULTS (mapeamento do cadastro pela tela).
rem Veja docs\MAPEAMENTO_CADASTRO_TELA.md antes de usar. Use dados FICTICIOS.
title Sentinela_Sults - Gravar tela de cadastro
cd /d "%~dp0.."
if not exist "..\.venv\Scripts\python.exe" call "..\instalar.bat"
set /p NOME=Nome da gravacao (ex.: cadastro_pessoa) [Enter = cadastro]:
"..\.venv\Scripts\python.exe" ferramentas\gravar_tela_cadastro.py %NOME%
pause
