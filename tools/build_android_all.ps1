$ErrorActionPreference = "Continue"
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "ByeByeDima_Mobile")
New-Item -ItemType Directory -Force (Join-Path $root "dist\test_artifacts\mock_mobile") | Out-Null

Write-Host "=== debug 2.0.0 (mock updater) ==="
& .\gradlew.bat --no-daemon :app:assembleDebug "-PupdateRepo=local/test" "-PupdateApiBase=http://10.0.2.2:8765" "-PappVersionName=2.0.0" 2>&1 | Select-Object -Last 12
if ($LASTEXITCODE -ne 0) { throw "debug 2.0.0 build failed" }
Copy-Item app\build\outputs\apk\debug\app-debug.apk (Join-Path $root "dist\test_artifacts\bbd_debug_2.0.0.apk") -Force

Write-Host "=== debug 2.0.1 (mock updater) ==="
& .\gradlew.bat --no-daemon :app:assembleDebug "-PupdateRepo=local/test" "-PupdateApiBase=http://10.0.2.2:8765" "-PappVersionName=2.0.1" 2>&1 | Select-Object -Last 12
if ($LASTEXITCODE -ne 0) { throw "debug 2.0.1 build failed" }
Copy-Item app\build\outputs\apk\debug\app-debug.apk (Join-Path $root "dist\test_artifacts\mock_mobile\ByeByeDima_Mobile-2.0.1.apk") -Force

Set-Location $root
Write-Host "=== release 2.0.0 (final signed APK) ==="
& "ByeByeDima_PC\.venv\Scripts\python.exe" -X utf8 "ByeByeDima_Mobile\tools\build.py" --version 2.0.0 --repo OWNER/ByeByeDima 2>&1 | Select-Object -Last 10
if ($LASTEXITCODE -ne 0) { throw "release build failed" }
Get-ChildItem "dist\ByeByeDima_Mobile_2.0.0.apk", "dist\test_artifacts\bbd_debug_2.0.0.apk", "dist\test_artifacts\mock_mobile\ByeByeDima_Mobile-2.0.1.apk" | Select-Object Name, Length, LastWriteTime
