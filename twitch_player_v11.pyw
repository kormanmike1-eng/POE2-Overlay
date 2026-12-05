import sys
import traceback
from pathlib import Path
try:
    import webview
    url,x,y,w,h=sys.argv[1:]
    webview.create_window('Yogiz POE2 Overlay | Twitch',url,x=int(x),y=int(y),width=int(w),height=int(h),on_top=True)
    webview.start(gui='edgechromium')
except Exception:
    details=traceback.format_exc()
    try:(Path(__file__).resolve().parent/'twitch_error.txt').write_text(details,encoding='utf-8')
    except OSError:pass
    from tkinter import messagebox
    messagebox.showerror('Yogiz POE2 Overlay | Twitch',details)
    sys.exit(1)
