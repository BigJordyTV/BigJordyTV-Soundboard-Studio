@echo off
setlocal
cd /d "%~dp0"
set "ARCH=%~1"
if not defined ARCH set "ARCH=x86"
if /I "%ARCH%"=="x86" goto archok
if /I "%ARCH%"=="x64" goto archok
echo Use x86 for classic Winamp or x64 for a 64-bit build.
exit /b 1
:archok
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto missing
for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%I"
if not defined VS goto missing
call "%VS%\VC\Auxiliary\Build\vcvarsall.bat" %ARCH%
if errorlevel 1 exit /b 1
if not exist "dsp\bin\%ARCH%" mkdir "dsp\bin\%ARCH%"
cl /nologo /std:c++17 /O2 /EHsc /MT /LD /Fo:"dsp\bin\%ARCH%\winamp_echo.obj" dsp\winamp_echo.cpp /link /DEF:dsp\winamp_echo.def /OUT:"dsp\bin\%ARCH%\dsp_jordy_echo.dll" /IMPLIB:"dsp\bin\%ARCH%\dsp_jordy_echo.lib" user32.lib
if errorlevel 1 exit /b 1
echo Live Echo DSP build complete for %ARCH%.
exit /b 0
:missing
echo Microsoft Visual Studio C++ Build Tools with Desktop development with C++ are required.
echo Alternatively download a compiled release from the public repository if available.
exit /b 1
