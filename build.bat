@echo off
rem Builds CustomEmotesMod.dylib (arm64, zig clang) and installs it into the emulator's mods folder.
rem Usage: build.bat [debug|release]
setlocal
set PRESET=release
if /I "%1"=="debug" set PRESET=debug
set VSWHERE="%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "usebackq tokens=*" %%i in (`%VSWHERE% -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set VSDIR=%%i
if not defined VSDIR (echo Visual Studio with CMake/Ninja not found & exit /b 1)
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0"
py -m pip show ziglang >nul 2>&1 || py -m pip install ziglang || exit /b 1
if not exist "out\build\%PRESET%\build.ninja" cmake --preset %PRESET% || exit /b 1
cmake --build "out\build\%PRESET%" || exit /b 1
echo.
echo Build OK: out\build\%PRESET%\CustomEmotesMod.dylib
