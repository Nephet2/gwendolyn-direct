@echo off
setlocal EnableExtensions
cd /d "%~dp0"
rem Starts Gwendolyn's language model with llama.cpp's llama-server.
rem Edit the two paths below, or set them in model_paths.cmd (one "set" line each; not shared by Git).
set "LLAMA_SERVER=%~dp0llama.cpp\llama-server.exe"
set "MODEL=%~dp0models\Gemma-4-12B-StyleTune.Q4_K_M.gguf"
rem Optional speculative drafter (only for llama.cpp builds that support --spec-type draft-mtp):
set "DRAFT="
if exist "%~dp0model_paths.cmd" call "%~dp0model_paths.cmd"

if not exist "%LLAMA_SERVER%" (
  echo llama-server.exe was not found at: %LLAMA_SERVER%
  echo See docs\MODEL_SERVER_SETUP.md, then edit START_MODEL.bat or create model_paths.cmd.
  pause
  exit /b 1
)
if not exist "%MODEL%" (
  echo The model file was not found at: %MODEL%
  echo See docs\MODEL_SERVER_SETUP.md.
  pause
  exit /b 1
)
set "EXTRA="
if defined DRAFT set "EXTRA=--model-draft "%DRAFT%" --spec-type draft-mtp --spec-draft-n-max 4"
echo Starting the model on http://127.0.0.1:8091 ... leave this window open.
"%LLAMA_SERVER%" -m "%MODEL%" --host 127.0.0.1 --port 8091 --alias gwendolyn ^
  -c 16384 -ngl 99 -fa on -ctk q8_0 -ctv q8_0 --parallel 1 --jinja --reasoning off ^
  --top-k 40 --top-p 0.95 --min-p 0.05 %EXTRA%
pause
