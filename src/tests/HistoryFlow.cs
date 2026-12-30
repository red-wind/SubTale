using System;
using System.IO;
using System.Reflection;
using System.Linq;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

// Runs against the actual portable package without touching user data.
public class HistoryFlow : MarshalByRefObject {
    const BindingFlags hidden=BindingFlags.NonPublic|BindingFlags.Instance;
    [STAThread]
    public static int Main(string[] args){
        string dir=Path.GetFullPath(args[1]);
        if(Directory.Exists(dir))throw new IOException("Test directory must be new");
        Directory.CreateDirectory(dir);
        Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
        var host=AppDomain.CreateDomain("SubTale",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var flow=(HistoryFlow)host.CreateInstanceFromAndUnwrap(typeof(HistoryFlow).Assembly.Location,typeof(HistoryFlow).FullName);
        try{flow.Run(dir,Path.GetFullPath(args[2]));return 0;}catch(Exception e){Console.Error.WriteLine(e);return 1;}
    }
    static void Wait(object window,string property){
        var field=window.GetType().GetField(property,hidden);
        Func<bool> pending=()=>field.FieldType==typeof(bool)?(bool)field.GetValue(window):field.GetValue(window)!=null;
        if(!pending())return;
        var d=new DispatcherFrame();var start=DateTime.Now;
        var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
        t.Tick+=delegate{if(!pending()||(DateTime.Now-start).TotalSeconds>20)d.Continue=false;};
        t.Start();Dispatcher.PushFrame(d);t.Stop();
        Check(!pending(),"timed out");
    }
    static void Check(bool ok,string msg){if(!ok)throw new Exception(msg);}
    static void Render(Window view,int w,int h,string name){
        var grid=(FrameworkElement)view.Content;
        grid.Measure(new Size(w,h));grid.Arrange(new Rect(0,0,w,h));grid.UpdateLayout();
        var bitmap=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        var visual=new DrawingVisual();
        using(var ctx=visual.RenderOpen()){ctx.DrawRectangle(view.Background,null,new Rect(0,0,w,h));}
        bitmap.Render(visual);bitmap.Render(grid);
        var ep=new PngBitmapEncoder();ep.Frames.Add(BitmapFrame.Create(bitmap));
        using(var f=File.Create(name))ep.Save(f);
    }
    static void Click(FrameworkElement view,string name){
        var btn=(Button)view.FindName(name);
        Check(btn.IsEnabled,"disabled control "+name);
        btn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static bool HasVisibleText(DependencyObject node,string target){
        var text=node as TextBlock;
        if(text!=null&&text.Text.Contains(target))return true;
        for(int i=0;i<VisualTreeHelper.GetChildrenCount(node);i++)
            if(HasVisibleText(VisualTreeHelper.GetChild(node,i),target))return true;
        return false;
    }
    public void Run(string dir,string output){
        var app=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var a=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe"));
        var main=a.GetType("SubTale");var editor=a.GetType("SeriesPage");
        string code=Environment.GetEnvironmentVariable("SUBTALE_UI");
        var instance=Activator.CreateInstance(main,new object[]{new string[0]});
        var view=(Window)main.GetField("ui",hidden).GetValue(instance);
        string root=Path.Combine(dir,"data","logs");
        Directory.CreateDirectory(root);
        Click(view,"Settings");Click(view,"OpenLogs");
        var dates=(ComboBox)view.FindName("Reports");
        var raw=(TextBox)view.FindName("DocumentText");
        Check(dates.Visibility!=Visibility.Visible&&raw.Text.Length>0,"empty history");
        Click(view,"Help");
        bool en=code=="en";
        string prefix= en?"Review-":"检查-";
        string old=Path.Combine(root,"unknown.txt");
        File.WriteAllText(old,"Custom notes");
        File.SetLastWriteTime(old,DateTime.Now.AddDays(-3));
        string stopped=Path.Combine(root,prefix+"20260106-092306-234567.txt");
        File.WriteAllText(stopped,"[1/4] Paused.mp4\nVAD audio-001\n");
        File.SetLastWriteTime(stopped,DateTime.Now.AddDays(-2));
        string path=Path.Combine(root,prefix+"20260107-143200-123456.txt");
        string log="VAD audio-000001 · 480 / 600 s\n[1/4] Harbor S01E01.mkv\n"+
            (en?"Retrying cues 1–8 · Output limit reached\nDone · Saved Harbor S01E01.srt\n":"第 1–8 条拆分重试 · 模型达到了输出上限\n完成 · 已保存 Harbor S01E01.srt\n")+
            "[2/4] Harbor S01E02.mkv\n"+
            (en?"Cue 34 · Duration too short\nCue 78 · Duration too short\nDone · Saved Harbor S01E02.srt · 2 to review\n":
                "第 34 条显示时间过短\n第 78 条显示时间过短\n完成 · 已保存 Harbor S01E02.srt · 2 处待复核\n")+
            "[3/4] Harbor S01E03.mkv\n"+(en?"Skipped · Output already exists\n":"跳过 · 已存在同名输出\n")+
            "[4/4] Harbor S01E04.mkv\n"+(en?"Failed · File not found\n":"失败 · 文件不存在\n");
        File.WriteAllText(path,log);
        Click(view,"OpenLogs");
        var history=(ListBox)view.FindName("HistoryRows");
        Check(history!=null&&history.Items.Count==4,"expected one result per file, not engine messages");
        Func<int,string,string> read=(i,k)=>history.Items[i].GetType().GetProperty(k).GetValue(history.Items[i],null).ToString();
        Check(read(0,"Detail").Contains("S01E01.srt")&&read(0,"Notes")==""&&read(0,"Title").Contains("E01"),"recovered retry presented as problem");
        Check(read(1,"Notes").Contains("34")&&read(1,"Notes").Contains("78"),"review cue numbers missing");
        Check(read(2,"Detail").Contains(en?"exists":"同名")&&read(3,"Detail").Contains(en?"not found":"不存在"),"missing reasons");
        Check(read(0,"State")!=read(3,"State")&&read(0,"State")!=read(2,"State"),"wrong status");
        Check(raw.Visibility!=Visibility.Visible&&dates.Text.Contains("14:32"),"technical details should be opt-in");
        Render(view,878,710,Path.Combine(output,"SubTale-history-"+code+".png"));
        Render(view,756,602,Path.Combine(output,"SubTale-history-small-"+code+".png"));
        Check(HasVisibleText(dates,"14:32"),"date is not visible in the closed selector");
        Click(view,"LogDetail");
        Check(raw.Visibility==Visibility.Visible&&raw.Text.Contains("audio-000001"),"lost original diagnostics");
        Click(view,"LogDetail");
        Check(history.Visibility==Visibility.Visible,"failed to return to history");
        string success=read(0,"State");
        dates.SelectedIndex=1;
        Check(history.Items.Count==1&&read(0,"State")!=success,"interrupted job reported as done");
        dates.SelectedIndex=2;
        Check(raw.Visibility==Visibility.Visible&&raw.Text=="Custom notes","unrecognized history lost");
        Click(view,"Help");
        Check(raw.Text.Length>500&&history.Visibility!=Visibility.Visible,"history leaked into guide");
        Check(File.ReadAllText(path)==log,"changed old report on disk");
        Console.WriteLine("OK history, grouped warnings, old logs, interrupted jobs, guide "+code);
    }
}
