@echo off
rem Puts an "Illume Reel Studio" shortcut on your Desktop.
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Illume Reel Studio.lnk'); $s.TargetPath='%~dp0run_app.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo Done. Look for "Illume Reel Studio" on your Desktop.
pause
