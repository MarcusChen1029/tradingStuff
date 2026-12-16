@echo off
cd /d "%~dp0"
start "candle-stats updater" /min cmd /c "python update.py || timeout 15"
start "" "web\index.html"
