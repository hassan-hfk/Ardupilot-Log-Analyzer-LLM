@echo off
title ArduPilot Flight Log Analyzer — LLM Edition

echo ============================================================
echo  ArduPilot Flight Log Analyzer — LLM Edition
echo ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install from https://python.org
    pause & exit /b 1
)

echo [1/3] Installing Python dependencies...
pip install pandas numpy matplotlib reportlab --quiet
pip install tkinterdnd2 --quiet 2>nul

echo [2/3] Checking Ollama...
ollama --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo  ** OLLAMA NOT FOUND **
    echo  For LLM features, install Ollama from: https://ollama.com
    echo  Then run:  ollama pull llama3.1:8b
    echo.
    echo  The app will still work — sensor plots, anomaly detection,
    echo  PDF/HTML/CSV export all work without LLM.
    echo.
) else (
    echo  Ollama found.
    echo  If you haven't pulled a model yet, run: ollama pull llama3.1:8b
)

echo [3/3] Starting application...
echo.
python "%~dp0main.py"

if errorlevel 1 ( echo. & echo App exited with error. & pause )
