@echo off
title Mecha-Orchestra Studio v3.2-voice-cast (Porta 8080)
cd /d C:\DEV\GITHUB\MECHA-ORCHESTRA

echo [1/3] Encerrando servidor antigo na porta 8080 (se houver)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=(Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue).OwningProcess; if($p){ Stop-Process -Id $p -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2; Write-Host ('Processo encerrado: ' + $p) } else { Write-Host 'Nenhum listener na 8080.' }"

echo [2/3] Iniciando servidor NOVO (venv) em http://127.0.0.1:8080 ...
echo     Aguarde a linha "Application startup complete" e entao abra/recarregue o navegador.
"%CD%\venv\Scripts\python.exe" app.py
pause
