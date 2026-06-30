@echo off
chcp 65001 >nul
title Scout Generator - Inicializador
cd /d "%~dp0"

echo ============================================
echo   Scout Generator - subindo servidores
echo ============================================
echo.

REM --- Backend (FastAPI/uvicorn) em uma janela propria ---
start "Backend - Scout Generator (porta 8000)" cmd /k "cd /d "%~dp0backend" && call .venv\Scripts\activate && python -m uvicorn main:app --reload --port 8000"

REM --- Frontend (Vite/React) em outra janela ---
start "Frontend - Scout Generator (porta 5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev"

REM --- Aguarda subir e abre o navegador ---
echo Aguardando os servidores iniciarem...
timeout /t 10 /nobreak >nul
start "" http://localhost:5173

echo.
echo Pronto! Backend em http://localhost:8000  e  Frontend em http://localhost:5173
echo Para parar, feche as duas janelas que abriram.
echo Esta janela pode ser fechada.
pause
