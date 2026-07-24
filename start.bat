@echo off
chcp 65001 > nul
title GG Poker Analyzer v2

REM Cambiar al directorio del script PRIMERO
cd /d "%~dp0"

echo.
echo  ============================================================
echo   GG POKER ANALYZER v2
echo  ============================================================
echo.

REM Verificar Python
python --version > nul 2>&1
if errorlevel 1 (
    echo  ERROR: Python no esta instalado o no esta en el PATH.
    echo.
    echo  Descargalo desde https://www.python.org/downloads/
    echo  Importante: marca "Add Python to PATH" durante la instalacion.
    echo.
    pause
    exit /b 1
)

REM Instalar dependencias si faltan
echo  Verificando dependencias...
python -c "import flask" > nul 2>&1
if errorlevel 1 (
    echo  Instalando Flask...
    python -m pip install flask
    if errorlevel 1 (
        echo  ERROR: no se pudo instalar Flask
        pause
        exit /b 1
    )
)
python -c "import treys" > nul 2>&1
if errorlevel 1 (
    echo  Instalando Treys ^(evaluador de manos^)...
    python -m pip install treys
    if errorlevel 1 (
        echo  ERROR: no se pudo instalar Treys
        pause
        exit /b 1
    )
)
echo  Dependencias OK
echo.

echo  Iniciando servidor...
echo  Abriendo http://127.0.0.1:5000 en tu navegador...
echo.
echo  ============================================================
echo   Para CERRAR: cerra esta ventana o presiona CTRL+C
echo  ============================================================
echo.

REM Abrir navegador en 3 segundos en paralelo
start /b cmd /c "timeout /t 3 /nobreak > nul & start http://127.0.0.1:5000"

REM Lanzar app con backslash de Windows
python web\app.py

REM Si llegamos aca es porque la app crasheo. Pausar para ver el error.
echo.
echo  ============================================================
echo   La app se cerro. Si fue un error, copia el texto de arriba.
echo  ============================================================
pause
