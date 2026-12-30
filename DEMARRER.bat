@echo off
cd /d "%~dp0"
title SHAKS MAX SCHOOL MANAGER
where python >nul 2>nul
if %errorlevel%==0 (
  python run.py
) else (
  py run.py
)
pause
