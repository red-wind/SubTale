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
public class ModelFlow : MarshalByRefObject {
    [STAThread]
    public static int Main(string[] args){
        var host=AppDomain.CreateDomain("Models",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
        var test=(ModelFlow)host.CreateInstanceFromAndUnwrap(typeof(ModelFlow).Assembly.Location,typeof(ModelFlow).FullName);
        return test.Run(Path.GetFullPath(args[1]));
    }
    static bool WaitFor(Func<bool> fn, int timeout){
        var d=new DispatcherFrame();var start=DateTime.Now;
        var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(70)};
        t.Tick+=delegate{if(fn()||(DateTime.Now-start).TotalSeconds>timeout)d.Continue=false;};
        t.Start(); Dispatcher.PushFrame(d);t.Stop();
        return fn();
    }
    static void Select(ComboBox box,string text){
        var found=box.Items.Cast<object>().First(e=>e.ToString().Contains(text));
        box.SelectedItem=found;
    }
    public int Run(string dest){
        var app=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        string exe=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe");
        var type=Assembly.LoadFrom(exe).GetType("ModelPage");
        var instance=Activator.CreateInstance(type);
        var view=(UserControl)type.GetField("View").GetValue(instance);
        var shell=new Window{Content=view,Background=Brushes.WhiteSmoke};
        var apply=(Button)view.FindName("Apply");var form=(StackPanel)view.FindName("Form");
        type.GetMethod("Start").Invoke(instance,null);
        var msg=(TextBlock)view.FindName("Message");
        if(!WaitFor(()=>apply.IsEnabled,12)){Console.WriteLine("Status failed: "+msg.Text);return 2;}
        Console.WriteLine(((TextBlock)view.FindName("Hardware")).Text);
        bool english=Environment.GetEnvironmentVariable("SUBTALE_UI")=="en";
        var local=Environment.GetEnvironmentVariable("SUBTALE_TEST_LINK");
        if(!String.IsNullOrEmpty(local)){
            type.GetMethod("Run",BindingFlags.NonPublic|BindingFlags.Instance).Invoke(instance,new object[]{"link",local});
            if(!WaitFor(()=>apply.IsEnabled,160)){Console.WriteLine("Link timed out");return 8;}
            if(!((TextBlock)view.FindName("Linked")).Text.Contains("Whisper")){Console.WriteLine("Link error "+msg.Text);return 9;}
        }
        if(english){
            if(!apply.Content.ToString().Contains("Save"))return 10;
            Console.WriteLine(((TextBlock)view.FindName("Linked")).Text);
        }
        FrameworkElement grid=view;
        grid.Measure(new Size(720,677));grid.Arrange(new Rect(0,0,720,677));grid.UpdateLayout();
        var bitmap=new RenderTargetBitmap(720,677,96,96,PixelFormats.Pbgra32);
        var visual=new DrawingVisual();
        using(var ctx=visual.RenderOpen()){ctx.DrawRectangle(shell.Background,null,new Rect(0,0,720,677));}
        bitmap.Render(visual);bitmap.Render(grid);
        var ep=new PngBitmapEncoder();ep.Frames.Add(BitmapFrame.Create(bitmap));
        using(var f=File.Create(dest))ep.Save(f);
        var src=(ComboBox)view.FindName("Source");
        if(english){
            Select(src,"Custom");
            if(((TextBox)view.FindName("Address")).Visibility!=Visibility.Visible)return 11;
            if(local!=null){
                ((Button)view.FindName("Detach")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                if(!WaitFor(()=>apply.IsEnabled,20)||((TextBlock)view.FindName("Linked")).Text.Contains("Whisper"))return 12;
            }
            return 0;
        }
        Select(src,"自定义");
        if(((TextBox)view.FindName("Address")).Visibility!=Visibility.Visible)return 3;
        Select(src,"仅中国大陆");
        Select((ComboBox)view.FindName("Speech"),"Base");
        Select((ComboBox)view.FindName("Translate"),"1.8B");
        if(((Grid)view.FindName("Rules")).IsEnabled)return 4;
        ((ComboBox)view.FindName("Translate")).SelectedIndex=0;
        Select((ComboBox)view.FindName("RuleLang"),"英语");
        Select((ComboBox)view.FindName("RuleModel"),"1.8B");
        Select((ComboBox)view.FindName("RuleLang"),"日语");
        Select((ComboBox)view.FindName("RuleModel"),"Qwen3");
        apply.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(!WaitFor(()=>apply.IsEnabled,100)){Console.WriteLine("timeout");return 5;}
        Console.WriteLine(msg.Text);
        if(!msg.Text.Contains("已就绪"))return 6;
        if(!((TextBlock)view.FindName("Policy")).Text.Contains("英语"))return 7;
        return 0;
    }
}
