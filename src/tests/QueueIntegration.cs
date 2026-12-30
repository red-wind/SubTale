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
public class QueueIntegration : MarshalByRefObject {
    const BindingFlags hidden=BindingFlags.NonPublic|BindingFlags.Instance;
    [STAThread]
    public static int Main(string[] args){
        string dir=Path.GetFullPath(args[1]);
        if(Directory.Exists(dir))throw new IOException("Test directory must be new");
        Directory.CreateDirectory(dir);
        Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
        var host=AppDomain.CreateDomain("SubTale",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var flow=(QueueIntegration)host.CreateInstanceFromAndUnwrap(typeof(QueueIntegration).Assembly.Location,typeof(QueueIntegration).FullName);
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
    public void Run(string dir,string output){
        var app=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var a=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe"));
        var main=a.GetType("SubTale");var editor=a.GetType("SeriesPage");
        string clip=Environment.GetEnvironmentVariable("SUBTALE_TEST_CLIP");
        string config=Environment.GetEnvironmentVariable("SUBTALE_TEST_MODEL_CONFIG");
        if(!String.IsNullOrEmpty(config)){
            Directory.CreateDirectory(Path.Combine(dir,"data"));
            File.Copy(config,Path.Combine(dir,"data","models.json"));
        }
        var paths=Enumerable.Range(1,3).Select(i=>Path.Combine(dir,"Station "+i+".mp4")).ToArray();
        foreach(var file in paths)File.Copy(clip,file);
        var instance=Activator.CreateInstance(main,new object[]{paths});
        var view=(Window)main.GetField("ui",hidden).GetValue(instance);
        var list=(ListBox)view.FindName("Files");
        var extract=(CheckBox)view.FindName("Extract");
        var lang=(ComboBox)view.FindName("OutputLanguage");
        var group=(ComboBox)view.FindName("GroupSize");
        var orig=(ComboBox)view.FindName("OriginalLine");
        var button=(Button)view.FindName("Start");
        lang.SelectedIndex=2;orig.SelectedIndex=2;
        group.Text="2";
        ((RadioButton)view.FindName("ByLanguage")).IsChecked=true;
        Func<int,string> status=i=>(string)list.Items[i].GetType().GetProperty("Text").GetValue(list.Items[i],null);
        var frame=new DispatcherFrame();
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
        string last="";
        var start=DateTime.Now;
        bool extracted=false,translating=false,firstDone=false;
        timer.Tick+=delegate{
            var pair=status(0)+" / "+status(1)+" / "+status(2);
            if(last!=pair){
                Console.WriteLine(pair);last=pair;
                if(status(0)=="已提取")extracted=true;
                if(status(0).StartsWith("翻译中")&&status(1)=="已提取"&&status(2)=="等待中"){
                    translating=true;
                    Render(view,878,710,Path.Combine(output,"SubTale-live-progress.png"));
                }
                if(status(0).StartsWith("完成")&&status(1).StartsWith("完成")&&status(2)!="等待中")firstDone=true;
            }
            if((DateTime.Now-start).TotalSeconds>480||button.Content.ToString()=="开始处理")frame.Continue=false;
        };
        Render(view,878,710,Path.Combine(dir,"before.png"));
        Click(view,"Start");
        timer.Start();Dispatcher.PushFrame(frame);timer.Stop();
        string summary=((TextBlock)view.FindName("Summary")).Text;
        Console.WriteLine(summary);
        Check(summary.Contains("完成 3 个")&&extracted&&firstDone&&translating,"incorrect live queue");
        foreach(var path in paths){
            string text=File.ReadAllText(Path.ChangeExtension(path,"en+orig.srt"));
            Check(text.Contains(" --> ")&&System.Text.RegularExpressions.Regex.IsMatch(text,@"[a-zA-Z]")&&System.Text.RegularExpressions.Regex.IsMatch(text,@"[\u3400-\u9fff]"),"missing language");
        }
        Click(view,"Proof");
        var proof=main.GetField("proof",hidden).GetValue(instance);
        Wait(proof,"busy");
        var page=(UserControl)((ContentControl)view.FindName("ProofHost")).Content;
        Check(((ListBox)page.FindName("Lines")).Items.Count>=3,"review list empty");
        Check(((Button)page.FindName("Listen")).IsEnabled,"movie not linked");
        Click(view,"Back");
        Console.WriteLine("OK bilingual, 3 media files in 2 groups, review opened");
    }
}
