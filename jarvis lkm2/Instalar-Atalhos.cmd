@echo off
rem Cria o atalho do Jarvis no Desktop e no menu Iniciar, com icone proprio.
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, '.'); from jarvis.aplicativo import instalar; alvos = instalar(); print('\n'.join(alvos) if alvos else 'Nenhum atalho criado.')"
pause
