@echo off
REM Build Windows executable for Magellan Builder with icon
REM Requires: Python, pip install pyinstaller

set SCRIPT=magellan_builder.py
set ICON=iconIMI.png
set NAME=MagellanBuilder
set DIST=dist
set PACKAGE=%DIST%\%NAME%_portable

REM Clean previous build
del /q /f %DIST%\%NAME%.exe
rmdir /s /q build
rmdir /s /q %DIST%

REM Build with PyInstaller
pyinstaller --onefile --windowed --icon %ICON% --name %NAME% %SCRIPT%

if exist %DIST%\%NAME%.exe (
    REM Create portable package with EXE + related external tools/data
    rmdir /s /q %PACKAGE%
    mkdir %PACKAGE%
    mkdir %PACKAGE%\tools
    mkdir %PACKAGE%\region_presets

    copy /y %DIST%\%NAME%.exe %PACKAGE%\ >nul

    REM Copy only runtime tools required by the EXE (no build tools like Maven)
    if exist tools\mm.gen.jar copy /y tools\mm.gen.jar %PACKAGE%\tools\ >nul
    if exist tools\osmfilter.exe copy /y tools\osmfilter.exe %PACKAGE%\tools\ >nul
    if exist tools\osmconvert64-0.8.8p.exe copy /y tools\osmconvert64-0.8.8p.exe %PACKAGE%\tools\ >nul
    if exist tools\osmconvert64.exe copy /y tools\osmconvert64.exe %PACKAGE%\tools\ >nul
    if exist tools\osmconvert.exe copy /y tools\osmconvert.exe %PACKAGE%\tools\ >nul
    if exist tools\*.dll copy /y tools\*.dll %PACKAGE%\tools\ >nul

    REM Copy presets and optional docs that are useful for standalone EXE usage
    xcopy region_presets\* %PACKAGE%\region_presets\ /e /i /y >nul
    if exist app_settings.json copy /y app_settings.json %PACKAGE%\ >nul
    if exist README.md copy /y README.md %PACKAGE%\ >nul
    if exist README_addendum_osmfilter.txt copy /y README_addendum_osmfilter.txt %PACKAGE%\ >nul

    echo.
    echo Build successful!
    echo EXE: %DIST%\%NAME%.exe
    echo Portable package: %PACKAGE%
    echo NOTE: Maven is NOT included and is NOT required for runtime.
) else (
    echo.
    echo Build failed.
)
pause
