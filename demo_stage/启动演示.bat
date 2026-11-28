@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动译席演示...
start "" http://127.0.0.1:8015/demo_player.html
python -m http.server 8015
