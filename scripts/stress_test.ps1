# Стрес-тест: генератор по черзі на кількох швидкостях, фонове читання 200/с,
# кожні 5 с знімаємо швидкості й черги, кожні 15 с — пробний пошук.
# Запуск: stress_test.bat (система вже має працювати після start.bat).
# Результат: logs\stress\stress_<дата>.csv (усі заміри) і stress_<дата>.txt (підсумок по кроках).
param(
    [string]$Rates = "500,1000,1500,2000,3000,5000",  # швидкості генератора по черзі, рецептів/с
    [int]$StepSec = 180,                               # скільки тримати кожну швидкість, секунд
    [int]$ReadRate = 200                               # фонове читання, читань/с
)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Host.UI.RawUI.WindowTitle = "DB_kursova — стрес-тест"
$base = "http://127.0.0.1:8000"
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
$dir = Join-Path (Get-Location) "logs\stress"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$csv = Join-Path $dir "stress_$stamp.csv"
$txt = Join-Path $dir "stress_$stamp.txt"
$queries = @("chicken soup","garlic pasta","chocolate cake","beef stew","apple pie","tomato salad","banana bread",
             "pork chops","lemon cookies","rice pudding","fish tacos","mushroom risotto","pumpkin soup",
             "cheese omelette","spinach lasagna","carrot cake","shrimp curry","potato salad","oatmeal muffins",
             "turkey chili","peach cobbler","corn bread","bean burrito","honey glazed ham","berry smoothie")
$qi = 0

function Say($t) { $line = "$(Get-Date -Format 'HH:mm:ss') $t"; Write-Host $line; Add-Content -Path $txt -Value $line -Encoding UTF8 }
function Median($a) { if (-not $a -or $a.Count -eq 0) { return $null }; $s = $a | Sort-Object; $s[[int][math]::Floor(($s.Count - 1) / 2)] }
function P90($a) { if (-not $a -or $a.Count -eq 0) { return $null }; $s = $a | Sort-Object; $s[[int][math]::Floor(($s.Count - 1) * 0.9)] }
function Avg($a) { if (-not $a -or $a.Count -eq 0) { return $null }; [math]::Round(($a | Measure-Object -Average).Average, 0) }

# ---------- машина
Say "=== стрес-тест, кроки: $Rates рецептів/с по $StepSec с, читання $ReadRate/с"
try {
    $cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
    $ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
    Say "машина: $cpu, RAM $ram ГБ, логічних ядер $env:NUMBER_OF_PROCESSORS"
} catch { Say "машина: не вдалося визначити" }
try {
    $di = docker info --format "{{.NCPU}} CPU, {{.MemTotal}} байт" 2>$null
    Say "Docker: $di"
} catch { }

# ---------- система працює?
try { Invoke-RestMethod "$base/api/stats" -TimeoutSec 10 | Out-Null }
catch { Say "СТОП: сайт $base не відповідає. Спочатку start.bat."; Read-Host "Enter — закрити"; exit 1 }

"time,step_rate,published_rps,mongo_rps,es_rps,neo4j_rps,read_rps,q_mongo,q_es,q_neo4j,search_client_ms,search_es_ms,search_cache,error" |
    Out-File -FilePath $csv -Encoding UTF8

# фонове читання (другий слайдер)
try { Invoke-WebRequest "$base/ui/reader" -Method Post -Body @{ rate = $ReadRate; running = "1" } -UseBasicParsing -TimeoutSec 10 | Out-Null; Say "читання $ReadRate/с увімкнено" }
catch { Say "не вдалося увімкнути читання: $($_.Exception.Message)" }

$all = @()
foreach ($r in ($Rates -split ",")) {
    $rate = [int]$r.Trim()
    try {
        $body = @{ rate_per_sec = $rate; running = $true } | ConvertTo-Json
        $set = Invoke-RestMethod "$base/api/generator" -Method Put -Body $body -ContentType "application/json" -TimeoutSec 10
        Say "--- крок $rate/с (генератор прийняв: $($set.rate_per_sec)/с)"
    } catch { Say "--- крок ${rate}/с: не вдалося задати швидкість: $($_.Exception.Message)" }

    $t0 = Get-Date; $n = 0
    $pub = @(); $mo = @(); $es = @(); $ne = @(); $rd = @(); $qmax = 0; $sCli = @(); $sEs = @(); $errs = 0
    while (((Get-Date) - $t0).TotalSeconds -lt $StepSec) {
        $n++
        $row = [ordered]@{ time = (Get-Date -Format "HH:mm:ss"); step_rate = $rate; published_rps = ""; mongo_rps = ""; es_rps = ""; neo4j_rps = "";
                           read_rps = ""; q_mongo = ""; q_es = ""; q_neo4j = ""; search_client_ms = ""; search_es_ms = ""; search_cache = ""; error = "" }
        try {
            $s = Invoke-RestMethod "$base/api/stats" -TimeoutSec 10
            $row.published_rps = [math]::Round($s.published_rps, 0)
            $row.mongo_rps = [math]::Round($s.saved_rps.mongo, 0); $row.es_rps = [math]::Round($s.saved_rps.es, 0); $row.neo4j_rps = [math]::Round($s.saved_rps.neo4j, 0)
            $row.read_rps = [math]::Round($s.read_rps, 0)
            $row.q_mongo = $s.queue_depths.'recipes.mongo'; $row.q_es = $s.queue_depths.'recipes.es'; $row.q_neo4j = $s.queue_depths.'recipes.neo4j'
            # перші 30 с кроку — розгін, у підсумок не беремо
            if (((Get-Date) - $t0).TotalSeconds -ge 30) {
                $pub += $row.published_rps; $mo += $row.mongo_rps; $es += $row.es_rps; $ne += $row.neo4j_rps; $rd += $row.read_rps
            }
            foreach ($q in @($row.q_mongo, $row.q_es, $row.q_neo4j)) { if ($q -ne $null -and [int]$q -gt $qmax) { $qmax = [int]$q } }
        } catch { $row.error = "stats: " + $_.Exception.Message; $errs++ }
        if ($n % 3 -eq 0) {
            $q = $queries[$qi % $queries.Count]; $qi++
            try {
                $sw = [System.Diagnostics.Stopwatch]::StartNew()
                $res = Invoke-RestMethod "$base/api/search?q=$([uri]::EscapeDataString($q))" -TimeoutSec 30
                $sw.Stop()
                $row.search_client_ms = $sw.ElapsedMilliseconds; $row.search_es_ms = [math]::Round($res.took_ms, 0); $row.search_cache = $res.from_cache
                if (-not $res.from_cache) { $sCli += $sw.ElapsedMilliseconds; $sEs += [math]::Round($res.took_ms, 0) }
            } catch { $row.error += " search: " + $_.Exception.Message; $errs++ }
        }
        $row.error = ($row.error -replace ",", ";")
        ($row.Values -join ",") | Add-Content -Path $csv -Encoding UTF8
        Write-Host ("  {0}  публ {1,5}  mongo {2,5}  es {3,5}  neo4j {4,5}  читання {5,4}  черги {6}/{7}/{8}" -f `
            $row.time, $row.published_rps, $row.mongo_rps, $row.es_rps, $row.neo4j_rps, $row.read_rps, $row.q_mongo, $row.q_es, $row.q_neo4j)
        Start-Sleep -Seconds 5
    }
    $line = "підсумок $rate/с: публікація $(Avg $pub), MongoDB $(Avg $mo), ES $(Avg $es), Neo4j $(Avg $ne), читання $(Avg $rd) (середнє/с без перших 30 с); " +
            "найдовша черга $qmax; пошук без кешу: медіана $(Median $sCli) мс, p90 $(P90 $sCli) мс (сайт), ES $(Median $sEs) мс; помилок $errs"
    Say $line
    $all += $line
}

# ---------- зупинка
try {
    Invoke-RestMethod "$base/api/generator" -Method Put -Body (@{ rate_per_sec = 10; running = $false } | ConvertTo-Json) -ContentType "application/json" -TimeoutSec 10 | Out-Null
    Invoke-WebRequest "$base/ui/reader" -Method Post -Body @{ rate = 10; running = "0" } -UseBasicParsing -TimeoutSec 10 | Out-Null
    Say "генератор і читання зупинено"
} catch { Say "не вдалося зупинити генератор: зупини на сайті" }
Say "=== готово. Файли: $csv і $txt"
Read-Host "Enter — закрити"
