using System;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Linq;
public class LibraryFlow : MarshalByRefObject {
    [STAThread]
    public static int Main(string[] args){
        var host=AppDomain.CreateDomain("Models",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var test=(LibraryFlow)host.CreateInstanceFromAndUnwrap(typeof(LibraryFlow).Assembly.Location,typeof(LibraryFlow).FullName);
        return test.Run(Path.GetFullPath(args[1]));
    }
    static bool WaitFor(Func<bool> fn, int timeout){
        var d=new DispatcherFrame();var start=DateTime.Now;
        var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(70)};
        t.Tick+=delegate{if(fn()||(DateTime.Now-start).TotalSeconds>timeout)d.Continue=false;};
        t.Start(); Dispatcher.PushFrame(d);t.Stop();
        return fn();
    }
    static void Click(UserControl view,string name){
        ((Button)view.FindName(name)).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static void Done(UserControl view){
        if(!WaitFor(()=>((Button)view.FindName("Apply")).IsEnabled,125))throw new Exception("UI timeout");
        var msg=(TextBlock)view.FindName("Message");
        Console.WriteLine(msg.Text);
        if(msg.Foreground==Brushes.Firebrick)throw new Exception(msg.Text);
    }
    static Button Card(UserControl view,string id,string action){
        var list=(StackPanel)view.FindName("ModelList");
        var wrapper=list.Children.OfType<Border>().Single(b=>((string)b.Tag).StartsWith(id));
        return ((StackPanel)wrapper.Child).Children.OfType<WrapPanel>().Single().Children.OfType<Button>().Single(b=>(string)b.Tag==action);
    }
    public int Run(string fixtures){
        var data=Environment.GetEnvironmentVariable("SUBTALE_DATA");
        if(String.IsNullOrEmpty(data)||Directory.Exists(data))throw new Exception("Fresh settings required");
        var app=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var type=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("ModelPage");
        string model=Path.Combine(fixtures,"测试 GGUF.gguf");
        string folder=Path.Combine(fixtures,"试用 CT2");
        string file=Path.Combine(data,"models.json");
        for(int pass=0;pass<2;pass++){
            var instance=Activator.CreateInstance(type);
            var view=(UserControl)type.GetField("View").GetValue(instance);
            type.GetMethod("Start").Invoke(instance,null);
            Done(view);
            Click(view,"LibraryBtn");
            if(pass==0){
                foreach(string path in new[]{folder,model}){
                    ((TextBox)view.FindName("LocalPath")).Text="\""+path+"\"";
                    Click(view,"AddPath");Done(view);
                }
                if(File.Exists(file))throw new Exception("applied without saving");
                Card(view,"local-","verify-one").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));Done(view);
                Click(view,"Apply");Done(view);
                if(!File.Exists(file)||(bool)type.GetProperty("Modified").GetValue(instance,null))throw new Exception("settings not saved");
            }
            if(!((ComboBox)view.FindName("Translate")).SelectedItem.ToString().Contains("测试 GGUF")||
               !((ComboBox)view.FindName("Speech")).SelectedItem.ToString().Contains("试用 CT2"))throw new Exception("incorrect model selection");
            if(pass==1){
                var saved=File.ReadAllText(file);
                Card(view,"local-","detach").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));Done(view);
                if(!((ComboBox)view.FindName("Speech")).SelectedItem.ToString().Contains("试用 CT2")||
                    ((ComboBox)view.FindName("Translate")).SelectedIndex!=0)throw new Exception("bad detach");
                Card(view,"qw4","select").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                if(!((ComboBox)view.FindName("Translate")).SelectedItem.ToString().Contains("Qwen3"))throw new Exception("selection");
                if(!File.Exists(model)||File.ReadAllText(file)!=saved)throw new Exception("external file or settings changed");
            }
            ((IDisposable)instance).Dispose();
        }
        Console.WriteLine("OK linked, verified, saved, reopened, detached one, kept original models");
        return 0;
    }
}
