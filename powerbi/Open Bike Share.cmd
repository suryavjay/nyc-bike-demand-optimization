@echo off
setlocal
where py >nul 2>&1
if errorlevel 1 (
  python "%~dp0open_project.py"
) else (
  py -3 "%~dp0open_project.py"
)
if errorlevel 1 (
  echo Please check Python and the processed CSVs. See the Power BI README.
  pause
  exit /b 1
)
