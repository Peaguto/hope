@echo off
rem Abre a Hope numa janela do Windows (tamanho de celular), mesmo codigo do APK.
rem Ctrl+Espaco abre o assistente rapido (o mesmo que o "Ei Hope" vai abrir no celular).
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto abrir

echo Preparando o Python do app, so na primeira vez...
py -3.12 -m venv .venv
if errorlevel 1 goto sem_python
".venv\Scripts\python.exe" -m pip install "kivy[base]==2.3.1" certifi
if errorlevel 1 goto falhou

:abrir
if "%1"=="console" (
  ".venv\Scripts\python.exe" "src\main.py"
  pause
) else (
  start "" ".venv\Scripts\pythonw.exe" "src\main.py"
)
exit /b 0

:sem_python
echo Precisa do Python 3.12 instalado: https://www.python.org/downloads/
pause
exit /b 1

:falhou
echo Nao consegui instalar o Kivy. Confira a internet e tente de novo.
pause
exit /b 1
