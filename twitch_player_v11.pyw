import sys
import traceback
from pathlib import Path
try:
    import webview
    url,x,y,w,h=sys.argv[1:]
    window=webview.create_window('Yogiz POE2 Overlay | Twitch',url,x=int(x),y=int(y),width=int(w),height=int(h),on_top=True,resizable=True,min_size=(320,220),background_color='#111111')
    def style_window():
        import ctypes
        from ctypes import wintypes
        user=ctypes.windll.user32
        user.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR];user.FindWindowW.restype=wintypes.HWND
        hwnd=user.FindWindowW(None,'Yogiz POE2 Overlay | Twitch')
        if hwnd:
            user.GetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int]
            user.SetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int,ctypes.c_long]
            user.SetLayeredWindowAttributes.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_ubyte,wintypes.DWORD]
            user.SetWindowLongW(hwnd,-20,user.GetWindowLongW(hwnd,-20)|0x80000)
            user.SetLayeredWindowAttributes(hwnd,0,191,2)
        window.evaluate_js("""(()=>{const g=document.createElement('div');g.textContent='↘';Object.assign(g.style,{position:'fixed',right:'0',bottom:'0',width:'30px',height:'30px',background:'#333',color:'white',font:'24px sans-serif',textAlign:'center',cursor:'nwse-resize',zIndex:'9999',touchAction:'none'});document.body.appendChild(g);let start;g.onpointerdown=e=>{start=[e.screenX,e.screenY,window.innerWidth,window.innerHeight];g.setPointerCapture(e.pointerId)};g.onpointermove=e=>{if(start&&e.buttons)pywebview.api.resize(Math.max(320,start[2]+e.screenX-start[0]),Math.max(220,start[3]+e.screenY-start[1]))};g.onpointerup=()=>start=null;g.onpointercancel=()=>start=null;})()""")
    class ResizeAPI:
        def resize(self,w,h):window.resize(int(w),int(h))
    window.expose(ResizeAPI().resize)
    window.events.loaded += style_window
    webview.start(gui='edgechromium')
except Exception:
    details=traceback.format_exc()
    try:(Path(__file__).resolve().parent/'twitch_error.txt').write_text(details,encoding='utf-8')
    except OSError:pass
    from tkinter import messagebox
    messagebox.showerror('Yogiz POE2 Overlay | Twitch',details)
    sys.exit(1)
