param(
    [string]$ArduinoCLI,
    [string]$ConfigPath
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$sketch = Join-Path $projectRoot 'firmware\crank_dashboard'
$build = Join-Path $projectRoot 'build\crank_dashboard'
if (-not $ArduinoCLI) {
    $cliCommand = Get-Command arduino-cli -ErrorAction SilentlyContinue
    if ($cliCommand) {
        $ArduinoCLI = $cliCommand.Source
    } else {
        $ArduinoCLI = Join-Path $env:ProgramFiles 'Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
    }
}
if (-not (Test-Path -LiteralPath $ArduinoCLI -PathType Leaf)) {
    throw 'Arduino CLI not found. Pass -ArduinoCLI with its path, or use Verify in Arduino IDE.'
}
$cliArgs = @()
if ($ConfigPath) {
    $cliArgs += @('--config-file', (Resolve-Path -LiteralPath $ConfigPath).Path)
}
$cliArgs += @('compile', '--fqbn', 'arduino:avr:uno', '--build-path', $build, '--warnings', 'all', $sketch)
& $ArduinoCLI @cliArgs
if ($LASTEXITCODE -ne 0) { throw "Firmware compile failed with exit code $LASTEXITCODE" }
Write-Output 'Compiled only. No upload or serial connection was performed.'
