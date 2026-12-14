# Зупинка всього проєкту. Викликається з stop.bat. Дані в томах зберігаються.
Set-Location (Split-Path $PSScriptRoot -Parent)
Write-Host "Зупиняю сервіси і бази (дані зберігаються)..."
docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile app stop
Write-Host "Готово." -ForegroundColor Green
Read-Host "Enter — закрити"
