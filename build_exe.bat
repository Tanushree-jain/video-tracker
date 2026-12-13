@echo off
echo Step 1: building VideoTracker.exe, please wait...
py -m pip install pyinstaller
py -m PyInstaller --onefile --windowed --name VideoTracker --icon icon.ico --add-data "icon.ico;." video_tracker.py
if not exist dist\VideoTracker.exe goto fail
echo.
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% goto noinno
echo Step 2: building the installer...
%ISCC% installer.iss
echo.
echo Done. Share installer\VideoTrackerSetup.exe
goto end
:end
pause
