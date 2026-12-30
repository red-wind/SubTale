// Exercise the actual WPF host, embedded Python and queue pipe. No model downloads.
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Threading;

public class LiveQueueFlow : MarshalByRefObject {
    const BindingFlags F=BindingFlags.Instance|BindingFlags.NonPublic;
    object app;
    Type type;
    Window window;
    T Get<T>(string id){return (T)window.FindName(id);}
    object Field(string name){return type.GetField(name,F).GetValue(app);}
    void Call(string method,params object[] args){type.GetMethod(method,F).Invoke(app,args);}
    static void Check(bool value,string message){if(!value)throw new Exception(message);}
    static void Pump(Func<bool> ready){
        if(ready())return;
        var frame=new DispatcherFrame();
        var timeout=DateTime.UtcNow.AddSeconds(160);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(25)};
        timer.Tick+=delegate{if(ready()||DateTime.UtcNow>=timeout)frame.Continue=false;};
        timer.Start();Dispatcher.PushFrame(frame);timer.Stop();
        Check(ready(),"Timed out");
    }
    [STAThread]
    public static int Main(string[] args){
        string dir=Path.GetFullPath(args[1]);
        if(Directory.Exists(dir))throw new IOException("New test folder required");
        Directory.CreateDirectory(Path.Combine(dir,"data"));
        Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
        Environment.SetEnvironmentVariable("SUBTALE_UI","zh");
        var host=AppDomain.CreateDomain("SubTale",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var flow=(LiveQueueFlow)host.CreateInstanceFromAndUnwrap(typeof(LiveQueueFlow).Assembly.Location,typeof(LiveQueueFlow).FullName);
        try{flow.Run(dir,args.Length>2?args[2]:"");return 0;}
        catch(Exception e){Console.Error.WriteLine(e);return 1;}
    }
    public void Run(string dir,string clip){
        new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        type=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("SubTale");
        bool suffix=clip=="suffix";
        bool video=clip!=""&&clip!="stop"&&clip!="picker"&&!suffix;
        var more=Path.Combine(dir,"后续 组");
        Directory.CreateDirectory(more);
        var paths=Enumerable.Range(0,4).Select(i=>Path.Combine(i<2?dir:more,"影片 "+i+(video?".mp4":".srt"))).ToArray();
        foreach(var p in paths){
            if(video)File.Copy(clip,p);
            else File.WriteAllText(p,"1\n00:00:01,000 --> 00:00:04,000\n请稍等。\n\n");
        }
        app=Activator.CreateInstance(type,new object[]{new[]{paths[0]}});
        window=(Window)Field("ui");
        Pump(()=>!(bool)Field("preparing"));
        if(suffix){
            Get<CheckBox>("Extract").IsChecked=true;
            Get<CheckBox>("Translate").IsChecked=false;
            Get<RadioButton>("ByLanguage").IsChecked=true;
            var movie=Path.Combine(dir,"Track.mp4");
            var other=Path.ChangeExtension(movie,".mkv");
            Call("AppendFiles",new System.Collections.Generic.List<string>{movie,other,movie},new System.Collections.Generic.List<string>(),0);
            Check(Get<ListBox>("Files").Items.Count==2,"Language suffix guessed before transcription");
            Console.WriteLine("OK defer suffix collision until transcription");return;
        }
        if(!video)Get<Button>("Repair").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Get<ComboBox>("GroupSize").Text="2";
        var list=Get<ListBox>("Files");
        var start=Get<Button>("Start");
        Func<int,string> state=i=>list.Items[i].GetType().GetProperty("Text").GetValue(list.Items[i],null).ToString();
        Check(start.IsEnabled,"No starting file");
        start.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        try{
            Pump(()=>Field("running")!=null);
            var initial=list.Items[0];
            Check(Get<Button>("Add").IsEnabled&&Get<Button>("AddFolder").IsEnabled,"Cannot add while running");
            Check(!Get<Button>("Clear").IsEnabled&&!Get<Button>("Settings").IsEnabled,"Unsafe edit enabled");
            if(video)Pump(()=>state(0).StartsWith("提取中"));
            Action add=delegate{Call("Add",(object)new[]{paths[1],paths[0],paths[1]});};
            if(clip=="picker"){
                Call("ChooseFiles",(Action)delegate{
                    Pump(()=>state(0).StartsWith("完成"));
                    Check(Field("running")!=null,"Worker exited during file selection");
                    add();
                });
            }else add();
            Pump(()=>list.Items.Count==2);
            Check(Object.ReferenceEquals(initial,list.Items[0])&&state(1)=="等待中","Lost current row or duplicate");
            var saved=Directory.GetFiles(Path.Combine(dir,"data","pending")).Single();
            Check(File.ReadAllText(saved).Contains("影片 1"),"Missing appended file in recovery");
            if(clip=="stop"){
                Call("Stop");Pump(()=>Field("running")==null);
                Check(File.Exists(saved)&&File.ReadAllText(saved).Contains("影片 1"),"Stop lost pending tasks");
                Console.WriteLine("OK stopped queue");return;
            }
            if(video){
                Pump(()=>state(0).StartsWith("完成")&&state(1).StartsWith("翻译中"));
                Check(Get<TextBlock>("Batch").Text.Contains("1 / 2"),"Incorrect live total");
            }
            Call("Add",(object)new[]{more});
            Pump(()=>list.Items.Count==4);
            Check(Object.ReferenceEquals(initial,list.Items[0]),"Reset original rows during scan");
            Pump(()=>Field("running")==null);
            var summary=Get<TextBlock>("Summary").Text;
            Console.WriteLine(summary+"  "+Get<TextBlock>("Batch").Text);
            Check(summary.Contains("完成 4 个")&&Get<TextBlock>("Batch").Text.Contains("4 / 4"),"Missing results");
            if(video)Check(Get<TextBlock>("Batch").Text.Contains("3/3"),"Wrong number of live groups");
            Check(Get<ProgressBar>("Total").Value==100&&Enumerable.Range(0,4).All(i=>state(i).StartsWith("完成")),"Incorrect row completion");
            Check(!File.Exists(saved),"Completed queue left in pending");
            Check(Directory.GetFiles(dir,"*.srt",SearchOption.AllDirectories).Length==(video?4:8),"Output count");
            var update=type.GetMethod("Update");
            update.Invoke(app,new object[]{@"{""name"":""eta"",""phase"":""translate"",""asr"":{""status"":""done"",""running"":false,""elapsed"":1,""fraction"":1},""translation"":{""status"":""half"",""fraction"":0.5,""elapsed"":43,""remaining"":4,""running"":false}}"});
            Check(Get<TextBlock>("TimeB").Text.Contains("00:04"),"Setup was included in ETA");
            Console.WriteLine("OK append, folder, recovery, counters, ETA");
        }finally{
            if(Field("running")!=null){Call("Stop");Pump(()=>Field("running")==null);}
        }
    }
}
