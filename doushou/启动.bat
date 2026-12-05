@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"

set "PORT=8600"
if not "%~1"=="" set "PORT=%~1"
set "PYEXE="

if exist "%~dp0python.exe" set "PYEXE=%~dp0python.exe"
if not defined PYEXE if exist "E:\py311e\python.exe" set "PYEXE=E:\py311e\python.exe"

if not defined PYEXE (
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYEXE=py -3"
)
if not defined PYEXE (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)

if not defined PYEXE (
  echo [错误] 未找到可用的 Python 解释器：请安装 Python 3.11+，或使用内置环境 E:\py311e。
  pause
  exit /b 1
)

echo 解释器：%PYEXE%
echo 启动后请用浏览器打开：http://127.0.0.1:%PORT%/app/
start "" "http://127.0.0.1:%PORT%/app/"

%PYEXE% start.py %PORT%
pause