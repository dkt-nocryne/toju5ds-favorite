@echo off
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 main_gui.pyw
) else (
  python main_gui.pyw
)
if errorlevel 1 pause
