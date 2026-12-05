import os, re, subprocess
from pathlib import Path

def discover(saved=''):
    roots=[]; steam=[]; active=[]
    def add(path, dest=roots):
        if path: dest.append(Path(path))
    for key in ('ProgramFiles','ProgramFiles(x86)','ProgramW6432','LOCALAPPDATA'):
        if os.environ.get(key):
            base=Path(os.environ[key]); add(base/'Grinding Gear Games'/'Path of Exile 2'); add(base/'Path of Exile 2'); add(base/'Steam',steam)
    if os.name=='nt':
        import winreg as w
        for hive in (w.HKEY_CURRENT_USER,w.HKEY_LOCAL_MACHINE):
            for view in (w.KEY_WOW64_32KEY,w.KEY_WOW64_64KEY):
                for key in (r'Software\Valve\Steam',r'Software\Grinding Gear Games\Path of Exile 2',r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 2694490',r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Path of Exile 2'):
                    try:
                        with w.OpenKey(hive,key,0,w.KEY_READ|view) as k:
                            for name in ('SteamPath','InstallPath','InstallLocation','Path'):
                                try: add(w.QueryValueEx(k,name)[0],steam if 'Valve' in key else roots)
                                except OSError: pass
                    except OSError: pass
        try:
            cmd="Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^PathOfExile.*\\.exe$'} | ForEach-Object {$_.ExecutablePath}"
            out=subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],creationflags=0x08000000,timeout=8,text=True,errors='replace')
            for line in out.splitlines():
                if line.strip(): add(Path(line.strip()).parent,active)
        except (OSError,subprocess.SubprocessError): pass
    for root in steam:
        libs=[root]
        try:
            vdf=(root/'steamapps/libraryfolders.vdf').read_text(encoding='utf-8',errors='replace')
            libs.extend(Path(x.replace('\\\\','\\')) for x in re.findall(r'"path"\s+"([^"]+)"',vdf))
        except OSError: pass
        for lib in libs:
            common=lib/'steamapps/common'; add(common/'Path of Exile 2')
            try:
                manifest=(lib/'steamapps/appmanifest_2694490.acf').read_text(encoding='utf-8',errors='replace')
                m=re.search(r'"installdir"\s+"([^"]+)"',manifest)
                if m: add(common/m.group(1))
            except OSError: pass
    def logs(items):
        for root in items:
            for p in (root/'logs/Client.txt',root/'Client.txt'):
                try:
                    if p.is_file(): yield p
                except OSError: pass
    running=list(logs(active))
    if running: return str(max(running,key=lambda p:p.stat().st_mtime))
    candidates=list(logs(roots))
    if saved and Path(saved).is_file(): candidates.append(Path(saved))
    return str(max(candidates,key=lambda p:p.stat().st_mtime)) if candidates else ''
