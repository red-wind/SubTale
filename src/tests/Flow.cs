using System;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

// Run headless against the installed executable in a private application domain.
public sealed class Flow : MarshalByRefObject{
  [STAThread]
  static int Main(string[] args){
    var domain=AppDomain.CreateDomain("Acceptance",null,new AppDomainSetup{ApplicationBase=Path.GetFullPath(args[0])});
    var flow=(Flow)domain.CreateInstanceFromAndUnwrap(typeof(Flow).Assembly.Location,typeof(Flow).FullName);
    return flow.Run(Path.GetFullPath(args[1]),args.Length>2?Path.GetFullPath(args[2]):null,args.Length>3&&args[3]=="translate");
  }
  public int Run(string dir,string media,bool translate){
    if(Directory.Exists(dir))throw new IOException("Choose an empty new test directory");
    Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
    var app=new Application();
    var type=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("SubTale");
    bool english=Environment.GetEnvironmentVariable("SUBTALE_UI")=="en";
    string f=Path.Combine(dir,"中文 & test.srt");
    Directory.CreateDirectory(dir);
    if(media!=null){
        f=Path.Combine(dir,"Demo"+Path.GetExtension(media));
        File.Copy(media,f);
    }else File.WriteAllText(f,english?"1\n00:00:01,000 --> 00:00:04,000\n我把护照忘在火车站了。\n":"1\n00:00:01,000 --> 00:00:03,000\n这是一条测试。”}, {\n");
    var view=Activator.CreateInstance(type,new object[]{new[]{f}});
    var ui=(Window)type.GetField("ui",BindingFlags.NonPublic|BindingFlags.Instance).GetValue(view);
    if(media!=null){
        ((ComboBox)ui.FindName("OutputLanguage")).SelectedIndex=english?2:0;
        ((CheckBox)ui.FindName("Translate")).IsChecked=translate;
        ((RadioButton)ui.FindName(translate&&!english?"ByTitle":"ByLanguage")).IsChecked=true;
    }else if(!english)((Button)ui.FindName("Repair")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    else ((RadioButton)ui.FindName("ByLanguage")).IsChecked=true;
    var btn=(Button)ui.FindName("Start");
    if(!btn.IsEnabled)throw new Exception("Start disabled");
    Console.WriteLine(((TextBlock)ui.FindName("Preview")).Text);
    string[] previous=Directory.GetDirectories(Path.GetTempPath(),"SubTale-job-*");
    btn.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    var start=DateTime.Now;
    var frame=new DispatcherFrame();
    var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(100)};
    t.Tick+=delegate{if((DateTime.Now-start).TotalSeconds>(media!=null?600:english?120:15)||btn.Content.ToString()==(english?"Start":"开始处理"))frame.Continue=false;};
    t.Start();Dispatcher.PushFrame(frame);t.Stop();
    var summary=((TextBlock)ui.FindName("Summary")).Text;
    Console.WriteLine(summary);
    Console.WriteLine(((TextBlock)ui.FindName("Info")).Text);
    var logs=(Button)ui.FindName("LastReport");
    if(logs.Visibility!=Visibility.Visible)return 10;
    logs.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    var history=(ListBox)ui.FindName("HistoryRows");
    if(history.Visibility!=Visibility.Visible||history.Items.Count!=1||app.Windows.Count!=1)return 11;
    var item=history.Items[0];
    if((string)item.GetType().GetProperty("Title").GetValue(item,null)!=Path.GetFileName(f)||
       (string)item.GetType().GetProperty("Result").GetValue(item,null)!="ok")return 13;
    ((Button)ui.FindName("Back")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    if(((ListBox)ui.FindName("Files")).Items.Count!=1)return 12;
    if(media!=null){
        string output=Path.Combine(dir,translate&&!english?"Demo.srt":"Demo.en.srt");
        if(!File.Exists(output))return 8;
        Console.WriteLine("Cues "+System.Text.RegularExpressions.Regex.Matches(File.ReadAllText(output)," --> ").Count);
        return summary.Contains(english?"Done 1":"完成 1 个")?0:9;
    }
    if(english){
        if(!summary.Contains("Done 1"))return 6;
        string result=File.ReadAllText(Path.Combine(dir,"中文 & test.en.srt"));
        Console.WriteLine(result);
        return (result.Contains("passport")&&result.Contains("00:00:01,000 --> 00:00:04,000")&&File.ReadAllText(f).Contains("护照"))?0:7;
    }
    if(!summary.Contains("完成 1 个"))return 2;
    if(!File.ReadAllText(f).Contains("}"))return 3;
    if(!File.ReadAllText(Path.Combine(dir,"中文 & test.修复.srt")).Contains("这是一条测试。\r\n"))return 4;
    foreach(string sub in Directory.GetDirectories(Path.GetTempPath(),"SubTale-job-*"))
       if(Array.IndexOf(previous,sub)<0)return 5;
    return 0;
  }
}
