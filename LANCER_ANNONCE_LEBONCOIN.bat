@echo off
chcp 65001 >nul 2>&1
TITLE Annonce Leboncoin - J.A.R.V.I.S
COLOR 0B
cd /d "%~dp0"

if not exist ".\venv\Scripts\python.exe" goto repair
".\venv\Scripts\python.exe" -c "import sys; sys.exit(0)" >nul 2>&1
if %errorlevel% neq 0 goto repair

".\venv\Scripts\python.exe" "leboncoin_gui.py"
pause
exit /b

:repair
=====================================================================
[ATTENTION] L'environnement de JARVIS est absent ou endommage.
            Lance d'abord DEMARRER_JARVIS.bat (ou install.bat) pour
            reparer l'environnement Python avant d'utiliser ce module.
=====================================================================
pause
exit /b
