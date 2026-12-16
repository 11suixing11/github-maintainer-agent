param(
    [string]$Repository = '',
    [int]$Port = 8787,
    [ValidateSet('zh', 'en')][string]$Language = 'zh',
    [string]$InstallDirectory = (Join-Path $HOME 'pr-reader')
)

$ErrorActionPreference = 'Stop'

function Test-RepositoryName([string]$Value) {
    if ($Value -cnotmatch '^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}$') {
        return $false
    }
    $RepositoryName = $Value.Split('/')[1]
    return $RepositoryName -cne '.' -and $RepositoryName -cne '..'
}

function ConvertTo-EnvironmentFile([string]$AccessToken, [string[]]$Repositories, [string]$SelectedLanguage, [int]$SelectedPort) {
    return @(
        "GH_TOKEN=$AccessToken"
        "PR_READER_REPOSITORIES=$($Repositories -join ',')"
        "PR_READER_LANGUAGE=$SelectedLanguage"
        'PR_READER_INTERVAL_SECONDS=300'
        'PR_READER_MAX_PER_CYCLE=1'
        "PR_READER_PORT=$SelectedPort"
        'CODEX_VERSION=0.177.4'
    ) -join "`n"
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Install Docker Desktop first: https://docs.docker.com/desktop/setup/install/windows-install/'
}
& docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker Compose is unavailable. Update or install Docker Desktop.'
}
& docker info --format '{{.OSType}}' 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Start Docker Desktop and wait until its engine is ready, then rerun this command.'
}

if (-not $Repository) {
    $Repository = Read-Host 'Repository to monitor (OWNER/REPO, or comma-separated repositories)'
}
$Repositories = @($Repository.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Select-Object -Unique)
if ($Repositories.Count -eq 0 -or @($Repositories | Where-Object { -not (Test-RepositoryName $_) }).Count -gt 0) {
    throw 'Enter valid github.com repositories in OWNER/REPOSITORY format.'
}

if ($Port -lt 1 -or $Port -gt 65535) {
    throw 'Choose a local port between 1 and 65535.'
}

$TokenSecure = Read-Host 'GitHub Fine-grained Token（目标仓库 Pull requests 设为 Read-only，建议 Checks 也设为 Read-only）' -AsSecureString
$TokenPointer = [IntPtr]::Zero
$Token = ''
try {
    $TokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($TokenSecure)
    $Token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($TokenPointer)
} finally {
    if ($TokenPointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($TokenPointer)
    }
}
if ($Token -cnotmatch '^[A-Za-z0-9_]+$') {
    throw 'The token is empty or has an unexpected format. Create a GitHub fine-grained personal access token.'
}

$InstallDirectory = [IO.Path]::GetFullPath($InstallDirectory)
if (Test-Path -LiteralPath $InstallDirectory) {
    throw "Installation directory already exists: $InstallDirectory. Move it aside or choose -InstallDirectory."
}

$TemporaryRoot = Join-Path ([IO.Path]::GetTempPath()) ('pr-reader-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $TemporaryRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $InstallDirectory) | Out-Null
try {
    $Archive = Join-Path $TemporaryRoot 'source.zip'
    $Expanded = Join-Path $TemporaryRoot 'source'
    Invoke-WebRequest -Uri 'https://github.com/11suixing11/github-maintainer-agent/archive/refs/heads/main.zip' -OutFile $Archive
    Expand-Archive -LiteralPath $Archive -DestinationPath $Expanded
    $SourceDirectory = Get-ChildItem -LiteralPath $Expanded -Directory | Select-Object -First 1
    if (-not $SourceDirectory -or -not (Test-Path -LiteralPath (Join-Path $SourceDirectory.FullName 'docker-compose.yml'))) {
        throw 'The downloaded GitHub archive did not contain the Docker deployment files.'
    }
    Move-Item -LiteralPath $SourceDirectory.FullName -Destination $InstallDirectory
} finally {
    $TemporaryFullPath = [IO.Path]::GetFullPath($TemporaryRoot)
    $SystemTempFullPath = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
    if ($TemporaryFullPath.StartsWith($SystemTempFullPath, [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $TemporaryFullPath -Recurse -Force -ErrorAction SilentlyContinue
    }
}

New-Item -ItemType Directory -Path (Join-Path $InstallDirectory 'data') | Out-Null
$Token = $Token.Replace("`r", '').Replace("`n", '')
$Environment = ConvertTo-EnvironmentFile -AccessToken $Token -Repositories $Repositories -SelectedLanguage $Language -SelectedPort $Port
Set-Content -LiteralPath (Join-Path $InstallDirectory '.env') -Value $Environment -Encoding utf8NoBOM -NoNewline
$Token = $null
$Environment = $null
$TokenSecure.Dispose()
Set-Location -LiteralPath $InstallDirectory

Write-Host 'Building the PR Reader image. The first build downloads Docker base packages and may take a few minutes.'
& docker compose build --pull pr-reader
if ($LASTEXITCODE -ne 0) {
    throw "Docker image build failed. Setup files are in $InstallDirectory."
}

Write-Host 'Signing in to Codex. Complete the official device login in your browser.'
& docker compose run --rm --interactive --tty pr-reader auth-codex
if ($LASTEXITCODE -ne 0) {
    throw "Codex sign-in failed. Fix it with: cd '$InstallDirectory'; docker compose run --rm -it pr-reader auth-codex"
}

Write-Host 'Starting the self-hosted PR Reader. GitHub credentials stay on this computer.'
& docker compose up --detach
if ($LASTEXITCODE -ne 0) {
    throw "Container startup failed. Inspect logs with: cd '$InstallDirectory'; docker compose logs"
}

$InboxUrl = "http://127.0.0.1:$Port"
$Running = $false
for ($Attempt = 0; $Attempt -lt 15; $Attempt++) {
    $RunningServices = @(& docker compose ps --status running --services 2>$null)
    if ($LASTEXITCODE -eq 0 -and $RunningServices -contains 'pr-reader') {
        $Running = $true
        break
    }
    Start-Sleep -Seconds 2
}
if (-not $Running) {
    & docker compose ps
    throw "PR Reader container is not running. Inspect logs with: cd '$InstallDirectory'; docker compose logs"
}

$Ready = $false
for ($Attempt = 0; $Attempt -lt 15; $Attempt++) {
    try {
        Invoke-WebRequest -Uri "$InboxUrl/api/prs" -UseBasicParsing -TimeoutSec 3 | Out-Null
        $Ready = $true
        break
    } catch {
        Start-Sleep -Seconds 2
    }
}
if (-not $Ready) {
    & docker compose ps
    & docker compose logs --tail 50
    throw "PR Reader did not become ready. Inspect logs with: cd '$InstallDirectory'; docker compose logs"
}

Write-Host "PR Reader inbox: $InboxUrl"
Write-Host "Data and local settings: $InstallDirectory"
Start-Process $InboxUrl
