using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Text;
using System.Collections.Generic;
public class ExplorerFlow {
    delegate bool Visit(IntPtr h,IntPtr ctx);
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint tid,Visit fn,IntPtr ctx);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent,Visit fn,IntPtr ctx);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder text,int max);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder text,int max);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,int msg,IntPtr w,IntPtr l);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [STAThread] static int Main(string[] args){
        var type=Assembly.LoadFrom(Path.GetFullPath(args[0])).GetType("ExplorerFolder");
        var call=type.GetMethod("Pick",BindingFlags.Static|BindingFlags.NonPublic);
        var tid=GetCurrentThreadId();
        var title="SubTale folder picker test "+Guid.NewGuid().ToString("N");
        bool address=false;
        var check=new Thread(delegate(){
            for(int i=0;i<100;i++){
                Thread.Sleep(90);
                IntPtr dialog=IntPtr.Zero;
                EnumThreadWindows(tid,delegate(IntPtr h,IntPtr ctx){
                    var text=new StringBuilder(200);GetWindowText(h,text,200);
                    if(text.ToString()==title)dialog=h;
                    return true;
                },IntPtr.Zero);
                if(dialog==IntPtr.Zero)continue;
                var classes=new HashSet<string>();
                EnumChildWindows(dialog,delegate(IntPtr h,IntPtr ctx){
                    var text=new StringBuilder(200);GetClassName(h,text,200);classes.Add(text.ToString());
                    return true;
                },IntPtr.Zero);
                address=classes.Contains("Breadcrumb Parent")||classes.Contains("Address Band Root");
                if((address&&i>3)||i>40){
                    Console.WriteLine("Explorer address bar: "+address+" ("+String.Join(", ",classes)+")");
                    PostMessage(dialog,0x111,(IntPtr)2,IntPtr.Zero);
                    return;
                }
            }
        });
        check.IsBackground=true;check.Start();
        object picked=call.Invoke(null,new object[]{null,title});
        check.Join();
        return address&&picked==null?0:1;
    }
}
