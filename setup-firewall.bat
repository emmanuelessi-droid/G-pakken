@echo off
echo ============================================
echo   Maison Pakken - Configuration Reseau
echo ============================================
echo.
echo Ce script autorise l'acces a l'application
echo depuis d'autres appareils sur votre reseau local.
echo.
echo Vous devez executer ce script en tant qu'administrateur.
echo.
pause

echo.
echo Ajout de la regle de pare-feu...
netsh advfirewall firewall add rule name="Maison Pakken (Port 8000)" dir=in action=allow protocol=TCP localport=8000

if %errorlevel% equ 0 (
    echo.
    echo REGLLE AJOUTEE AVEC SUCCES !
    echo.
    echo Votre application est maintenant accessible sur:
    for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo   http://%%a:8000
    echo.
) else (
    echo.
    echo ERREUR: Relancez ce script en faisant clic droit ^> "Executer en tant qu'administrateur"
    echo.
)

pause
