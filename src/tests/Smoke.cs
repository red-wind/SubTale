using System;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.IO;

class Smoke {
  [STAThread]
  static int Main(string[] args){
    var app=new Application();
    var window=new SubTale(args.Length==1?new string[]{}:new[]{args[1]});
    Window ui=(Window)typeof(SubTale).GetField("ui",BindingFlags.NonPublic|BindingFlags.Instance).GetValue(window);
    if(ui.Title!="SubTale"||((TextBlock)ui.FindName("PageTitle")).Text!="SubTale"){
        Console.Error.WriteLine("Wrong product name: "+ui.Title);return 28;
    }
    if(!(ui.FindName("Manage") is Button))return 11;
    if(ui.FindName("More")!=null || ui.FindName("CaptionClose")==null || System.Windows.Shell.WindowChrome.GetWindowChrome(ui)==null)return 20;
    if(!(ui.FindName("General") is Button)||!(ui.FindName("OpenLogs") is Button))return 21;
    if(!(ui.FindName("ModelHost") is ContentControl)||!(ui.FindName("SeriesHost") is ContentControl))return 22;
    if(!(ui.FindName("Help") is Button)||!(ui.FindName("Retry") is Button))return 23;
    if(args.Length==1&&((Button)ui.FindName("Empty")).Visibility!=Visibility.Visible)return 5;
    if(args.Length>1){
      if(((ListBox)ui.FindName("Files")).Items.Count!=1)return 4;
      window.Update("{\"log\":\"正在复核译文\"}");
      if(((TextBlock)ui.FindName("Info")).Text!="正在复核译文")return 3;
      window.Update("{\"name\":\"样片 EP01.mkv\",\"asr\":{\"fraction\":1,\"status\":\"完成\",\"elapsed\":12,\"running\":false},\"translation\":{\"fraction\":0.55,\"status\":\"已翻译 55%\",\"elapsed\":18,\"running\":true}}");
      if(((ProgressBar)ui.FindName("P2")).Value<54)return 6;
    }
    FrameworkElement grid=(FrameworkElement)ui.Content;
    grid.Width=Double.NaN;grid.Height=Double.NaN;
    grid.Measure(new Size(800,622));grid.Arrange(new Rect(0,0,800,622));grid.UpdateLayout();
    var bitmap=new RenderTargetBitmap(800,622,96,96,PixelFormats.Pbgra32);
    var visual=new DrawingVisual();
    using(var ctx=visual.RenderOpen()){ctx.DrawRectangle(ui.Background,null,new Rect(0,0,800,622));}
    if(grid.ActualWidth>800||grid.ActualHeight>622)return 7;
    bitmap.Render(visual);bitmap.Render(grid);
    var ep=new PngBitmapEncoder();ep.Frames.Add(BitmapFrame.Create(bitmap));
    using(var f=File.Create(args[0]))ep.Save(f);
    Console.WriteLine("WPF layout and events OK");
    return 0;
  }
}
