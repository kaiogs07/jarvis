@echo off
rem Modo aplicativo: pythonw nao abre console, e o start solta o processo
rem para que fechar esta janela nao leve o Jarvis junto.
cd /d "%~dp0"
start "Jarvis" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0iniciar.py"
