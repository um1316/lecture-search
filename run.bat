@echo off
rem Runs the lecture downloader with its own Python environment.
rem   Set VENVS to the folder holding your virtualenvs (default: %USERPROFILE%\.venvs).
rem To rebuild that environment:
rem   uv venv --python 3.12 %VENVS%\moodle-script
rem   uv pip install --python %VENVS%\moodle-script\Scripts\python.exe -r requirements.txt
if "%VENVS%"=="" set VENVS=%USERPROFILE%\.venvs
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
rem In "manual" downloader mode (the default) the first step just prints where to
rem place your files — no university site, no credentials needed. See ingest.py.
"%VENVS%\moodle-script\Scripts\python.exe" update_cookies_and_run_moodle_dl.py
echo.
echo ===== Updating NotebookLM notebooks =====
"%VENVS%\moodle-script\Scripts\python.exe" build_notebooks.py
echo.
echo ===== Preparing new lectures and homework for search =====
"%VENVS%\lecture-search\Scripts\python.exe" prepare.py
pause
