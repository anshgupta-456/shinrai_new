@echo off
rem SHINRAI-START.cmd - double-click to start everything: the GPU box's model plane and agent runtimes, the
rem tunnel to it, and the laptop side (GBrain, Core, the web UI). Safe to run again: a port that already
rem answers is left alone.
rem
rem   SHINRAI-START.cmd            start everything
rem   SHINRAI-START.cmd status     one table of every port
rem   SHINRAI-START.cmd stop       stop the laptop side (the GPU box is left running)
rem
rem The work is done by ops\shinrai-laptop-plane-up.sh (the one command); see ops\shinrai-start.ps1.
setlocal
set "MODE=%~1"
if "%MODE%"=="" set "MODE=up"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0ops\shinrai-start.ps1" -Mode %MODE%
set "RC=%ERRORLEVEL%"
echo.
if "%SHINRAI_START_NO_PAUSE%"=="" pause
exit /b %RC%
