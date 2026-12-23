@echo off
rem Lance liotlec alternative : double-clique sur ce fichier.
rem Ferme cette fenetre pour arreter le site.
title liotlec alternative
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python est introuvable. Installe-le depuis https://www.python.org/downloads/
  echo en cochant "Add python.exe to PATH", puis relance ce fichier.
  pause
  exit /b 1
)

rem ouvre le navigateur 2 secondes apres le demarrage du serveur
rem ("lancer.bat discret" : sans l'ouvrir, pour le lancement avec Windows)
if /i not "%~1"=="discret" start "" cmd /c "timeout /t 2 /nobreak >nul & start http://localhost:8000"
python server.py
pause
