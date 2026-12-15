@echo off
rem Search the lecture transcripts and play the matching moments. Close this window to stop.
rem   Set VENVS to the folder holding your virtualenvs (default: %USERPROFILE%\.venvs).
if "%VENVS%"=="" set VENVS=%USERPROFILE%\.venvs
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
rem First-time setup of this environment: see requirements-search.txt
"%VENVS%\lecture-search\Scripts\python.exe" lecture_search.py
pause
