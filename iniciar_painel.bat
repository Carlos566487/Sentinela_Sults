@echo off
rem Sentinela_Sults - abre o Painel de Automacao SULTS em http://localhost:8501
title Sentinela_Sults - Painel
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call instalar.bat
cd painel
"..\.venv\Scripts\python.exe" -m streamlit run streamlit_app.py --server.port 8501
