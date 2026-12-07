param([string]$Mode,[string]$Root,[string]$Payload,[string]$Self)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
# Progress reporting is advisory. A UI reader or antivirus may briefly lock this file.
function Progress($n) {
 $progressPath=Join-Path $Payload 'percent.txt'
 for ($attempt=0; $attempt -lt 5; $attempt++) {
  try {
   Set-Content -LiteralPath $progressPath -Value $n -ErrorAction Stop
   return
  } catch {
   if ($attempt -lt 4) { Start-Sleep -Milliseconds 80 }
  }
 }
 # Never fail an installation solely because its progress display could not update.
 Write-Warning 'Progress display temporarily unavailable; installation continues.'
}
function Status($s) { Add-Content -LiteralPath $log -Value ((Get-Date -Format s)+' '+$s) }
try {
 New-Item -ItemType Directory -Force $Root | Out-Null
 $log=Join-Path $Root 'installation.log'
 $legacy=Join-Path (Split-Path $Root -Parent) 'YogiPOE2Overlay'
 foreach ($name in @('notes.json','campaign_state.json','campaign_live.json')) {
  $oldData=Join-Path $legacy $name; $newData=Join-Path $Root $name
  if ((Test-Path -LiteralPath $oldData -PathType Leaf) -and !(Test-Path -LiteralPath $newData)) {Copy-Item -LiteralPath $oldData -Destination $newData}
 }
 try { Start-Transcript -Path (Join-Path $Root 'setup-transcript.log') -Append | Out-Null } catch {}
 Progress 5; Status 'Checking installed dependencies...'
 New-Item -ItemType Directory -Force $Root | Out-Null
 $python=Join-Path $Root 'runtime\Scripts\python.exe'
 $pythonw=Join-Path $Root 'runtime\Scripts\pythonw.exe'
 function Test-Native($exe,$arguments) {
  if (!$exe -or !(Test-Path -LiteralPath $exe -PathType Leaf)) {return $false}
  try {
   $info=New-Object System.Diagnostics.ProcessStartInfo
   $info.FileName=$exe; $info.Arguments=$arguments
   $info.UseShellExecute=$false; $info.CreateNoWindow=$true
   $proc=[System.Diagnostics.Process]::Start($info)
   if (!$proc.WaitForExit(30000)) {$proc.Kill(); return $false}
   return ($proc.ExitCode -eq 0)
  } catch {return $false}
 }
 function Test-Python($exe) {
  return (Test-Native $exe '-c "import sys,struct; assert (3,10) <= sys.version_info[:2] <= (3,13) and struct.calcsize(''P'')==8"')
 }
 if ($true) {
  if (!(Test-Python $python) -or !(Test-Path $pythonw)) {
   $base=Join-Path $Root 'private-python\tools\python.exe'
   if (!(Test-Python $base)) {$base=Join-Path $Root 'python\python.exe'}
   if (!(Test-Python $base)) {$base=Join-Path $legacy 'private-python\tools\python.exe'}
   if (!(Test-Python $base)) {$base=Join-Path $legacy 'python\python.exe'}
   if (!(Test-Python $base)) {
    $candidates=@()
    foreach ($key in @('HKCU:\Software\Python\PythonCore\*\InstallPath','HKLM:\Software\Python\PythonCore\*\InstallPath')) {
     foreach ($entry in @(Get-Item -Path $key -ErrorAction SilentlyContinue)) {
      $candidate=$entry.GetValue('ExecutablePath')
      if (!$candidate -and $entry.GetValue('')) {$candidate=Join-Path ($entry.GetValue('')) 'python.exe'}
      if ($candidate) {$candidates+= $candidate}
     }
    }
    foreach ($cmd in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
     if ($cmd.Source -notlike '*WindowsApps*') {$candidates+=$cmd.Source}
    }
    foreach ($candidate in $candidates) {if (Test-Python $candidate) {$base=$candidate; break}}
   }
   if (!(Test-Python $base)) {
    Progress 15; Status 'Downloading and installing Python...'; $installer=Join-Path $Payload 'python-3.12.10-amd64.exe'
    Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $installer
    $sig=Get-AuthenticodeSignature $installer
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {throw 'Python installer signature verification failed.'}
    $target=Join-Path $Root 'python'
    $pythonLog=Join-Path $Root 'python-install.log'
    $p=Start-Process $installer -ArgumentList @('/quiet','InstallAllUsers=0',('TargetDir="'+$target+'"'),'Include_launcher=0','Include_test=0','Include_pip=1','PrependPath=0','/log',('"'+$pythonLog+'"')) -Wait -PassThru
    Status ('Python installer exit code: '+$p.ExitCode)
    if ($p.ExitCode -notin @(0,3010)) {throw "Python installation failed: $($p.ExitCode). See $pythonLog"}
    $base=Join-Path $target 'python.exe'
    $paths=@($base,(Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'))
    foreach ($key in @('HKCU:\Software\Python\PythonCore\*\InstallPath','HKLM:\Software\Python\PythonCore\*\InstallPath')) {
     foreach ($entry in @(Get-Item -Path $key -ErrorAction SilentlyContinue)) {
      $candidate=$entry.GetValue('ExecutablePath')
      if (!$candidate -and $entry.GetValue('')) {$candidate=Join-Path ($entry.GetValue('')) 'python.exe'}
      if ($candidate) {$paths+=$candidate}
     }
    }
    foreach ($candidate in $paths) { Status ('Validating '+$candidate); if (Test-Python $candidate) {$base=$candidate;break} }
    if (!(Test-Python $base)) {
     Status 'Using isolated Python distribution instead...'
     $nupkg=Join-Path $Payload 'python.zip'
     Invoke-WebRequest -UseBasicParsing 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile $nupkg
     $private=Join-Path $Root 'private-python'
     Expand-Archive -LiteralPath $nupkg -DestinationPath $private -Force
     $base=Join-Path $private 'tools\python.exe'
    }
   }
   if (!(Test-Python $base)) {throw ('Installed Python failed validation: '+$base+'. See python-install.log and setup-transcript.log.')}
   Progress 40; Status 'Preparing Python environment...'; & $base -m venv --clear (Join-Path $Root 'runtime')
   if ($LASTEXITCODE -ne 0) {throw 'Virtual environment creation failed.'}
  }
  Progress 50
  foreach ($dep in @(@{module='PySide6.QtWidgets';package='PySide6'},@{module='webview';package='pywebview'})) {
   if (!(Test-Native $python ('-c "import '+$dep.module+'"'))) {
    Status ('Installing '+$dep.package+'...'); & $python -m pip install --disable-pip-version-check $dep.package
    if ($LASTEXITCODE -ne 0) {throw ('Dependency installation failed: '+$dep.package)}
    & $python -c ('import '+$dep.module)
    if ($LASTEXITCODE -ne 0) {throw ('Dependency import failed: '+$dep.module)}
   }
  }
  if (!(Test-Python $python) -or !(Test-Path $pythonw)) {throw 'Python environment failed validation.'}
  Progress 75
  $edge=Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\*','HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients\*','HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\*','HKCU:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\*' -ErrorAction SilentlyContinue | Where-Object {$_.name -like '*WebView2*' -and $_.pv -and $_.pv -ne '0.0.0.0'}
  if (!$edge) {
   Status 'Installing Microsoft WebView2...'; $ev=Join-Path $Payload 'MicrosoftEdgeWebview2Setup.exe'
   Invoke-WebRequest -UseBasicParsing 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $ev
   $sig=Get-AuthenticodeSignature $ev
   if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {throw 'WebView2 signature verification failed.'}
   $p=Start-Process $ev -ArgumentList '/silent /install' -Wait -PassThru
   if ($p.ExitCode -ne 0) {throw "WebView2 installation failed: $($p.ExitCode)"}
  }
  Progress 90
  if ($Mode -eq 'setup' -and (Test-Path (Join-Path $Root 'notes.json'))) { Copy-Item -LiteralPath (Join-Path $Root 'notes.json') -Destination (Join-Path $Root ('notes-backup-'+(Get-Date -Format 'yyyyMMdd-HHmmss-fff')+'.json')) }
  # Install the versioned, bundled pricing runtime only when absent.
  $pinPath=Join-Path $Payload 'price-engine-pin.json'
  $pin=Get-Content -LiteralPath $pinPath -Raw | ConvertFrom-Json
  if ([string]$pin.tag -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$' -or [string]$pin.commit -cnotmatch '^[a-f0-9]{40}$') {throw 'Invalid bundled pricing manifest.'}
  $engineName="price-engine-$($pin.tag)-$($pin.commit.Substring(0,8))-y3"
  $engineDir=Join-Path $Root $engineName
  $engineExe=Join-Path $engineDir 'Yogiz POE2 Overlay Price Checker.exe'
  if (!(Test-Path -LiteralPath $engineExe -PathType Leaf)) {
   Status 'Installing bundled Price Checker...'
   $archive=Join-Path $Payload ($engineName+'.zip')
   if (!(Test-Path -LiteralPath $archive -PathType Leaf)) {throw 'Bundled pricing archive missing.'}
   $stagedEngine=Join-Path $Root ($engineName+'-'+[Guid]::NewGuid().ToString()+'.tmp')
   try {
    Expand-Archive -LiteralPath $archive -DestinationPath $stagedEngine -Force
    if (!(Test-Path -LiteralPath (Join-Path $stagedEngine 'Yogiz POE2 Overlay Price Checker.exe') -PathType Leaf)) {throw 'Bundled pricing executable missing.'}
    if (!(Test-Path -LiteralPath (Join-Path $stagedEngine 'UPSTREAM-MIT-LICENSE.txt') -PathType Leaf)) {throw 'Bundled pricing license missing.'}
    if (Test-Path -LiteralPath $engineDir) {throw 'Incomplete pricing runtime directory exists. Remove it and run setup again.'}
    Move-Item -LiteralPath $stagedEngine -Destination $engineDir
   } finally {
    if (Test-Path -LiteralPath $stagedEngine) {Remove-Item -LiteralPath $stagedEngine -Recurse -Force -ErrorAction SilentlyContinue}
   }
  }
  if ($true) { # Always synchronize bundled modules, including repair launches.
  Status 'Copying overlay files...'; foreach ($f in @('speedrun_guide.py','speedrun_guide.json','SPEEDRUN_LICENSE.txt','act_decoder.py','act_decoder_core.py','act_decoder_manifest.json','ACT_DECODER_LICENSE.md','currency_engine.py','currency_flipper.py','whisper_control.py','weapon_dps.py','overlay_v29.pyw','campaign.py','campaign.json','source_checks.py','log_discovery.py','twitch_player_v11.pyw','chat_macros.py','updater.py','poe2.ico','price-engine-pin.json')) {Copy-Item (Join-Path $Payload $f) $Root -Force}
  }
  $decoderAssets=Join-Path $Root 'act_decoder_assets'
  New-Item -ItemType Directory -Path $decoderAssets -Force | Out-Null
  Copy-Item -Path (Join-Path $Payload 'act_decoder_assets\*') -Destination $decoderAssets -Recurse -Force
  $decoderManifest=Get-Content -LiteralPath (Join-Path $Root 'act_decoder_manifest.json') -Raw | ConvertFrom-Json
  foreach ($zone in $decoderManifest.zones.PSObject.Properties) {
   foreach ($image in $zone.Value.files) {
    if (!(Test-Path -LiteralPath (Join-Path $decoderAssets $image))) {throw "Missing installed Act Decoder artwork: $image"}
   }
  }
  Push-Location $Root
  try {
   & $python -c 'import act_decoder, currency_flipper, speedrun_guide'
   if ($LASTEXITCODE -ne 0) {throw 'Installed overlay module import failed'}
  } finally {Pop-Location}
  if (!(Test-Path (Join-Path $Payload 'trade-extension\manifest.json'))) {throw 'Chrome extension missing from installer payload.'}
  if (Test-Path (Join-Path $Payload 'trade-extension\manifest.json')) {
   $extension=Join-Path $Root 'trade-extension'
   New-Item -ItemType Directory -Force $extension | Out-Null
   Copy-Item (Join-Path $Payload 'trade-extension\*') $extension -Recurse -Force
  }
  $desktop=[Environment]::GetFolderPath('DesktopDirectory')
  if (!$desktop) {throw 'Windows desktop folder could not be resolved.'}
  New-Item -ItemType Directory -Path $desktop -Force | Out-Null
  $dest=Join-Path $desktop 'Yogiz POE2 Overlay.exe'
  if ($Self -ne $dest) {
   $staged=Join-Path $desktop ('Yogiz-launcher-'+[Guid]::NewGuid().ToString()+'.tmp')
   try {
    Copy-Item -LiteralPath $Self -Destination $staged -Force
    if ((Get-FileHash -LiteralPath $Self).Hash -ne (Get-FileHash -LiteralPath $staged).Hash) {throw 'Launcher copy verification failed.'}
    if (Test-Path -LiteralPath $dest) {
     $backup=Join-Path $desktop ('Yogiz-launcher-'+[Guid]::NewGuid().ToString()+'.bak')
     [System.IO.File]::Replace($staged,$dest,$backup)
     if ((Get-FileHash -LiteralPath $Self).Hash -ne (Get-FileHash -LiteralPath $dest).Hash) {throw 'Installed launcher verification failed.'}
     Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue
    } else {[System.IO.File]::Move($staged,$dest)}
   } finally {if (Test-Path -LiteralPath $staged) {Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue}}
  }
  if (!(Test-Path -LiteralPath $dest -PathType Leaf)) {throw 'Desktop launcher missing.'}
  Status ('Desktop launcher verified: '+$dest)
  if ($Mode -eq 'setup') { foreach ($oldName in @('YogiPOE2Overlay.exe','Yogi Poe2 Overlay.exe','YogizPOE2Overlay.exe')) { $old=Join-Path $desktop $oldName; if (Test-Path -LiteralPath $old) {Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue} } }
 }
 if (!(Test-Path (Join-Path $Root 'overlay_v29.pyw'))) {throw 'Application files missing. Run setup again.'}
 if ($Mode -eq 'setup') {
  if (!(Test-Path -LiteralPath $dest -PathType Leaf)) {throw 'Desktop launcher missing.'}
  try {Stop-Transcript | Out-Null} catch {}
  Status 'Installation complete. Desktop launcher is ready.'
  Set-Content -LiteralPath (Join-Path $Payload 'success.txt') -Value 'OK'
  Progress 100
  Start-Process $pythonw -ArgumentList ('"'+(Join-Path $Root 'overlay_v29.pyw')+'"') -WorkingDirectory $Root
  exit 0
 }
 Start-Process $pythonw -ArgumentList ('"'+(Join-Path $Root 'overlay_v29.pyw')+'"') -WorkingDirectory $Root
 try {Stop-Transcript | Out-Null} catch {}
 Set-Content -LiteralPath (Join-Path $Payload 'success.txt') -Value 'OK'
 exit 0
} catch { Set-Content -LiteralPath (Join-Path $Payload 'error.txt') -Value ($_ | Out-String); Write-Host ($_ | Out-String) -ForegroundColor Red; if ($log) { Add-Content -LiteralPath $log -Value ($_ | Out-String) }; exit 1 }
