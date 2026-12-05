package main
import("archive/zip";"bytes";_ "embed";"io";"os";"os/exec";"path/filepath";"strings";"syscall";"unsafe")
//go:embed payload.zip
var payload []byte
func msg(s string){p,_:=syscall.UTF16PtrFromString(s);t,_:=syscall.UTF16PtrFromString("YogizPOE2Overlay");syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0,uintptr(unsafe.Pointer(p)),uintptr(unsafe.Pointer(t)),0x10)}
func run() error {self,e:=os.Executable();if e!=nil{return e};tmp,e:=os.MkdirTemp("","YogizPOE2-");if e!=nil{return e};defer os.RemoveAll(tmp);z,e:=zip.NewReader(bytes.NewReader(payload),int64(len(payload)));if e!=nil{return e};for _,f:=range z.File{r,e:=f.Open();if e!=nil{return e};b,e:=io.ReadAll(r);r.Close();if e!=nil{return e};if e=os.WriteFile(filepath.Join(tmp,filepath.Base(f.Name)),b,0600);e!=nil{return e}};mode:="launch";if strings.Contains(strings.ToLower(filepath.Base(self)),"setup"){mode="setup"};root:=filepath.Join(os.Getenv("USERPROFILE"),"Documents","My Games","YogizPOE2Overlay");cmd:=exec.Command("powershell.exe","-NoProfile","-STA","-ExecutionPolicy","Bypass","-File",filepath.Join(tmp,"ui.ps1"),mode,root,tmp,self);cmd.SysProcAttr=&syscall.SysProcAttr{CreationFlags:0x08000000};e=cmd.Run();return e}
func main(){if e:=run();e!=nil{msg("Installation or launch failed. "+e.Error())}}
