@echo off
setlocal
if not exist "%~1\" exit /b 2
set "OUT=%~f1"
for /f "usebackq tokens=*" %%I in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%I"
if not defined VS exit /b 3
call "%VS%\Common7\Tools\VsDevCmd.bat" -arch=x86 -host_arch=x64 >nul
if errorlevel 1 exit /b 1
where lld-link >nul 2>nul || set "PATH=%ProgramFiles%\LLVM\bin;%PATH%"
pushd "%OUT%"
cl /nologo /c /std:c11 /O2 /MT /W3 /Brepro /utf-8 "%~dp0smoke.c"
if errorlevel 1 exit /b 1
lld-link /nologo /dll /machine:x86 /noimplib /Brepro /def:"%~dp0exports.def" /out:d3d9.dll smoke.obj bcrypt.lib dxguid.lib user32.lib
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
