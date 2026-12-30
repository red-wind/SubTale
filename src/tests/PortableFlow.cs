using System;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

public class PortableFlow {
    static void Click(FrameworkElement root,string id) {
        var button=(Button)root.FindName(id);
        if(button==null||!button.IsEnabled)throw new InvalidOperationException("Unavailable "+id);
        button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static void Pump(Func<bool> done) {
        var frame=new DispatcherFrame();
        var end=DateTime.Now.AddSeconds(90);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
        timer.Tick+=delegate{if(done()||DateTime.Now>end)frame.Continue=false;};
        timer.Start();Dispatcher.PushFrame(frame);timer.Stop();
        if(!done())throw new Exception("Timed out waiting for portable setup");
    }
    static void Save(Window view,string path){
        var grid=(FrameworkElement)view.Content;
        grid.Measure(new Size(876,710));grid.Arrange(new Rect(0,0,876,710));grid.UpdateLayout();
        var bitmap=new RenderTargetBitmap(876,710,96,96,PixelFormats.Pbgra32);
        bitmap.Render(grid);
        var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(bitmap));
        using(var stream=File.Create(path))png.Save(stream);
    }
    [STAThread]
    public static int Main(string[] args){
        new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var root=AppDomain.CurrentDomain.BaseDirectory;
        var main=Assembly.LoadFrom(Path.Combine(root,"SubTale.exe")).GetType("SubTale");
        var clip=Path.Combine(Path.GetTempPath(),"SubTale-smoke-"+Guid.NewGuid().ToString("N")+".mp4");
        string sub=Path.ChangeExtension(clip,".en.srt");
        object instance;
        try{
            File.WriteAllText(clip,"fixture");
            File.WriteAllText(sub,"fixture");
            instance=Activator.CreateInstance(main,new object[]{new[]{clip,sub}});
        }finally{
            if(File.Exists(clip))File.Delete(clip);
            if(File.Exists(sub))File.Delete(sub);
        }
        var view=(Window)main.GetField("ui",BindingFlags.NonPublic|BindingFlags.Instance).GetValue(instance);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(75)};
        timer.Tick+=delegate{if(((Border)view.FindName("Overlay")).Visibility==Visibility.Visible)Click(view,"Yes");};
        timer.Start();
        Click(view,"Settings");Click(view,"Manage");
        var panel=(UserControl)((ContentControl)view.FindName("ModelHost")).Content;
        if(panel==null){Console.WriteLine(((TextBlock)view.FindName("NoticeText")).Text);return 3;}
        Pump(()=>((Button)panel.FindName("Apply")).IsEnabled);
        if(!((TextBlock)panel.FindName("StoragePath")).Text.Contains("models"))return 4;
        Save(view,args[0]+"-models.png");
        Click(view,"Back");
        Pump(()=>((Button)view.FindName("GetReady")).IsEnabled&&((Border)view.FindName("Preparation")).Visibility==Visibility.Visible);
        if(String.IsNullOrEmpty(((TextBlock)view.FindName("ReadyDetail")).Text)||
           !((TextBlock)view.FindName("ReadyDetail")).Text.Contains(" / "))return 6;
        Save(view,args[0]+"-home.png");
        if(args.Length==1) {
            ((CheckBox)view.FindName("Extract")).IsChecked=false;
            Pump(()=>!((TextBlock)view.FindName("ReadyDetail")).Text.Contains("Whisper"));
            if(!((TextBlock)view.FindName("ReadyDetail")).Text.Contains("Hy-MT"))return 7;
        }
        if(args.Length>1) {
            Click(view,"GetReady");
            Pump(()=>((Border)view.FindName("Preparation")).Visibility==Visibility.Collapsed);
            if(!File.Exists(Path.Combine(root,@"runtime\cpu\llama-server.exe")))return 5;
        }
        timer.Stop();
        Console.WriteLine("OK portable model management and home");
        return 0;
    }
}
