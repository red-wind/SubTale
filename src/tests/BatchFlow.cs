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
public class BatchFlow : MarshalByRefObject {
    const BindingFlags hidden=BindingFlags.NonPublic|BindingFlags.Instance;
    [STAThread]
    public static int Main(string[] args){
        string dir=Path.GetFullPath(args[1]);
        if(Directory.Exists(dir))throw new IOException("Test directory must be new");
        Directory.CreateDirectory(dir);
        Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
        var host=AppDomain.CreateDomain("SubTale",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var flow=(BatchFlow)host.CreateInstanceFromAndUnwrap(typeof(BatchFlow).Assembly.Location,typeof(BatchFlow).FullName);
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
        string code=Environment.GetEnvironmentVariable("SUBTALE_UI");
        var paths=Enumerable.Range(1,8).Select(i=>Path.Combine(dir,"North S01E0"+i+".mp4")).ToArray();
        foreach(var path in paths)File.WriteAllText(path,"");
        var instance=Activator.CreateInstance(main,new object[]{paths});
        var view=(Window)main.GetField("ui",hidden).GetValue(instance);
        var files=(ListBox)view.FindName("Files");
        var update=main.GetMethod("Update");
        Action<int,string,double> step=(ix,phase,p)=>{
            var lane="{\"running\":true,\"status\":\"27%\",\"elapsed\":11,\"fraction\":0.27}";
            var idle="{\"running\":false,\"status\":\"\",\"elapsed\":0,\"fraction\":0}";
            update.Invoke(instance,new object[]{"{\"queue_index\":"+ix+",\"phase\":\""+phase+"\",\"group\":1,\"groups\":2,\"active_path\":\"Z:/alias/file.mp4\",\"name\":\"North S01E0"+(ix+1)+".mp4\",\"asr\":"+(phase=="asr"?lane:idle)+",\"translation\":"+(phase=="translate"?lane:idle)+"}"});
        };
        Func<int,string> status=i=>{
            object row=files.Items[i];
            if(row is DockPanel)return ((DockPanel)row).Children.OfType<TextBlock>().First().Text;
            return (string)row.GetType().GetProperty("Text").GetValue(row,null);
        };
        string initial=status(0);
        step(2,"ready",0);step(0,"extracted",1);step(1,"asr",.27);
        Check(status(0)!=initial&&status(1).Contains("27")&&status(2)!=initial&&status(3)==initial,"incorrect row status on alias path");
        Render(view,878,710,Path.Combine(output,"SubTale-progress-"+code+".png"));
        step(1,"extracted",1);step(2,"extracted",1);step(0,"translate",.27);
        Check(status(0).Contains("27")&&status(1)==status(2),"translation row");
        update.Invoke(instance,new object[]{"{\"queue_index\":0,\"path\":\"Z:/alias/file.mp4\",\"result\":\"ok\",\"detail\":\"OK\",\"done\":1,\"total\":8}"});
        Check(status(0)!=initial&&!status(0).Contains("27"),"done on alias path");
        Click(view,"Settings");
        var group=(ComboBox)view.FindName("GroupSize");
        var follow=(CheckBox)view.FindName("FollowActive");
        var original=(ComboBox)view.FindName("OriginalLine");
        var extra=(ComboBox)view.FindName("ExtraLanguage");
        Check(group.Text=="5"&&follow.IsChecked==true&&original.SelectedIndex==0&&extra.SelectedIndex==0,"defaults");
        ((ComboBox)view.FindName("OutputLanguage")).SelectedIndex=0;
        ((RadioButton)view.FindName("ByLanguage")).IsChecked=true;
        group.Text="10";follow.IsChecked=false;
        Check(((CheckBox)view.FindName("SmartCaps")).IsChecked==true,"smart caption default");
        ((CheckBox)view.FindName("SmartCaps")).IsChecked=false;
        ((ComboBox)view.FindName("AudioTrack")).SelectedIndex=1;
        original.SelectedIndex=2;extra.SelectedIndex=2;
        var preview=(TextBlock)view.FindName("Preview");
        Check(preview.Text.Contains(".zh+en+orig.srt"),"wrong preview "+preview.Text);
        Render(view,878,710,Path.Combine(output,"SubTale-options-"+code+".png"));
        Click(view,"Back");
        var again=Activator.CreateInstance(main,new object[]{paths});
        var w=(Window)main.GetField("ui",hidden).GetValue(again);
        Check(((ComboBox)w.FindName("GroupSize")).Text=="10"&&((CheckBox)w.FindName("FollowActive")).IsChecked==false,"group settings not saved");
        Check(((TextBlock)w.FindName("Preview")).Text.Contains(".zh+en+orig.srt"),"languages not saved");
        Check(((CheckBox)w.FindName("SmartCaps")).IsChecked==false&&((ComboBox)w.FindName("AudioTrack")).SelectedIndex==1,"speech preferences lost");
        ((ComboBox)w.FindName("OutputLanguage")).SelectedIndex=2;
        Check(!((TextBlock)w.FindName("Preview")).Text.Contains(".en+en"),"duplicate track");
        Click(view,"Settings");Click(view,"Updates");
        Check(((FrameworkElement)view.FindName("UpdatePage")).Visibility==Visibility.Visible,"no update page");
        var version=main.Assembly.GetName().Version.ToString(3);
        Check(((TextBlock)view.FindName("VersionInfo")).Text=="SubTale  "+version,"Unexpected update version");
        Check(((TextBlock)view.FindName("SidebarVersion")).Text=="v"+version,"Unexpected settings version");
        if(!File.Exists(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"app","channel.json")))
            Check(((Button)view.FindName("CheckUpdates")).Visibility==Visibility.Collapsed,"Checks offered without an update channel");
        Render(view,878,710,Path.Combine(output,"SubTale-updates-"+code+".png"));
        if(code=="zh"){
            Click(view,"Back");
            var pool=(System.Collections.Generic.List<string>)main.GetField("pool",hidden).GetValue(instance);
            pool.Clear();
            for(int j=0;j<10000;j++)pool.Add(Path.Combine(dir,new string('a',180)+"-"+j+".mp4"));
            var watch=System.Diagnostics.Stopwatch.StartNew();
            main.GetMethod("Refilter",hidden).Invoke(instance,null);
            Check(files.Items.Count==10000,"10k list missing");
            var codec=main.GetField("json",hidden).GetValue(instance);
            var serialize=codec.GetType().GetMethod("Serialize",new[]{typeof(object)});
            var input=(string)serialize.Invoke(codec,new object[]{pool.ToArray()});
            Check(input.Length>2100000,"test did not cover a large job");
            step(9999,"translate",.27);
            Check(status(9999).Contains("27")&&status(0)==initial,"10k progress on wrong item");
            Console.WriteLine("10,000 rows rendered as data + serialized "+input.Length+" chars + last row updated: "+watch.ElapsedMilliseconds+" ms");
        }
        Console.WriteLine("OK row state, batches, languages, updates "+code);
    }
}
