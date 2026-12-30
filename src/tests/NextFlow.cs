using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Collections.Generic;
using System.Threading;

public static class NextFlow {
    const BindingFlags Private=BindingFlags.Instance|BindingFlags.NonPublic;
    static object app;
    static Type type;
    static Window window;
    static T Get<T>(string name){return (T)window.FindName(name);}
    static object Call(string name,params object[] args){return type.GetMethod(name,Private).Invoke(app,args);}
    static void Click(string name){
        var b=Get<Button>(name);
        Check(b.IsEnabled,"Disabled: "+name);
        b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static object Field(string name){return type.GetField(name,Private).GetValue(app);}
    static void Set(string name,object value){type.GetField(name,Private).SetValue(app,value);}
    static void Check(bool ok,string why){if(!ok)throw new Exception(why);}
    static void Snapshot(string path){
        var root=(FrameworkElement)window.Content;
        root.Measure(new Size(872,720));root.Arrange(new Rect(0,0,872,720));root.UpdateLayout();
        var bmp=new RenderTargetBitmap(872,720,96,96,PixelFormats.Pbgra32);
        var visual=new DrawingVisual();
        using(var canvas=visual.RenderOpen())canvas.DrawRectangle(window.Background,null,new Rect(0,0,872,720));
        bmp.Render(visual);bmp.Render(root);
        var image=new PngBitmapEncoder();image.Frames.Add(BitmapFrame.Create(bmp));
        using(var file=File.Create(path))image.Save(file);
    }
    static void Pump(Func<bool> until){
        var frame=new DispatcherFrame();
        var expires=DateTime.UtcNow.AddSeconds(100);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(50)};
        timer.Tick+=delegate{if(until()||DateTime.UtcNow>expires)frame.Continue=false;};
        timer.Start();Dispatcher.PushFrame(frame);timer.Stop();
        Check(until(),"Timed out");
    }
    static void Open(params string[] inputs){
        app=Activator.CreateInstance(type,new object[]{inputs});
        window=(Window)Field("ui");
        Set("portableEnabled",false);
    }
    [STAThread]
    public static int Main(string[] args){
        try{
            var root=Path.GetFullPath(args[0]);
            Directory.CreateDirectory(root);
            Environment.SetEnvironmentVariable("SUBTALE_DATA",root);
            new Application();
            SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
            type=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("SubTale");
            string sub=Path.Combine(root,"Sample.en.vtt"),file=Path.Combine(root,"Project.mkv");
            File.WriteAllText(sub,"WEBVTT\n\n01:02.400 --> 01:04.500\nWhere are you going?\n\n01:05.500 --> 01:07.000\nI'm going home.\n");
            File.WriteAllText(file,"fixture");
            Open(sub);
            Check(Get<Button>("TryClip").Visibility==Visibility.Visible,"Sample missing");
            Check(Get<CheckBox>("Extract").IsChecked==false,"VTT filter");
            Click("Settings");
            Get<Expander>("MoreAudio").IsExpanded=true;
            Get<ComboBox>("OutputFormat").SelectedIndex=2;
            Get<CheckBox>("Voices").IsChecked=true;
            Check(Get<ComboBox>("AudioTrack").SelectedIndex==0,"Audio");
            Snapshot(Path.Combine(root,"general.png"));
            Get<ScrollViewer>("GeneralPage").ScrollToVerticalOffset(205);
            Snapshot(Path.Combine(root,"audio.png"));
            Get<CheckBox>("Voices").IsChecked=false;
            Click("Back");
            Check(Get<TextBlock>("Preview").Text.EndsWith(".ass"),"Wrong extension");
            Click("Repair");
            Get<CheckBox>("SyncVideo").IsChecked=true;
            Check(Call("NeededFlags").ToString().Contains("--speech"),"Sync setup");
            Snapshot(Path.Combine(root,"repair.png"));
            Click("Repair");
            Call("RememberQueue",new object[]{new[]{sub}});
            Open(file);
            Call("RememberQueue",new object[]{new[]{file}});
            Call("ForgetQueue");
            Open();
            Check(Get<Border>("ContinueBar").Visibility==Visibility.Visible,"Previous queue lost");
            Snapshot(Path.Combine(root,"queue.png"));
            Click("RecallJob");
            Check(Get<ListBox>("Files").Items.Count==1,"Recall");
            Check(Get<CheckBox>("Extract").IsChecked==false,"Restored steps");
            Call("ForgetQueue");
            if(args.Length==1){
                Set("trying",true);
                type.GetMethod("Update").Invoke(app,new object[]{"{\"sample\":[{\"source\":\"Hello\",\"text\":\"你好\"}]}"});
                Check(((string)Field("sampleText")).Contains("你好"),"Preview content");
            }else{
                var list=Get<ListBox>("Files");
                list.SelectedIndex=0;
                string message=null;
                var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(70)};
                timer.Tick+=delegate{
                    if(Get<Border>("Overlay").Visibility==Visibility.Visible){
                        message=Get<TextBlock>("NoticeText").Text;
                        Snapshot(Path.Combine(root,"sample.png"));
                        Click(Get<Button>("No").Visibility==Visibility.Visible?"No":"Yes");
                    }
                };
                timer.Start();
                Click("TryClip");
                Pump(()=>!(bool)Field("trying")&&Field("running")==null&&!(bool)Field("preparing"));
                timer.Stop();
                Check(message!=null&&message.Contains("Where are you going?"),"Worker preview: "+message+" "+Field("error"));
                Check(list.SelectedIndex==0&&!Directory.GetFiles(root,"*.ass").Any(),"Preview changed queue or output");
            }
            // Simulate an existing file beside a movie and verify the one-click alternative.
            Open(file);
            string same=Path.ChangeExtension(file,".ass");
            File.WriteAllText(same,"source must survive");
            var pack=new System.Web.Script.Serialization.JavaScriptSerializer();
            type.GetMethod("Update").Invoke(app,new object[]{pack.Serialize(new {queue_index=0,path=file,result="skip",detail="exists",output=same,done=1,total=1})});
            Set("completed",true);
            Call("Finish");
            Check(same==(string)Field("existingFile"),"Skipped source missing");
            Click("TryClip");
            Check(Get<CheckBox>("Extract").IsChecked==false&&Get<TextBlock>("Preview").Text.Contains("Project."),"Switch to subtitle");
            Check(File.ReadAllText(same)=="source must survive","Source overwritten");
            if(args.Length>1){
                Open();
                var folder=Path.Combine(root,"watch");
                Directory.CreateDirectory(folder);
                var path=Path.Combine(folder,"Clip.mp4");
                Set("watched",folder);
                File.WriteAllText(path,"fixture");
                Call("PollMedia");Pump(()=>!(bool)Field("polling"));
                var growing=(Dictionary<string,Tuple<long,long,DateTime>>)Field("growing");
                Check(growing.ContainsKey(path)&&Get<ListBox>("Files").Items.Count==0,"New file not buffered");
                var before=growing[path];
                growing[path]=Tuple.Create(before.Item1,before.Item2,DateTime.UtcNow.AddMinutes(-1));
                File.AppendAllText(path,"still writing");
                Call("PollMedia");Pump(()=>!(bool)Field("polling"));
                Check(growing[path].Item1!=before.Item1&&Get<ListBox>("Files").Items.Count==0,"Active writer was queued");
                before=growing[path];growing[path]=Tuple.Create(before.Item1,before.Item2,DateTime.UtcNow.AddMinutes(-1));
                File.WriteAllText(Path.ChangeExtension(path,".ass"),"kept");
                Call("PollMedia");Pump(()=>!(bool)Field("polling")&&!(bool)Field("preparing")&&Field("running")==null);
                Check(Get<ListBox>("Files").Items.Count==1&&(bool)Field("completed"),"Watched job failed");
                Check(File.ReadAllText(Path.ChangeExtension(path,".ass"))=="kept","Watched output overwritten");
                Call("PollMedia");Pump(()=>!(bool)Field("polling"));
                Check(!(bool)Field("preparing")&&Field("running")==null,"Watched file repeated");
                Call("EndWatch");
            }
            Console.WriteLine("NextFlow OK "+root);return 0;
        }catch(Exception ex){Console.WriteLine(ex);return 2;}
    }
}
