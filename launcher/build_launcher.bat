@echo off
REM Compile le launcher en JARVIS_Launcher.exe (un seul fichier, sans console).
REM Resultat : launcher\dist\JARVIS_Launcher.exe
cd /d "%~dp0"
if not exist ".build_venv\Scripts\python.exe" python -m venv .build_venv || goto err
".build_venv\Scripts\python.exe" -m pip install --quiet --upgrade pyinstaller pywebview psutil || goto err
".build_venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name JARVIS_Launcher --icon "..\jarvis_hd.ico" --add-data "..\jarvis_hd.ico;." --add-data "ui;ui" ^
  --collect-all webview --hidden-import psutil jarvis_launcher.py || goto err
echo.
echo [OK] launcher\dist\JARVIS_Launcher.exe
exit /b 0
:err
echo [ERREUR] La compilation a echoue.
exit /b 1
