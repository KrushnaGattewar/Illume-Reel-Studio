@echo off
rem Starts Illume Reel Studio. Double-click, or run from the project folder.
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
echo Make sure Ollama is running (the llama icon in the system tray). Run check_system.bat if anything fails.
python app.py
pause
