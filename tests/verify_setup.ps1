# Install only on a test account with no existing OmniTrans installation or links.
param([Parameter(Mandatory=$true)][string]$Setup,
      [Parameter(Mandatory=$true)][string]$Portable,
      [string]$Previous)
$ErrorActionPreference = 'Stop'
$setupPath = (Resolve-Path -LiteralPath $Setup).ProviderPath
$zipPath = (Resolve-Path -LiteralPath $Portable).ProviderPath
$desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'OmniTrans.lnk'
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'OmniTrans\OmniTrans.lnk'
$reg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{93621BA1-7D07-47DD-A745-6EE4E6BC6586}_is1'
foreach ($entry in @($reg,$desktop,$startMenu)) {
    if (Test-Path -LiteralPath $entry) { throw "Existing installation or shortcut: $entry" }
}
$root = Join-Path ([IO.Path]::GetTempPath()) ("OmniTrans-check-" + [Guid]::NewGuid().ToString("N"))
$dest = Join-Path $root 'Install App'
$exe = Join-Path $dest 'OmniTrans.exe'
$userData = Join-Path $dest '.env'
$original = Join-Path $root 'expected.exe'
New-Item -Path $root -ItemType Directory | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('OmniTrans.exe'),$original)
} finally { $archive.Dispose() }
$hash = (Get-FileHash -LiteralPath $original).Hash
function Invoke-OmniTransSetupTest([string]$Program,[string[]]$Arguments) {
    $process = Start-Process -FilePath $Program -WindowStyle Hidden -PassThru -Wait -ArgumentList $Arguments
    if ($process.ExitCode -ne 0) { throw "Setup exit $($process.ExitCode)" }
}
$common = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-')
$options = $common + @('/LANG=zh','/TASKS=desktopicon',('/DIR="{0}"' -f $dest))
try {
    if ($Previous) {
        $previousPath = (Resolve-Path -LiteralPath $Previous).ProviderPath
        if ([version](Get-Item -LiteralPath $previousPath).VersionInfo.FileVersion -ge
            [version](Get-Item -LiteralPath $setupPath).VersionInfo.FileVersion) { throw 'Old installer required' }
        Invoke-OmniTransSetupTest $previousPath $options
        [IO.File]::WriteAllText($userData,"MT_LANG=zh")
    }
    Invoke-OmniTransSetupTest $setupPath $options
    if ($Previous) {
        if ([IO.File]::ReadAllText($userData) -ne "MT_LANG=zh") { throw 'Upgrade lost settings' }
        Write-Output 'Upgrade from previous version preserves configuration PASS'
    }
    if ((Get-FileHash -LiteralPath $exe).Hash -ne $hash) {throw 'Wrong payload'}
    $shell = New-Object -ComObject WScript.Shell
    foreach ($link in @($desktop,$startMenu)) {
        if (-not (Test-Path -LiteralPath $link)) { throw "Missing shortcut $link" }
        if ($shell.CreateShortcut($link).TargetPath -ne $exe) { throw "Wrong target $link" }
    }
    if ((Get-ItemProperty -LiteralPath $reg).DisplayVersion -ne (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion) {
        throw 'Version mismatch'
    }
    Write-Output 'Install, registered version, desktop and Start menu targets PASS'
    $hidden = Join-Path $PSScriptRoot '_hidden.py'
    $runningTest = Join-Path $PSScriptRoot 'verify_running.py'
    python -B -X utf8 $hidden python -B -X utf8 $runningTest $exe $setupPath
    if ($LASTEXITCODE -ne 0) { throw 'Running application check failed' }
    [IO.File]::WriteAllText($userData,"MT_LANG=en")
    Invoke-OmniTransSetupTest $setupPath $options
    if ([IO.File]::ReadAllText($userData) -ne "MT_LANG=en") { throw 'Config changed' }
    if ((Get-FileHash -LiteralPath $exe).Hash -ne $hash) { throw 'Payload changed' }
    Write-Output 'In-place reinstall with local configuration PASS'
} finally {
    $uninstaller = Join-Path $dest 'unins000.exe'
    if (Test-Path -LiteralPath $uninstaller) {
        Invoke-OmniTransSetupTest $uninstaller $common
    }
}
foreach ($entry in @($desktop,$startMenu,$reg,$exe)) {
    if (Test-Path -LiteralPath $entry) {throw "Uninstall failed: $entry"}
}
if ([IO.File]::ReadAllText($userData) -ne "MT_LANG=en") {throw 'User data removed'}
Write-Output 'Uninstall preserves user data and removes shortcuts PASS'
Remove-Item -LiteralPath $userData
Remove-Item -LiteralPath $original
[IO.Directory]::Delete($dest,$false)
[IO.Directory]::Delete($root,$false)
