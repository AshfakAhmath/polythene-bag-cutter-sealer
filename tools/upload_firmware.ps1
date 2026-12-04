param(
    [Parameter(Mandatory=$true)]
    [ValidatePattern('^COM[1-9][0-9]*$')]
    [string]$Port,
    [ValidateSet(115200,117647)]
    [int]$Baud = 117647
)
# Before running: 24 V motor power OFF; USB connected; dashboard/Serial Monitor
# closed. Compiles and uploads only. Never sends a machine START command.
$ErrorActionPreference='Stop'
$uploadTaskRoot=Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'compile_firmware.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Compile failed; no upload attempted.' }

# This board was successfully flashed/verified with Arduino's official 6.3
# uploader after the installed 8.0 uploader hung or lost sync. Keep the known
# working tool project-local; do not replace the IDE/system tool installation.
$uploadTaskTool=Join-Path $uploadTaskRoot 'build\upload-tool-6.3\avrdude'
$uploadTaskExe=Join-Path $uploadTaskTool 'bin\avrdude.exe'
if (-not (Test-Path -LiteralPath $uploadTaskExe)) {
    $uploadTaskArchive=Join-Path $uploadTaskRoot 'build\avrdude-6.3.0-arduino17.zip'
    Invoke-WebRequest -Uri 'https://downloads.arduino.cc/tools/avrdude-6.3.0-arduino17-i686-w64-mingw32.zip' -OutFile $uploadTaskArchive
    $uploadTaskHash=(Get-FileHash -LiteralPath $uploadTaskArchive -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($uploadTaskHash -ne 'e99188873c7c5ad8f8f906f068c33600e758b2e36cce3adbd518a21bd266749d') {
        throw 'Arduino upload-tool checksum mismatch; no upload attempted.'
    }
    Expand-Archive -LiteralPath $uploadTaskArchive -DestinationPath (Split-Path -Parent $uploadTaskTool) -Force
}
$uploadTaskHex=Join-Path $uploadTaskRoot 'build\crank_dashboard\crank_dashboard.ino.hex'
$uploadTaskConfig=Join-Path $uploadTaskTool 'etc\avrdude.conf'
$uploadTaskLog=Join-Path $uploadTaskRoot ('logs\lcd_upload_'+(Get-Date -Format 'yyyy-MM-dd_HHmmss')+'.txt')
New-Item -ItemType Directory -Path (Split-Path -Parent $uploadTaskLog) -Force | Out-Null
$uploadTaskInfo=New-Object System.Diagnostics.ProcessStartInfo
$uploadTaskInfo.FileName=$uploadTaskExe
# Exact Optiboot host rate used for the verified CH340 uploads; application
# serial stays 38400. Use -Baud 115200 only if another Uno link requires it.
$uploadTaskInfo.Arguments=('"-C{0}" -v -patmega328p -carduino "-P{1}" -b{3} -D "-Uflash:w:{2}:i"' -f $uploadTaskConfig,$Port,$uploadTaskHex,$Baud)
$uploadTaskInfo.UseShellExecute=$false
$uploadTaskInfo.CreateNoWindow=$true
$uploadTaskInfo.RedirectStandardOutput=$true
$uploadTaskInfo.RedirectStandardError=$true
$uploadTaskProcess=New-Object System.Diagnostics.Process
$uploadTaskProcess.StartInfo=$uploadTaskInfo
[void]$uploadTaskProcess.Start()
$uploadTaskStdout=$uploadTaskProcess.StandardOutput.ReadToEndAsync()
$uploadTaskStderr=$uploadTaskProcess.StandardError.ReadToEndAsync()
$uploadTaskFinished=$uploadTaskProcess.WaitForExit(60000)
if (-not $uploadTaskFinished) { $uploadTaskProcess.Kill(); $uploadTaskProcess.WaitForExit() }
$uploadTaskOutput=$uploadTaskStdout.GetAwaiter().GetResult()+$uploadTaskStderr.GetAwaiter().GetResult()
$uploadTaskOutput | Set-Content -LiteralPath $uploadTaskLog -Encoding UTF8
Write-Output $uploadTaskOutput
if (-not $uploadTaskFinished) { throw "Upload timed out; verification incomplete. Port released. See $uploadTaskLog" }
if ($uploadTaskProcess.ExitCode -ne 0) { throw "Upload/verification failed. See $uploadTaskLog" }
Write-Output "Firmware uploaded and verified on $Port. Keep 24 V OFF for LCD/button checks."
