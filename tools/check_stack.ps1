[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LocalConfig = Join-Path $PSScriptRoot 'triage_config.json'
$ExampleConfig = Join-Path $PSScriptRoot 'triage_config.example.json'
$ConfigPath = if (Test-Path $LocalConfig) { $LocalConfig } else { $ExampleConfig }
$TriageScript = Join-Path $PSScriptRoot 'local_ollama_triage.py'

Write-Host "=== Hybrid Agent Stack Health Check (Windows) ==="

if (-not (Test-Path $ConfigPath)) {
    Write-Host "[FAIL] Missing triage config at $ConfigPath"
    exit 1
}

try {
    $cfg = Get-Content -Path $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
    Write-Host "[OK]   Loaded config: $ConfigPath"
} catch {
    Write-Host "[FAIL] Failed to parse ${ConfigPath}: $($_.Exception.Message)"
    exit 1
}

$ollamaUrl = if ($cfg.ollama_url) { $cfg.ollama_url.TrimEnd('/') } else { 'http://127.0.0.1:11434' }
$defaultProfile = if ($cfg.default_profile) { $cfg.default_profile } else { 'small' }
$failCount = 0

# 1. Ollama API + Configured Models
try {
    $tags = Invoke-RestMethod -Uri "$ollamaUrl/api/tags" -TimeoutSec 3
    $installed = @($tags.models | ForEach-Object { $_.name })
    Write-Host "[OK]   Ollama API reachable ($ollamaUrl) - $($installed.Count) model(s)"
    foreach ($prop in $cfg.profiles.PSObject.Properties) {
        $modelName = $prop.Value.model
        if ($installed -contains $modelName) {
            Write-Host "[OK]   Profile '$($prop.Name)' model present: $modelName"
        } else {
            Write-Host "[WARN] Profile '$($prop.Name)' model missing: $modelName (run: ollama pull $modelName)"
        }
    }
} catch {
    Write-Host "[WARN] Ollama API unreachable at $ollamaUrl ($($_.Exception.Message))"
}

# 2. GPU Contention Scan + RAM Availability
$gpuBusy = @()
foreach ($procName in @($cfg.gpu_heavy_processes)) {
    if (-not $procName) { continue }
    $base = [System.IO.Path]::GetFileNameWithoutExtension($procName)
    if (Get-Process -Name $base -ErrorAction SilentlyContinue) {
        $gpuBusy += $procName
    }
}

foreach ($portItem in @($cfg.gpu_busy_ports)) {
    $pHost = if ($portItem.host) { $portItem.host } else { '127.0.0.1' }
    $pPort = [int]$portItem.port
    $pName = if ($portItem.name) { $portItem.name } else { "port-$pPort" }
    $connected = $false
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect($pHost, $pPort, $null, $null)
        if ($iar.AsyncWaitHandle.WaitOne(150, $false) -and $client.Connected) {
            $connected = $true
        }
        $client.Close()
    } catch {}
    if ($connected) {
        $gpuBusy += "$pName (${pHost}:${pPort})"
    }
}

if ($gpuBusy.Count -eq 0) {
    Write-Host "[OK]   GPU clear (no configured heavy GPU apps active)"
} else {
    Write-Host "[WARN] GPU busy with: $($gpuBusy -join ', ')"
}

$os = Get-CimInstance Win32_OperatingSystem
$freeRamGb = [math]::Round(($os.FreePhysicalMemory * 1KB) / 1GB, 2)
$totalRamGb = [math]::Round(($os.TotalVisibleMemorySize * 1KB) / 1GB, 2)
$ramStates = @()
foreach ($prop in $cfg.profiles.PSObject.Properties) {
    $minRam = [double]$prop.Value.min_free_ram_gb
    $state = if ($freeRamGb -ge $minRam) { 'OK' } else { 'LOW' }
    $ramStates += "$($prop.Name)=$state"
}
Write-Host "[OK]   RAM: $freeRamGb GiB free / $totalRamGb GiB total (CPU fallback: $($ramStates -join ', '))"

# 3. RULES.md Line Count (<= 100)
$ruleCandidates = @(
    (Join-Path $RepoRoot 'RULES.md'),
    (Join-Path $RepoRoot '.ai_orchestrator\RULES.md'),
    (Join-Path $RepoRoot 'CLAUDE.md'),
    (Join-Path $RepoRoot 'templates\RULES.template.md')
)
$rulesPath = $ruleCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($rulesPath) {
    $ruleLines = (Get-Content -Path $rulesPath -Encoding UTF8).Count
    if ($ruleLines -le 100) {
        Write-Host "[OK]   Rules line count ($rulesPath): $ruleLines / 100"
    } else {
        Write-Host "[FAIL] Rules file exceeds 100 lines ($rulesPath): $ruleLines"
        $failCount++
    }
} else {
    Write-Host "[WARN] No RULES.md, CLAUDE.md, or RULES.template.md found"
}

# 4. local_ollama_triage.py Dry-Run Smoke Test
if (Test-Path $TriageScript) {
    $dryOut = & python $TriageScript --config $ConfigPath --model $defaultProfile --task summary --dry-run 2>&1
    if ($LASTEXITCODE -eq 0 -and ($dryOut -match '"keep_alive":\s*0')) {
        Write-Host "[OK]   local_ollama_triage.py --dry-run exited 0 with keep_alive=0"
    } else {
        Write-Host "[FAIL] local_ollama_triage.py --dry-run failed (exit=$LASTEXITCODE): $dryOut"
        $failCount++
    }
} else {
    Write-Host "[FAIL] Missing $TriageScript"
    $failCount++
}

# 5. NotebookLM MCP / uvx Availability
$uvxCmd = Get-Command uvx -ErrorAction SilentlyContinue
if ($uvxCmd) {
    Write-Host "[OK]   uvx found: $($uvxCmd.Source)"
} else {
    Write-Host "[WARN] uvx not found on PATH (install uv from https://docs.astral.sh/uv/ for notebooklm-mcp-cli)"
}

$nlmCmd = Get-Command notebooklm-mcp -ErrorAction SilentlyContinue
if ($nlmCmd) {
    Write-Host "[OK]   notebooklm-mcp binary found: $($nlmCmd.Source)"
} else {
    Write-Host "[INFO] notebooklm-mcp not installed globally (runs via uvx --from notebooklm-mcp-cli==0.16.10 notebooklm-mcp)"
}

$VerifyMcpScript = Join-Path $PSScriptRoot 'verify_mcp_tools.py'
$McpSnippet = Join-Path $RepoRoot 'templates\mcp_config.snippet.json'
if ($uvxCmd -and (Test-Path $VerifyMcpScript) -and (Test-Path $McpSnippet)) {
    $mcpOut = & python $VerifyMcpScript --config $McpSnippet 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host $mcpOut
    } else {
        Write-Host "[FAIL] MCP 5-tool verification failed (exit=${LASTEXITCODE}): $mcpOut"
        $failCount++
    }
} elseif (Test-Path $VerifyMcpScript) {
    Write-Host "[INFO] Skipping live MCP 5-tool verification (uvx or templates/mcp_config.snippet.json missing)"
}

if ($failCount -gt 0) {
    Write-Host "`nHealth check completed with $failCount failure(s)."
    exit 1
}
Write-Host "`nHealth check complete."
exit 0
