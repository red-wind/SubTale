using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Threading;
using System.Text;

// Run in a private package directory. No speech model, desktop session or user database required.
public class ProofFlow {
    const BindingFlags hidden=BindingFlags.NonPublic|BindingFlags.Instance;
    static object Field(object obj,string n){return obj.GetType().GetField(n,hidden).GetValue(obj);}
    static void Check(bool ok,string why){if(!ok)throw new Exception(why);}
    static void Click(FrameworkElement element,string name){
        var b=(Button)element.FindName(name);
        Check(b.IsEnabled,"disabled "+name);b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static void Wait(object page){
        var frame=new DispatcherFrame();var start=DateTime.Now;
        var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(30)};
        t.Tick+=delegate{if(!(bool)Field(page,"busy")||(DateTime.Now-start).TotalSeconds>22)frame.Continue=false;};
        t.Start();Dispatcher.PushFrame(frame);t.Stop();
        Check(!(bool)Field(page,"busy"),"review timed out");
    }
    static void Render(Window view,int width,int height,string name){
        var grid=(FrameworkElement)view.Content;
        grid.Measure(new Size(width,height));grid.Arrange(new Rect(0,0,width,height));grid.UpdateLayout();
        var image=new RenderTargetBitmap(width,height,96,96,PixelFormats.Pbgra32);
        var bg=new DrawingVisual();
        using(var c=bg.RenderOpen()){c.DrawRectangle(view.Background,null,new Rect(0,0,width,height));}
        image.Render(bg);image.Render(grid);
        var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(image));
        using(var f=File.Create(name))enc.Save(f);
        Check(grid.ActualWidth<=width+1&&grid.ActualHeight<=height+1,"overflow");
    }
    [STAThread] public static int Main(string[] args){
        try{Test(args);return 0;}catch(Exception ex){Console.Error.WriteLine(ex);return 1;}
    }
    static void Test(string[] args){
        string locale=args[0],dir=Path.GetFullPath(args[1]);
        Check(!Directory.Exists(dir),"Test directory must be new");
        Directory.CreateDirectory(dir);
        Environment.SetEnvironmentVariable("SUBTALE_UI",locale);
        Environment.SetEnvironmentVariable("SUBTALE_DATA",Path.Combine(dir,"data"));
        var app=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var paths=new[]{Path.Combine(dir,"North S01E01.srt"),Path.Combine(dir,"North S01E02.srt")};
        var script="1\n00:00:00,800 --> 00:00:03,150\nSam, are you ready?\n\n2\n00:00:04,100 --> 00:00:04,300\nWhat happened here?\n\n3\n00:00:05,200 --> 00:00:10,200\nAfter a long day at the station, we finally caught the last train.\n";
        foreach(string p in paths)File.WriteAllText(p,script);
        var main=Assembly.LoadFrom(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SubTale.exe")).GetType("SubTale");
        var instance=Activator.CreateInstance(main,new object[]{paths});
        var ui=(Window)Field(instance,"ui");
        Check(((CheckBox)ui.FindName("SmartCaps")).IsChecked==true,"smart captions off");
        Check(((Button)ui.FindName("Proof")).Visibility==Visibility.Visible,"missing review action");
        Click(ui,"Proof");
        var review=Field(instance,"proof");
        var page=(UserControl)((ContentControl)ui.FindName("ProofHost")).Content;
        try{
            Wait(review);
            var l=(ListBox)page.FindName("Lines");
            var status=(TextBlock)page.FindName("Status");
            Check(l.Items.Count==6,"missing lines "+status.Text);
            Render(ui,878,710,Path.Combine(dir,"review.png"));
            var mode=(ComboBox)page.FindName("Filter");
            mode.SelectedIndex=1;Wait(review);
            Check(l.Items.Count==4,"expected a short cue and a long line per episode "+l.Items.Count+" "+status.Text);
            mode.SelectedIndex=3;Wait(review);
            Check(l.Items.Count==2,"line break suggestions "+status.Text);
            Render(ui,878,710,Path.Combine(dir,"wrap.png"));
            Click(page,"All");
            app.Dispatcher.BeginInvoke(new Action(()=>Click(ui,"Yes")));
            Click(page,"Replace");Wait(review);
            Check(l.Items.Count==0,"applied line breaks should leave preview");
            Click(page,"Undo");Wait(review);
            Check(l.Items.Count==2,"undo wrapping");
            mode.SelectedIndex=0;Wait(review);
            ((TextBox)page.FindName("Old")).Text="Sam";
            ((TextBox)page.FindName("New")).Text="Samuel";
            Click(page,"Find");Wait(review);
            Check(l.Items.Count==2,"preview "+status.Text);
            Click(page,"All");
            Render(ui,756,602,Path.Combine(dir,"preview.png"));
            Action confirm=()=>app.Dispatcher.BeginInvoke(new Action(()=>Click(ui,"Yes")));
            confirm();Click(page,"Replace");Wait(review);
            Check((bool)((Button)page.FindName("Undo")).IsEnabled,"undo disabled "+status.Text);
            Click(page,"Undo");Wait(review);
            Check(!((Button)page.FindName("Export")).IsEnabled,"undo did not restore");
            ((TextBox)page.FindName("Draft")).Text="Sam, can you hear me?";
            Click(page,"Edit");Wait(review);
            confirm();Click(page,"Export");Wait(review);
            string output=Path.ChangeExtension(paths[0],"reviewed.srt");
            Check(File.Exists(output)&&File.ReadAllText(output).Contains("can you hear me?"),"export "+status.Text);
            Check(paths.All(p=>File.ReadAllText(p)==script),"originals changed");
            Check(!File.Exists(Path.ChangeExtension(paths[1],"reviewed.srt")),"unselected file");
            Click(ui,"Back");
            Check(Field(instance,"proof")==null,"worker left active");
            Console.WriteLine(locale+" 2 episodes, filter, edit, preview, undo, export and exit OK");
        }finally{((IDisposable)review).Dispose();}
    }
}
