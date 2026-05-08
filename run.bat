@echo off
echo ============================================
echo   Maison Pakken - Application de gestion
echo ============================================
echo.

REM Verifier si Python est installe
python --version >nul 2>&1
if errorlevel 1 (
    echo ERREUR: Python n'est pas installe.
    echo Telechargez-le sur https://python.org
    pause
    exit /b 1
)

REM Installer les dependances si necessaire
if not exist ".venv\Scripts\activate.bat" (
    echo Creation de l'environnement virtuel...
    python -m venv .venv
    call .venv\Scripts\activate
    echo Installation des dependances...
    pip install -r requirements.txt
) else (
    call .venv\Scripts\activate
)

REM Creer les repertoires necessaires
if not exist "data" mkdir data
if not exist "static\uploads" mkdir static\uploads

echo.
echo Lancement du serveur...
echo.
echo Acces local:     http://127.0.0.1:8000
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo Acces reseau:    http://%%a:8000
echo.
echo Appuyez sur Ctrl+C pour arreter le serveur.
echo.

python app.py
