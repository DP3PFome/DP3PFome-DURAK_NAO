@echo off
setlocal

rem ============================================================
rem  NASTROJKI - izmeni tolko eti 3 stroki pod svoj komp
rem ============================================================
rem  Python 3 dlja camera.py
set PY3=py -V:3.12

rem  Python 2.7 (32-bit) dlja durak_NAO.py
set PY2=C:\Python27\python.exe

rem  Papka "lib" iz pynaoqi (tam lezhat naoqi.py, _qi.pyd i dll)
set NAOQI_LIB=C:\pynaoqi\pynaoqi-python2.7-2.8.7.4-win64-vs2015-20210818_210634\lib
rem ============================================================

cd /d "%~dp0"

echo.
echo === Proverka faylov ===
if not exist "durak_NAO.py"     ( echo OSHIBKA: net durak_NAO.py ryadom s build.bat & goto fail )
if not exist "camera.py"        ( echo OSHIBKA: net camera.py ryadom s build.bat & goto fail )
if not exist "playing-cards.pt" ( echo OSHIBKA: net playing-cards.pt ryadom s build.bat & goto fail )
if not exist "%PY2%"            ( echo OSHIBKA: ne nayden Python 2.7: %PY2% & goto fail )
if not exist "%NAOQI_LIB%"      ( echo OSHIBKA: ne naydena papka pynaoqi: %NAOQI_LIB% & goto fail )

echo.
echo === 1/3  camera.exe (Python 3) - eto mozhet zanjat neskolko minut ===
%PY3% -m pip install ultralytics pyinstaller
if errorlevel 1 goto fail
%PY3% -m PyInstaller --noconfirm --clean --onedir --name camera --collect-all ultralytics --collect-all torchvision --collect-all torch camera.py
if errorlevel 1 goto fail
copy /Y "playing-cards.pt" "dist\camera\playing-cards.pt" >nul

echo.
echo === 2/3  durak_NAO.exe (Python 2.7) ===
"%PY2%" -m pip install pyinstaller==3.6
if errorlevel 1 goto fail
"%PY2%" -m PyInstaller --noconfirm --onedir --name durak_NAO --paths "%NAOQI_LIB%" durak_NAO.py
if errorlevel 1 goto fail
rem  dll ot pynaoqi dolzhny lezhat ryadom s exe
copy /Y "%NAOQI_LIB%\*.dll" "dist\durak_NAO\" >nul 2>nul
copy /Y "%NAOQI_LIB%\*.pyd" "dist\durak_NAO\" >nul 2>nul

echo.
echo === 3/3  Sborka gotovoj papki ===
if exist "release" rmdir /S /Q "release"
mkdir "release\DurakNAO"
xcopy "dist\durak_NAO\*" "release\DurakNAO\" /E /I /Y >nul
xcopy "dist\camera" "release\DurakNAO\camera\" /E /I /Y >nul

echo.
echo ============================================================
echo  GOTOVO!  Papka dlja cheloveka:  %~dp0release\DurakNAO
echo  Zaarhiviruj ee (ZIP) i otdaj. Zapusk: durak_NAO.exe
echo ============================================================
pause
exit /b 0

:fail
echo.
echo ************ SBORKA NE UDALAS - smotri soobshchenie vyshe ************
pause
exit /b 1