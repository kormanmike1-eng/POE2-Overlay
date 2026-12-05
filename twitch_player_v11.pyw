import sys
import webview
from tkinter import messagebox
try:
    url,x,y,w,h=sys.argv[1:]
    webview.create_window('POE2 Twitch',url,x=int(x),y=int(y),width=int(w),height=int(h),on_top=True)
    webview.start(gui='edgechromium')
except Exception as e:
    messagebox.showerror('Twitch player',str(e))
