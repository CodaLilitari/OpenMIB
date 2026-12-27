@echo off
setlocal
set "loader=%LOCALAPPDATA%\OpenMIB\Start.exe"
if not exist "%LOCALAPPDATA%\OpenMIB" mkdir "%LOCALAPPDATA%\OpenMIB"
"%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /noconfig /target:winexe /optimize+ /define:SOURCE_BUILD /reference:System.dll /reference:System.Web.Extensions.dll /reference:System.Windows.Forms.dll /out:"%loader%" "%~dp0launcher\Bootstrap.cs"
if errorlevel 1 goto error
"%loader%" "%~dp0." "%~1"
exit /b %errorlevel%
:error
echo Setup could not start. Use 64-bit Windows with .NET Framework 4.8, or launch Setup.pyw with Python 3.10+ and Tk.
pause
exit /b 1
