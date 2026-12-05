param([string]$Mode,[string]$Root,[string]$Payload,[string]$Self)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$f=New-Object Windows.Forms.Form
$f.Text='Yogiz POE2 Overlay'; $f.TopMost=$true; $f.ShowInTaskbar=$true; $f.ClientSize=New-Object Drawing.Size(320,100); $f.StartPosition='CenterScreen'; $f.FormBorderStyle='FixedDialog'; $f.MaximizeBox=$false
$l=New-Object Windows.Forms.Label; $l.SetBounds(10,12,300,35); $l.TextAlign='MiddleCenter'; $l.Font=New-Object Drawing.Font('Segoe UI',18); $l.Text='0%'; $f.Controls.Add($l)
$b=New-Object Windows.Forms.ProgressBar; $b.SetBounds(20,58,280,20); $f.Controls.Add($b)
$args2='-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "'+(Join-Path $Payload 'install.ps1')+'" "'+$Mode+'" "'+$Root+'" "'+$Payload+'" "'+$Self+'"'
$f.Show(); $f.Activate(); $f.Refresh(); [Windows.Forms.Application]::DoEvents()
$p=Start-Process powershell.exe -ArgumentList $args2 -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Payload 'stdout.txt') -RedirectStandardError (Join-Path $Payload 'stderr.txt')
$f.Add_FormClosing({param($sender,$e) if (!$p.HasExited) {$e.Cancel=$true}})
$t=New-Object Windows.Forms.Timer; $t.Interval=250
$t.Add_Tick({
 $path=Join-Path $Payload 'percent.txt'; if(Test-Path $path){try {$n=[int](Get-Content $path -Raw); $b.Value=[Math]::Max($b.Value,[Math]::Min(99,$n)); $l.Text=([string]$b.Value)+'%'}catch{}}
 if($p.HasExited){$t.Stop(); $p.WaitForExit(); $p.Refresh(); $ok=(Test-Path (Join-Path $Payload 'success.txt')) -and !(Test-Path (Join-Path $Payload 'error.txt')); if($ok){$b.Value=100;$l.Text='100%';$f.Refresh();$done=New-Object Windows.Forms.Timer;$done.Interval=900;$done.Add_Tick({$script:doneTimer.Stop();$f.Close()});$done.Start();$script:doneTimer=$done}else{$err=Join-Path $Payload 'error.txt';$detail=if(Test-Path $err){Get-Content $err -Raw}else{Get-Content (Join-Path $Payload 'stderr.txt') -Raw};[void][Windows.Forms.MessageBox]::Show($f,('Installation failed (exit '+$p.ExitCode+'). '+$detail+"`nLog: "+(Join-Path $Root 'installation.log')),'Yogiz POE2 Overlay','OK','Error');$f.Close()}}
})
$t.Start(); [Windows.Forms.Application]::Run($f)
