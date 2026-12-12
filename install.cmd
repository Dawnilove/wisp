@echo off
rem clew installer. Finds 64-bit Python 3.11+ and runs "clew init".
rem Optional: pass --with-gui to also download clew.exe to Desktop.
rem ASCII only: cmd reads this file with the console code page (CP949 on Korean Windows).
rem No PowerShell: works under any ExecutionPolicy.
setlocal
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "PROBE=import sys,struct;sys.exit(not(sys.version_info>=(3,11) and struct.calcsize('P')==8))"
set "PY="
set "PYARG="
set "WITH_GUI="
set "INIT_ARGS="

:parse
if "%~1"=="" goto parsed
if /i "%~1"=="--with-gui" (
  set "WITH_GUI=1"
) else (
  if defined INIT_ARGS (
    set "INIT_ARGS=%INIT_ARGS% %1"
  ) else (
    set "INIT_ARGS=%1"
  )
)
shift
goto parse

:parsed
rem -P keeps the current folder off sys.path, so a planted clew\ or struct.py cannot run
call py -3 -P -c "%PROBE%" >nul 2>&1 && set "PY=py" && set "PYARG=-3"
for /f "delims=" %%P in ('where python 2^>nul') do call :try "%%P"
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do call :try "%%D\python.exe"

if not defined PY (
  echo [clew] 64-bit Python 3.11 or newer was not found.
  echo [clew] Install it, then run this file again:  winget install Python.Python.3.12
  set "RC=1"
  goto end
)

set "PYTHONPATH=%ROOT%"
call "%PY%" %PYARG% -P -X utf8 -m clew init %INIT_ARGS%
set "RC=%ERRORLEVEL%"

if "%RC%"=="0" if defined WITH_GUI (
  call "%PY%" %PYARG% -P -X utf8 "%ROOT%\tools\fetch_gui.py"
)

:end
rem keep the window open after a double click
if "%INIT_ARGS%"=="" if not defined WITH_GUI pause
exit /b %RC%

:try
if defined PY exit /b
set "CANDIDATE=%~1"
rem WindowsApps python.exe is a Microsoft Store alias, not a real Python
if not "%CANDIDATE:\WindowsApps\=%"=="%CANDIDATE%" exit /b
if not exist "%CANDIDATE%" exit /b
call "%CANDIDATE%" -P -c "%PROBE%" >nul 2>&1 && set "PY=%CANDIDATE%"
exit /b
