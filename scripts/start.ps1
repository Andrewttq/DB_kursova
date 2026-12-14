# Запуск усього проєкту: бази, дані, сервіси. Викликається з start.bat
# (або з start_replicas.bat — тоді кожен шард MongoDB має ще 2 копії, завдання 15').
param([switch]$Replicas)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Host.UI.RawUI.WindowTitle = "DB_kursova — запуск"

# Вимикаємо QuickEdit: інакше клік мишкою у вікно ставить консоль на паузу ("Select").
try {
    Add-Type -Namespace Win32 -Name Con -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern System.IntPtr GetStdHandle(int h);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(System.IntPtr h, out uint m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(System.IntPtr h, uint m);
"@
    $h = [Win32.Con]::GetStdHandle(-10); $m = 0
    if ([Win32.Con]::GetConsoleMode($h, [ref]$m)) { [void][Win32.Con]::SetConsoleMode($h, [uint32](($m -band 4294967231) -bor 0x80)) }
} catch { }

function Fail($msg) {
    Write-Host " ! $msg" -ForegroundColor Red
    Read-Host "Enter — закрити"
    exit 1
}

function Wait-Until($seconds, [scriptblock]$check) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        if (& $check) { return $true }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Get-MongoCount {
    $n = docker compose exec -T mongos mongosh --quiet --eval "db.getSiblingDB('recipes').recipes.estimatedDocumentCount()" 2>$null
    try { [int]($n | Select-Object -Last 1) } catch { 0 }
}

function Get-EsCount {
    try { (Invoke-RestMethod "http://127.0.0.1:9200/recipes/_count" -TimeoutSec 5).count }
    catch { 0 }
}

Write-Host ""
Write-Host " ==== Кулінарні рецепти та шеф-кухарі ====" -ForegroundColor Cyan
Write-Host ""

# ---------- 1. Docker
Write-Host "[1/5] Перевіряю Docker..."
# Docker Desktop буває встановлений для всіх (Program Files) або лише для користувача
# (AppData\Local\Programs). Якщо команди docker немає в PATH — шукаємо її там самі.
$dockerHomes = @("$env:ProgramFiles\Docker\Docker", "$env:LOCALAPPDATA\Programs\DockerDesktop")
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    foreach ($h in $dockerHomes) {
        $exe = Get-ChildItem $h -Recurse -Filter docker.exe -Depth 4 -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($exe) { $env:Path = "$($exe.DirectoryName);$env:Path"; break }
    }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Не знайдено docker. Встанови Docker Desktop." }
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "      Docker не запущений, стартую Docker Desktop..."
    $desktop = $dockerHomes | ForEach-Object { Join-Path $_ "Docker Desktop.exe" } |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($desktop) { Start-Process $desktop }
    $ok = Wait-Until 180 { docker info *> $null; $LASTEXITCODE -eq 0 }
    if (-not $ok) { Fail "Docker так і не запустився. Запусти Docker Desktop вручну." }
}
Write-Host "      ok"

# Якщо репліки вже колись вмикали, вмикаємо їх і зараз: інакше в replica set кожного
# шарда буде 1 живий вузол із 3, більшості немає, і запис у Mongo зупиниться.
if (-not $Replicas -and (docker volume ls -q | Select-String "shard1b-data")) {
    Write-Host " Репліки вже створені раніше — запускаю з ними." -ForegroundColor Yellow
    $Replicas = $true
}

# Які compose-файли використовуємо: основний, а з -Replicas ще й файл реплік.
$files = @("-f", "docker-compose.yml")
if ($Replicas) { $files += @("-f", "docker-compose.replicas.yml") }

# ---------- 1b. Образи сервісів збираємо ДО старту баз.
# Збирання 5 образів паралельно, коли всі бази вже працюють, — пік пам'яті: на ноутбуці
# з лімітом Docker ~4 ГБ движок Docker на цьому падав. Без змін у коді це кілька секунд (кеш).
Write-Host "      збираю образи сервісів (якщо код не змінювався — швидко)..."
docker compose @files --profile app build
if ($LASTEXITCODE -ne 0) { Fail "Не вдалося зібрати образи сервісів. Подивись вивід вище." }

# ---------- 2. Бази даних і брокер
Write-Host "[2/5] Піднімаю кластер MongoDB (3 шарди), Redis, Elasticsearch, Neo4j, RabbitMQ..."
$dbServices = @("mongo-cfg", "mongo-shard1", "mongo-shard2", "mongo-shard3", "mongos",
                "redis", "elasticsearch", "neo4j", "rabbitmq")
if ($Replicas) {
    $dbServices += @("mongo-shard1b", "mongo-shard1c", "mongo-shard2b", "mongo-shard2c",
                     "mongo-shard3b", "mongo-shard3c")
}
docker compose @files up -d --wait @dbServices
if ($LASTEXITCODE -ne 0) { Fail "Щось не піднялось. Подивись: docker compose ps" }
Write-Host "      налаштовую кластер MongoDB (шарди, ключ шардування)..."
docker compose @files run --rm mongo-init
if ($LASTEXITCODE -ne 0) { Fail "Кластер MongoDB не налаштувався. Подивись: docker compose logs mongos" }
if ($Replicas) {
    Write-Host "      додаю по 2 копії кожного шарда (реплікація)..."
    docker compose @files run --rm mongo-replicas
}

# ---------- 3. Дані (лише якщо індекс порожній)
Write-Host "[3/5] Перевіряю дані..."
function Test-Es {
    try { Invoke-RestMethod "http://127.0.0.1:9200/_cluster/health" -TimeoutSec 5 | Out-Null; $true }
    catch { $false }
}
$esUp = Wait-Until 30 { Test-Es }
if (-not $esUp) {
    # ES живий усередині контейнера, але порт 9200 з Windows «завис» — пересоздаємо контейнер
    Write-Host "      ES не відповідає з Windows, перезапускаю контейнер elasticsearch..." -ForegroundColor Yellow
    docker compose up -d --force-recreate --wait elasticsearch
    $esUp = Wait-Until 120 { Test-Es }
}
if (-not $esUp) { Fail "Порт 9200 так і не відповідає. Перезапусти Docker Desktop (іконка кита в треї -> Restart) і запусти start.bat ще раз." }
# Python-середовище для скриптів завантаження: усі пакети workspace (ingest + writer + query).
# Без --all-packages на чистому клоні в .venv немає pymongo і load_mongo.py падає.
uv sync --all-packages --quiet
if ($LASTEXITCODE -ne 0) { Fail "uv sync не вдався (чи встановлено uv? https://docs.astral.sh/uv/)" }
$mongoCount = Get-MongoCount
if ($mongoCount -eq 0) {
    Write-Host "      MongoDB порожня — завантажую 20000 рецептів..."
    uv run python scripts/load_mongo.py --limit 20000
    if ($LASTEXITCODE -ne 0) { Fail "Не вдалося завантажити дані (чи лежить data\RAW_recipes.csv?)" }
}
if ($mongoCount -eq 0 -or (Get-EsCount) -eq 0) {
    Write-Host "      будую пошуковий індекс Elasticsearch і граф Neo4j з MongoDB (1–3 хв)..."
    $env:ES_URL = "http://127.0.0.1:9200"
    uv run --package writer-service python scripts/reindex_from_mongo.py --es --neo4j
    if ($LASTEXITCODE -ne 0) { Fail "Переіндексація не вдалась." }
} else {
    Write-Host "      у MongoDB вже $mongoCount рецептів, пропускаю завантаження"
}

# ---------- 4. Сервіси
# Генератор і фонове читання після запуску завжди зупинені: швидкість і «Старт» задаються
# на сайті. Інакше після перезапуску вони продовжили б із тією швидкістю, що була (ключі в Redis).
docker compose @files exec -T redis redis-cli HSET ingest:config running 0 | Out-Null
docker compose @files exec -T redis redis-cli HSET reader:config running 0 | Out-Null
Write-Host "[4/5] Запускаю query, 3 writer-и, ingest..."
docker compose @files --profile app up -d
if ($LASTEXITCODE -ne 0) { Fail "Сервіси не запустились. Подивись: docker compose --profile app logs" }

# ---------- 5. Чекаю сайт і відкриваю
Write-Host "[5/5] Чекаю http://localhost:8000 ..."
$ok = Wait-Until 120 {
    try { Invoke-WebRequest "http://127.0.0.1:8000/" -UseBasicParsing -TimeoutSec 3 | Out-Null; $true }
    catch { $false }
}
if (-not $ok) { Fail "Сайт не відповідає. Логи: docker compose logs query-service" }
# «Розігріваємо» Elasticsearch: перший пошук після старту йде ~2 с, наступні — десятки мс.
# Робимо цей перший запит самі, щоб на демо пошук одразу був швидким.
foreach ($q in @("chicken", "garlic pasta", "chocolate cake")) {
    try { Invoke-RestMethod "http://127.0.0.1:9200/recipes/_search?q=$q&size=10" -TimeoutSec 15 | Out-Null } catch { }
}
Start-Process "http://localhost:8000"

Write-Host ""
Write-Host " Готово!" -ForegroundColor Green
Write-Host "   сайт ............ http://localhost:8000"
Write-Host "   RabbitMQ ........ http://localhost:15672   (guest / guest)"
Write-Host "   Neo4j ........... http://localhost:7474    (neo4j / change-me)"
Write-Host ""
if (-not $Replicas) {
    Write-Host " Реплікація вимкнена. Увімкнути: start_replicas.bat"
    Write-Host ""
}
Write-Host " Зупинити все — stop.bat"
Read-Host "Enter — закрити це вікно (сервіси продовжать працювати)"
