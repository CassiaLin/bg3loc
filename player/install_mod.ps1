#Requires -Version 5.1
# Player mode: download the ready-made mod PAK from GitHub Releases, verify its
# SHA-256 and put it in the BG3 Mods folder. Game files are never touched.
# Usage: Install_TW_Mod.bat [install|status|uninstall]   (no argument = menu)
# Saved as UTF-8 with BOM so Windows PowerShell 5.1 reads the Chinese text.
param([string]$Action = '')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Repo = 'CassiaLin/bg3loc'
$PakName = 'BG3LocRetranslation.pak'
$ModsDir = Join-Path $env:LOCALAPPDATA "Larian Studios\Baldur's Gate 3\Mods"
$Target = Join-Path $ModsDir $PakName

function Get-Sha([string]$Path) { (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant() }

function Test-GameRunning {
    [bool](Get-Process -Name 'bg3', 'bg3_dx11' -ErrorAction SilentlyContinue)
}

# Published mod releases, newest first: Version, Url, Sha, Size.
function Get-ModReleases {
    $headers = @{ 'Accept' = 'application/vnd.github+json'; 'User-Agent' = 'bg3loc-player-installer' }
    $all = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases?per_page=50" -Headers $headers
    foreach ($r in $all) {
        if ($r.draft -or $r.prerelease -or -not $r.tag_name.StartsWith('mod-v')) { continue }
        $a = $r.assets | Where-Object { $_.name -eq $PakName } | Select-Object -First 1
        if (-not $a) { continue }
        $sha = $null
        if ("$($a.digest)" -match '^sha256:([0-9a-fA-F]{64})$') { $sha = $Matches[1].ToLowerInvariant() }
        [pscustomobject]@{ Version = $r.tag_name.Substring(5); Url = $a.browser_download_url; Sha = $sha; Size = [long]$a.size }
    }
}

function Get-InstalledInfo($Releases) {
    if (-not (Test-Path -LiteralPath $Target)) { return $null }
    $sha = Get-Sha $Target
    $match = $Releases | Where-Object { $_.Sha -eq $sha } | Select-Object -First 1
    [pscustomobject]@{ Sha = $sha; Version = $(if ($match) { $match.Version } else { $null }) }
}

function Confirm-Yes([string]$Question) {
    $answer = Read-Host "$Question (y/N)"
    return $answer -match '^[yY]'
}

function Invoke-Install {
    if (Test-GameRunning) { Write-Host '遊戲正在執行，請先關閉遊戲再安裝。'; return 1 }
    Write-Host '查詢最新版本……'
    $releases = @(Get-ModReleases)
    if ($releases.Count -eq 0) { Write-Host '找不到可下載的 Mod 版本。'; return 1 }
    $latest = $releases[0]
    if (-not $latest.Sha) { Write-Host '這個版本缺少 SHA-256 校驗值，為了安全停止安裝。'; return 1 }

    $installed = Get-InstalledInfo $releases
    if ($installed) {
        if ($installed.Sha -eq $latest.Sha) { Write-Host "已經是最新版 $($latest.Version)，不需要更新。"; return 0 }
        if (-not $installed.Version) {
            Write-Host 'Mods 資料夾裡已有一個不是從 Releases 下載的同名 PAK（可能是你用 bg3loc 自己產生的）。'
            if (-not (Confirm-Yes '要用最新版覆蓋它嗎？')) { Write-Host '已取消。'; return 0 }
        }
    }

    New-Item -ItemType Directory -Force -Path $ModsDir | Out-Null
    $tmp = Join-Path $ModsDir "$PakName.download"
    $mb = [math]::Round($latest.Size / 1MB, 1)
    Write-Host "下載 $($latest.Version)（約 $mb MB）……"
    try {
        Invoke-WebRequest -Uri $latest.Url -OutFile $tmp -UseBasicParsing
        if ((Get-Sha $tmp) -ne $latest.Sha) {
            Write-Host 'SHA-256 不符，下載的檔案可能不完整。沒有安裝，請再試一次。'
            return 1
        }
        Move-Item -Force -LiteralPath $tmp -Destination $Target
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -Force -LiteralPath $tmp }
    }
    if ($installed -and $installed.Version) { Write-Host "已從 $($installed.Version) 更新為 $($latest.Version)。" }
    else { Write-Host "已安裝 $($latest.Version)。" }
    Write-Host '遊戲語言設為繁體中文，重開遊戲即生效。不需要在模組管理器啟用。'
    return 0
}

function Invoke-Status {
    Write-Host "Mods 資料夾：$ModsDir"
    $releases = @()
    try { $releases = @(Get-ModReleases) } catch { Write-Host '（無法連線到 GitHub，只顯示本機狀態）' }
    $installed = Get-InstalledInfo $releases
    if (-not $installed) { Write-Host '目前狀態：未安裝' }
    elseif ($installed.Version) { Write-Host "目前狀態：已安裝 $($installed.Version)" }
    else { Write-Host "目前狀態：已安裝，但不是 Releases 的版本（SHA-256 $($installed.Sha.Substring(0, 12))…）" }
    if ($releases.Count -gt 0) {
        Write-Host "最新版本：$($releases[0].Version)"
        if ($installed -and $installed.Version -and $installed.Sha -ne $releases[0].Sha) { Write-Host '有新版本，選 1 更新。' }
    }
    return 0
}

function Invoke-Uninstall {
    if (-not (Test-Path -LiteralPath $Target)) { Write-Host '沒有安裝，不需要移除。'; return 0 }
    if (Test-GameRunning) { Write-Host '遊戲正在執行，請先關閉遊戲再移除。'; return 1 }
    $releases = @()
    try { $releases = @(Get-ModReleases) } catch {}
    $installed = Get-InstalledInfo $releases
    if (-not $installed.Version -and $releases.Count -gt 0) {
        Write-Host '這個 PAK 不是從 Releases 下載的（可能是你用 bg3loc 自己產生的）。'
        if (-not (Confirm-Yes '仍要刪除嗎？')) { Write-Host '已取消。'; return 0 }
    }
    Remove-Item -Force -LiteralPath $Target
    Write-Host '已移除。重開遊戲後會恢復官方繁中。'
    return 0
}

function Invoke-Action([string]$Name) {
    try {
        switch ($Name) {
            'install' { return Invoke-Install }
            'status' { return Invoke-Status }
            'uninstall' { return Invoke-Uninstall }
            default { Write-Host "不認得的指令：$Name（可用 install、status、uninstall）"; return 1 }
        }
    } catch {
        Write-Host "發生錯誤：$($_.Exception.Message)"
        Write-Host '請確認網路連線後再試一次；仍有問題請到 GitHub Issues 回報。'
        return 1
    }
}

if ($Action) { exit (Invoke-Action $Action.ToLowerInvariant()) }

while ($true) {
    Write-Host ''
    Write-Host '柏德之門 3 繁中重譯 Mod'
    Write-Host '  1. 安裝或更新'
    Write-Host '  2. 查看狀態'
    Write-Host '  3. 移除'
    Write-Host '  0. 離開'
    $choice = Read-Host '請輸入數字'
    Write-Host ''
    switch ($choice.Trim()) {
        '1' { [void](Invoke-Action 'install') }
        '2' { [void](Invoke-Action 'status') }
        '3' { [void](Invoke-Action 'uninstall') }
        '0' { exit 0 }
        '' { exit 0 }
        default { Write-Host '請輸入 0 到 3。' }
    }
}
