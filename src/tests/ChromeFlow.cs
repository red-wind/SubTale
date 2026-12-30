using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Windows.Interop;
using System.Runtime.InteropServices;
using System.Threading;
using Drawing=System.Drawing;

// Verify the native frame on our own test window. Never interact with other applications.
public class ChromeFlow:MarshalByRefObject{
 [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hwnd,int msg,IntPtr a,IntPtr b);
 [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr w,IntPtr dc,int flags);
 [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd,out RECT rect);
 [StructLayout(LayoutKind.Sequential)] struct RECT { public int l,t,r,b; }
 const BindingFlags hidden=BindingFlags.NonPublic|BindingFlags.Instance;
 [STAThread] public static int Main(string[] args){
    var domain=AppDomain.CreateDomain("FrameTest",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
    var test=(ChromeFlow)domain.CreateInstanceFromAndUnwrap(typeof(ChromeFlow).Assembly.Location,typeof(ChromeFlow).FullName);
    return test.Run(Path.GetFullPath(args[1]));
 }
 static void Pump(int ms){
    var f=new DispatcherFrame();
    var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(ms)};
    t.Tick+=delegate{t.Stop();f.Continue=false;};
    t.Start();Dispatcher.PushFrame(f);
 }
 Window ui;
 IntPtr hwnd;
 void Check(bool ok,string what){if(!ok)throw new Exception(what);}
 int Hit(Point p){return SendMessage(hwnd,0x84,IntPtr.Zero,new IntPtr(((int)p.Y<<16)|((int)p.X&65535))).ToInt32();}
 void CheckBtn(string id){
    var b=(Button)ui.FindName(id);
    Check(b.IsVisible&&Hit(b.PointToScreen(new Point(b.ActualWidth/2,b.ActualHeight/2)))==1,"not clickable "+id);
 }
 void Click(string id){
    var btn=(Button)ui.FindName(id);Check(btn.IsEnabled&&btn.IsVisible,"hidden or disabled "+id);
    btn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
 }
 void Capture(string folder,string file){
    RECT rect;GetWindowRect(hwnd,out rect);
    using(var bmp=new Drawing.Bitmap(rect.r-rect.l,rect.b-rect.t)){
        using(var graphics=Drawing.Graphics.FromImage(bmp)){
            IntPtr dc=graphics.GetHdc();
            try{Check(PrintWindow(hwnd,dc,2),"Cannot capture this window");}
            finally{graphics.ReleaseHdc(dc);}
        }
        bmp.Save(Path.Combine(folder,file+".png"),Drawing.Imaging.ImageFormat.Png);
    }
 }
 public int Run(string folder){
    Directory.CreateDirectory(folder);
    Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(folder,"data"));
    Environment.SetEnvironmentVariable("SUBTALE_UI","zh");
    var app=new Application{ShutdownMode=ShutdownMode.OnExplicitShutdown};
    SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
    var type=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("SubTale");
    object host=Activator.CreateInstance(type,new object[]{new string[0]});
    ui=(Window)type.GetField("ui",hidden).GetValue(host);
    ui.ShowActivated=false;ui.ShowInTaskbar=false;
    try{
      ui.Show();Pump(300);hwnd=new WindowInteropHelper(ui).Handle;
      Capture(folder,"frame");
      RECT rect;GetWindowRect(hwnd,out rect);
      var body=ui.PointToScreen(new Point(0,0));
      Console.WriteLine("Chrome offset "+(body.X-rect.l)+" "+(body.Y-rect.t));
      Check(Math.Abs(body.Y-rect.t)<6,"Unexpected OS title bar");
      Check(Hit(ui.PointToScreen(new Point(378,27)))==2,"caption does not drag");
      Check(Hit(new Point(rect.l+2,rect.t+110))==10,"west resize failed");
      foreach(string id in new[]{"Settings","CaptionMin","CaptionMax","CaptionClose"})CheckBtn(id);
      Click("Settings");Pump(100);CheckBtn("Back");
      Click("Manage");Pump(1400);
      Check(app.Windows.Count==1,"multiple app windows");
      Capture(folder,"frame-models");
      Click("Back");Pump(100);
      Click("CaptionMax");Pump(350);
      Check(ui.WindowState==WindowState.Maximized,"maximize");CheckBtn("CaptionMax");
      Click("CaptionMax");Pump(300);
      Check(ui.WindowState==WindowState.Normal,"restore");
      Click("CaptionMin");Pump(250);Check(ui.WindowState==WindowState.Minimized,"minimize");
      ui.WindowState=WindowState.Normal;Pump(300);
      Click("CaptionClose");Pump(100);Check(!ui.IsVisible,"close");
      Console.WriteLine("Native chrome OK");return 0;
    }catch(Exception ex){Console.Error.WriteLine(ex);return 1;}
    finally{if(ui.IsVisible)ui.Close();app.Shutdown();}
 }
}
