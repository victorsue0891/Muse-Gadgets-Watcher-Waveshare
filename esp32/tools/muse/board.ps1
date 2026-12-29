# SPDX-License-Identifier: Apache-2.0
# Windows builds use separate source/dependency directories for each board.
param(
    [Parameter(Position=0)] [ValidateSet('build', 'flash')] [string]$Action = 'build',
    [Parameter(Position=1)] [ValidateSet('watcher', 's3')] [string]$Board = 'watcher',
    [string]$Port,
    [string]$IdfPath = $env:IDF_PATH,
    [string]$PythonEnvPath = $env:IDF_PYTHON_ENV_PATH,
    [string]$SdkTokenFile,
    [switch]$Bench
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
if (-not $IdfPath -or -not (Test-Path -LiteralPath (Join-Path $IdfPath 'export.ps1'))) {
    throw 'Pass -IdfPath pointing to ESP-IDF v6.0.3, or set IDF_PATH.'
}
$idfHeader = [IO.File]::ReadAllText((Join-Path $IdfPath 'components/esp_common/include/esp_idf_version.h'))
foreach ($part in @(@('MAJOR', 6), @('MINOR', 0), @('PATCH', 3))) {
    if ($idfHeader -notmatch ("#define ESP_IDF_VERSION_{0}\s+{1}\b" -f $part[0], $part[1])) {
        throw 'This firmware requires ESP-IDF v6.0.3.'
    }
}
$env:PYTHONUTF8 = '1'
if (-not $PythonEnvPath) {
    $toolsRoot = if ($env:IDF_TOOLS_PATH) { $env:IDF_TOOLS_PATH } else { Join-Path $env:USERPROFILE '.espressif' }
    $pythonEnv = Get-ChildItem -LiteralPath (Join-Path $toolsRoot 'python_env') -Directory |
        Where-Object { ($_.Name -like 'idf6.0.3_py*_env' -or $_.Name -like 'idf6.0_py*_env') -and (Test-Path -LiteralPath (Join-Path $_.FullName 'Scripts/python.exe')) } |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($pythonEnv) { $PythonEnvPath = $pythonEnv.FullName }
}
if ($PythonEnvPath) {
    $env:IDF_PYTHON_ENV_PATH = $PythonEnvPath
    $env:PATH = (Join-Path $PythonEnvPath 'Scripts') + ';' + $env:PATH
}
. (Join-Path $IdfPath 'export.ps1')
if ($LASTEXITCODE -ne 0) { throw 'ESP-IDF activation failed.' }
$python = (Get-Command python.exe).Source
$profile = if ($Board -eq 'watcher') { 'sensecap-watcher' } else { 'waveshare-s3-175c' }
$boardFlag = if ($Board -eq 'watcher') { 'CONFIG_MUSE_BOARD_SENSECAP_WATCHER=y' } else { 'CONFIG_MUSE_BOARD_WAVESHARE_S3_175C=y' }
$stage = [IO.Path]::GetFullPath((Join-Path $repo "build/windows-v603/$Board"))
$project = Join-Path $stage 'esp32'
$buildDir = Join-Path $project $(if ($Bench) { 'b-bench' } else { 'b' })
$config = Join-Path $buildDir 'sdkconfig'

if ($Action -eq 'build') {
    # Copy only repository source (including current uncommitted edits).
    # Managed components, build output, credentials and backups stay separate.
    $files = @(& git -C $repo ls-files --cached --others --exclude-standard)
    if ($LASTEXITCODE -ne 0) { throw 'Cannot enumerate repository source.' }
    $avatar = Join-Path $repo 'esp32/components/muse/avatar'
    if (Test-Path -LiteralPath $avatar) {
        $files += @(Get-ChildItem -LiteralPath $avatar -File |
            Where-Object { $_.Extension -in '.c', '.h' } |
            ForEach-Object { $_.FullName.Substring($repo.Length + 1).Replace('\', '/') })
    }
    New-Item -ItemType Directory -Force $stage | Out-Null
    $manifest = Join-Path $stage '.source-files.json'
    if (Test-Path -LiteralPath $manifest) {
        foreach ($oldFile in (Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json)) {
            if ($oldFile -in $files) { continue }
            $stale = [IO.Path]::GetFullPath((Join-Path $stage $oldFile))
            if (-not $stale.StartsWith($stage + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Source snapshot manifest contains a path outside its directory.'
            }
            if (Test-Path -LiteralPath $stale -PathType Leaf) { Remove-Item -LiteralPath $stale }
        }
    }
    foreach ($relative in $files) {
        $source = Join-Path $repo $relative
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { continue }
        $destination = Join-Path $stage $relative
        $sourceInfo = Get-Item -LiteralPath $source
        $copy = -not (Test-Path -LiteralPath $destination)
        if (-not $copy) {
            $destInfo = Get-Item -LiteralPath $destination
            $copy = $sourceInfo.Length -ne $destInfo.Length
            if (-not $copy -and $sourceInfo.LastWriteTimeUtc -ne $destInfo.LastWriteTimeUtc) {
                $copy = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne
                        (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
            }
        }
        if ($copy) {
            New-Item -ItemType Directory -Force (Split-Path -Parent $destination) | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination
            # An edit made while the previous snapshot was compiling may be
            # older than its object file. Ninja must still rebuild changed content.
            (Get-Item -LiteralPath $destination).LastWriteTimeUtc = [DateTime]::UtcNow
        }
    }
    [IO.File]::WriteAllText($manifest, ($files | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    New-Item -ItemType Directory -Force $buildDir | Out-Null
    if (-not $SdkTokenFile) { $SdkTokenFile = Join-Path $repo 'muse-sdk-token.local.txt' }
    $token = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $SdkTokenFile).Path).Trim()
    if ($token -notmatch '^mgst_[A-Za-z0-9_-]+$') { throw 'Invalid SDK token format.' }
    $text = if (Test-Path -LiteralPath $config) { [IO.File]::ReadAllText($config) } else { '' }
    $tokenLine = "CONFIG_GADGET_SDK_TOKEN=`"$token`""
    if (-not ($text -split '\r?\n' -contains $tokenLine)) {
        $text = $text -replace '(?m)^CONFIG_GADGET_SDK_TOKEN=.*\r?\n?', ''
        [IO.File]::WriteAllText($config, $text.TrimEnd() + "`n$tokenLine`n", [Text.UTF8Encoding]::new($false))
    }
    $defaults = "sdkconfig.defaults;devices/sdkconfig.muse;devices/sdkconfig.muse-$profile"
    if ($Bench) { $defaults += ';devices/sdkconfig.muse-bench' }
    Push-Location $project
    try {
        & $python (Join-Path $IdfPath 'tools/idf.py') -B $buildDir '-DIDF_TARGET=esp32s3' "-DSDKCONFIG=$config" "-DSDKCONFIG_DEFAULTS=$defaults" build
        $result = $LASTEXITCODE
    } finally { Pop-Location }
} else {
    if (-not (Test-Path -LiteralPath (Join-Path $buildDir 'flash_args'))) { throw 'Build this board and bench profile first.' }
    if (-not ([IO.File]::ReadAllText($config) -split '\r?\n' -contains $boardFlag)) { throw 'Build profile does not match the selected board.' }
    $portArgs = @($Board)
    if ($Port) { $portArgs += $Port }
    $selectedPort = & $python (Join-Path $PSScriptRoot 'ports.py') @portArgs
    if ($LASTEXITCODE -ne 0) { throw 'No matching USB device; check the selected board and port.' }
    Push-Location $buildDir
    try {
        if ($Board -eq 'watcher') {
            & $python (Join-Path $PSScriptRoot 'paced_esptool.py') --chip esp32s3 -p $selectedPort -b 115200 --before default-reset --after hard-reset write-flash '@flash_args'
        } else {
            & $python -m esptool --chip esp32s3 -p $selectedPort -b 460800 --before default-reset --after hard-reset write-flash '@flash_args'
        }
        $result = $LASTEXITCODE
    } finally { Pop-Location }
}
exit $result
