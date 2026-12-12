@echo off
title Crear Facturacion.exe
cd /d "%~dp0"
echo.
echo ============================================================
echo   Creando Facturacion.exe para compartir el programa
echo   Esto tarda unos minutos. No cierres esta ventana.
echo ============================================================
echo.

rem --- Buscar Python ---
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe" set PY="%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe"
if not defined PY (
    echo No se ha encontrado Python en este ordenador.
    pause
    exit /b 1
)

rem --- Instalar lo necesario para empaquetar ---
echo [1/3] Instalando herramientas...
%PY% -m pip install --upgrade --quiet pyinstaller reportlab pillow
if errorlevel 1 (
    echo.
    echo ERROR: no se han podido instalar las herramientas. Revisa la conexion a internet.
    pause
    exit /b 1
)

rem --- Empaquetar ---
echo [2/3] Empaquetando el programa...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Facturacion ^
    --paths app\_vendor ^
    --collect-submodules reportlab --collect-data reportlab ^
    --hidden-import PIL._tkinter_finder ^
    --log-level WARN ^
    main.py
if errorlevel 1 (
    echo.
    echo ERROR: no se ha podido crear el .exe. Copia el texto de esta ventana y pasaselo a Claude.
    pause
    exit /b 1
)

rem --- Dejar el resultado en "Para compartir" ---
echo [3/3] Preparando la carpeta "Para compartir"...
if not exist "Para compartir" mkdir "Para compartir"
copy /y "dist\Facturacion.exe" "Para compartir\Facturacion.exe" >nul
if exist "..\..\FACTURACION\facturacion-web\descargas" (
    copy /y "dist\Facturacion.exe" "..\..\FACTURACION\facturacion-web\descargas\Facturacion.exe" >nul
    echo   Copiado tambien a la carpeta de la web: FACTURACION\facturacion-web\descargas
)
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist Facturacion.spec del /q Facturacion.spec

echo.
echo ============================================================
echo   LISTO. El programa esta en la carpeta "Para compartir":
echo   Facturacion.exe  (no necesita Python ni nada instalado)
echo ============================================================
echo.
explorer "Para compartir"
pause
