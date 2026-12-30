@echo off
cd /d "%~dp0"
echo Installation des composants PDF (internet necessaire une seule fois)...
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
  py -m pip install --upgrade -r requirements.txt
)
echo.
echo Termine. Vous pouvez lancer DEMARRER.bat
pause
