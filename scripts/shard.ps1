# Демо для захисту: «вимкнути живлення» одного шарда MongoDB і повернути його.
#   shard_off.bat  -> docker kill (як раптове вимкнення сервера, без коректного завершення)
#   shard_on.bat   -> docker start (сервер знову увімкнули; mongod відновлюється з журналу)
# Що показати на сайті поки шард вимкнений:
#   * «Стан системи»: shard2RS червоний (DOWN), запис у Mongo 0/с;
#   * Elasticsearch і Neo4j пишуть далі — у них свої черги;
#   * черга recipes.mongo у RabbitMQ росте (http://localhost:15672) — повідомлення чекають;
#   * після shard_on writer-mongo дописує все з черги, кількість документів наздоганяє.
param([ValidateSet("off", "on")][string]$Action = "off", [int]$Shard = 2)
Set-Location (Split-Path $PSScriptRoot -Parent)
$dockerHomes = @("$env:ProgramFiles\Docker\Docker", "$env:LOCALAPPDATA\Programs\DockerDesktop")
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    foreach ($h in $dockerHomes) {
        $exe = Get-ChildItem $h -Recurse -Filter docker.exe -Depth 4 -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($exe) { $env:Path = "$($exe.DirectoryName);$env:Path"; break }
    }
}
$service = "mongo-shard$Shard"
if ($Action -eq "off") {
    Write-Host "Вимикаю $service (docker kill — як вимкнення живлення)..." -ForegroundColor Yellow
    docker compose kill $service
} else {
    Write-Host "Вмикаю $service назад..." -ForegroundColor Green
    docker compose start $service
}
docker compose ps $service --format "{{.Name}}: {{.State}} ({{.Status}})"
Start-Sleep -Seconds 4
