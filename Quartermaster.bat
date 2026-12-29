@echo off
rem Double click: pair if needed, start, open the panel. With arguments: the quartermaster command.
title Quartermaster
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo The Python environment is missing. In this folder, run: uv sync
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -c "from quartermaster.launcher import main; raise SystemExit(main())" %*
