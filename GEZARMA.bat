@echo off
rem GEZARMA - doble clic para arrancar el servidor y abrir el navegador.
rem La primera vez arma el entorno solo. Para frenarlo: Ctrl+C o cerrar esta ventana.
rem Otro puerto:  GEZARMA.bat 8080
rem Restaurar una copia de seguridad: arrastrar el .zip (o el .db) sobre este archivo.
setlocal
set "COPIA="
if /i "%~x1"==".zip" set "COPIA=%~f1"
if /i "%~x1"==".db" set "COPIA=%~f1"
cd /d "%~dp0"
title GEZARMA
if defined COPIA goto entorno
set "PUERTO=%~1"
if "%PUERTO%"=="" set "PUERTO=8000"
set "URL=http://localhost:%PUERTO%"

rem Si ya esta andando, solo abre el navegador
curl.exe -s -o nul --max-time 3 -f "http://127.0.0.1:%PUERTO%/i18n/idiomas" >nul 2>&1
if not errorlevel 1 goto ya_abierto
rem Responde otra cosa en ese puerto
curl.exe -s -o nul --max-time 3 "http://127.0.0.1:%PUERTO%/" >nul 2>&1
if not errorlevel 1 goto puerto_ocupado

:entorno
set "ENTORNO=.venv"
if exist "venv\Scripts\python.exe" if not exist ".venv\Scripts\python.exe" set "ENTORNO=venv"
set "PY=%ENTORNO%\Scripts\python.exe"
if exist "%PY%" goto dependencias

echo Preparando el entorno (solo la primera vez)...
py -3 -m venv .venv 2>nul
if not exist "%PY%" python -m venv .venv
if not exist "%PY%" goto sin_python

:dependencias
rem Instala solo si cambio requirements.txt (por ejemplo, despues de un git pull)
fc /b "backend\requirements.txt" "%ENTORNO%\requisitos-instalados.txt" >nul 2>&1
if not errorlevel 1 goto arrancar
echo Revisando las dependencias...
"%PY%" -m pip install -q --disable-pip-version-check -r "backend\requirements.txt"
if errorlevel 1 goto sin_dependencias
copy /y "backend\requirements.txt" "%ENTORNO%\requisitos-instalados.txt" >nul
goto arrancar

:sin_dependencias
"%PY%" -c "import uvicorn, fastapi, sqlalchemy" >nul 2>&1
if errorlevel 1 goto falta_instalar
set "SIN_REVISAR=1"
echo No se pudieron revisar las dependencias (sin internet?). Se arranca con las que hay.

:arrancar
if defined COPIA goto restaurar
title GEZARMA - NO CERRAR
echo.
echo   GEZARMA en %URL%
"%PY%" -m backend.app.services.ventana %PUERTO%
echo   No cierres esta ventana mientras lo uses. Para frenarlo: Ctrl+C
echo.
rem Abre el navegador cuando el servidor ya responde
start "" /b powershell -NoProfile -Command "for($i=0;$i -lt 90;$i++){try{$c=New-Object Net.Sockets.TcpClient('127.0.0.1',%PUERTO%);$c.Close();Start-Process '%URL%';break}catch{Start-Sleep 1}}"
rem Sin la lista de pedidos: taparia lo que el servidor dice al arrancar, como la clave de la primera vez
"%PY%" -m uvicorn backend.app.main:app --host 0.0.0.0 --port %PUERTO% --no-access-log
if errorlevel 1 goto con_error
title GEZARMA
echo.
echo El servidor se detuvo.
pause
exit /b

:con_error
title GEZARMA - NO ARRANCO
echo.
echo ------------------------------------------------------------------
if defined SIN_REVISAR goto faltan_componentes
echo GEZARMA no pudo arrancar, o se corto por un error.
echo No borres nada: tus datos siguen donde estaban.
echo Sacale una foto a esta ventana, sobre todo a las ultimas lineas, y pedi ayuda.
if exist "registros\gezarma.log" echo Tambien sirve este archivo: "%CD%\registros\gezarma.log"
echo ------------------------------------------------------------------
pause
exit /b 1

:faltan_componentes
echo Faltan componentes de esta version de GEZARMA, y no se pudieron bajar.
echo Conecta la PC a internet y volve a abrir GEZARMA.bat. Tus datos siguen donde estaban.
echo ------------------------------------------------------------------
pause
exit /b 1

:restaurar
"%PY%" -m backend.app.restaurar "%COPIA%"
echo.
pause
exit /b

:ya_abierto
echo GEZARMA ya esta andando. Se abre el navegador.
start "" "%URL%"
exit /b

:puerto_ocupado
echo El puerto %PUERTO% lo esta usando otro programa. Proba con otro: GEZARMA.bat 8080
pause
exit /b 1

:sin_python
echo No se encontro Python. Instalalo desde https://www.python.org/downloads/ (version 3.12 a 3.15)
echo y marca "Add python.exe to PATH".
pause
exit /b 1

:falta_instalar
echo No se pudieron instalar las dependencias. Puede ser por dos cosas:
echo   - No hay internet: hace falta la primera vez.
echo   - La version de Python: tiene que ser 3.12 a 3.15. La de este entorno es:
"%PY%" --version
echo Si es otra, instala una de esas, borra la carpeta %ENTORNO% y volve a abrir GEZARMA.bat.
pause
exit /b 1
