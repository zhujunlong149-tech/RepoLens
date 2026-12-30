@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" call setup.bat
if not exist "%PY%" exit /b 1
"%PY%" -m pip install --only-binary=:all: diskcache==5.6.4 --disable-pip-version-check
if errorlevel 1 goto failure
"%PY%" -m pip install --only-binary=:all: --no-deps --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.18 --disable-pip-version-check
if errorlevel 1 goto failure
"%PY%" -c "import llama_cpp; llama_cpp.llama_backend_init()"
if errorlevel 1 goto failure
"%PY%" -X utf8 install_chat.py
if errorlevel 1 goto failure
echo Restart RepoLens to use local Qwen.
pause
exit /b 0
:failure
echo Local chat installation failed. You can retry this script.
pause
exit /b 1
