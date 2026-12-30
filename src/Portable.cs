using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;

public sealed partial class SubTale {
    sealed class Readiness {
        public string message{get;set;} public string selected{get;set;} public string error{get;set;}
        public long done{get;set;} public long total{get;set;} public long needed{get;set;}
        public bool ready{get;set;}
    }
    Process preparation;
    int generation;
    bool preparing,paused,portableEnabled;
    string offeredFlags,observedFlags;
    long advertised;
    string NeededFlags(){
        string tracks=Translating?String.Concat(SubLines().Where(c=>c!="orig").Select(c=>" --target "+c)):"";
        return (Extracting||SyncRequested?" --speech":"")+(Translating?" --translation"+tracks:"")+(Extracting&&options.speakers?" --speakers":"");
    }
    void RecheckSteps(){
        if(portableEnabled&&!preparing&&page=="Home"&&observedFlags!=(items.Count==0?"":NeededFlags()))CheckPreparation(false,false);
    }
    static string Bytes(long value){
        return value>=1000000000?(value/1e9).ToString("0.00")+" GB":(value/1e6).ToString("0.#")+" MB";
    }
    void ConfigurePortable(){
        portableEnabled=true;
        Get<Button>("ChooseLocal").Content=T("使用已有模型","Use local models");
        Get<Button>("Diagnose").Content=T("检查运行环境","Check files");
        Get<Button>("ChooseLocal").Click+=delegate{if(Navigate("Manage"))models.BrowseLibrary();};
        Get<Button>("GetReady").Click+=delegate{
            if(preparing){paused=true;StopPreparation();}
            else CheckPreparation(false,true);
        };
        Label("ShortcutInfo").Text=T("快捷方式可选，适用于桌面和右键“发送到”。","Optional shortcuts for the desktop and Send to menu.");
        Get<Button>("ShortcutAdd").Content=T("添加快捷方式","Add shortcuts");
        Get<Button>("ShortcutRemove").Content=T("移除","Remove");
        Get<Button>("ShortcutAdd").Click+=delegate{ChangeLinks(true);};
        Get<Button>("ShortcutRemove").Click+=delegate{ChangeLinks(false);};
        ui.Loaded+=delegate{if(page=="Home"&&running==null&&!preparing)CheckPreparation(false,false);};
    }
    async void ChangeLinks(bool addLinks){
        var a=Get<Button>("ShortcutAdd");var b=Get<Button>("ShortcutRemove");
        a.IsEnabled=b.IsEnabled=false;
        try{
            await Worker(addLinks?"add-links":"remove-links",false);
            Label("ShortcutInfo").Text=addLinks?T("快捷方式已添加。","Shortcuts added."):T("已移除此目录的快捷方式。","Shortcuts removed for this copy.");
        }catch(Exception){Label("ShortcutInfo").Text=T("无法更改快捷方式，请检查是否已有同名快捷方式。","Check for shortcuts with the same name.");}
        finally{a.IsEnabled=b.IsEnabled=true;}
    }
    void StopPreparation(){
        var proc=preparation;
        if(proc!=null)try{if(!proc.HasExited)proc.Kill();}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
    }
    void ShowReady(string title,string detail,string action){
        var banner=Get<Border>("Preparation");
        banner.Visibility=Visibility.Visible;
        Label("ReadyTitle").Text=title;Label("ReadyTitle").ToolTip=title;
        Label("ReadyDetail").Text=detail;Label("ReadyDetail").ToolTip=detail;
        Get<Button>("GetReady").Content=action;
    }
    async Task<Readiness> Worker(string args,bool progress){
        string file=Path.Combine(home,@"app\portable.py");
        var info=new ProcessStartInfo(Path.Combine(home,@"python\python.exe"),"-B -X utf8 -u "+Quote(file)+" "+args){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=home,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
        info.EnvironmentVariables["SUBTALE_UI"]=Lang.Code;
        using(var process=Process.Start(info)){
            if(progress)preparation=process;
            try{
                var result=await Task.Run(async delegate{
                    var codec=new JavaScriptSerializer();
                    var stderr=process.StandardError.ReadToEndAsync();
                    Readiness state=null;
                    string line;
                    while((line=await process.StandardOutput.ReadLineAsync())!=null){
                        var update=codec.Deserialize<Readiness>(line);
                        if(update.message==null){state=update;continue;}
                        if(progress)Post(delegate{
                            if(preparation!=process||paused)return;
                            var bar=Get<ProgressBar>("ReadyBar");
                            bar.IsIndeterminate=update.total<=0;
                            bar.Value=100.0*update.done/Math.Max(1,update.total);
                            ShowReady(update.message,Bytes(update.done)+" / "+Bytes(update.total)+"   ·   "+bar.Value.ToString("0")+"%",T("暂停","Pause"));
                        });
                    }
                    process.WaitForExit();
                    string diagnostic=await stderr;
                    if(state!=null&&state.error!=null)throw new Exception(state.error);
                    if(state==null||process.ExitCode!=0){
                        Debug.WriteLine(diagnostic);
                        throw new Exception(T("请完整解压到可写入的文件夹后重试。","Extract the entire ZIP to a writable folder and retry."));
                    }
                    return state;
                });
                return result;
            }finally{if(progress)preparation=null;}
        }
    }
    void Preparing(bool active){
        preparing=active;
        var bar=Get<ProgressBar>("ReadyBar");
        bar.Visibility=Show(active);bar.IsIndeterminate=active;bar.Value=0;
        Get<Button>("ChooseLocal").Visibility=Show(!active);
        Busy(active);
        if(active){
            start.IsEnabled=false;
            start.Content=T("准备中…","Preparing…");
            ShowReady(T("正在检查本地文件…","Checking local files…"),T("已下载的部分会保留。","Partial downloads are kept."),T("暂停","Pause"));
        }
    }
    async void CheckPreparation(bool launch,bool manual){
        if(closed||running!=null||preparing||scanning)return;
        bool active=launch||manual;
        bool startAfter=false;
        int current=++generation;
        if(active){paused=false;Preparing(true);}
        string flags=observedFlags=NeededFlags();
        if(!active&&(items.Count==0||flags=="")){observedFlags="";Get<Border>("Preparation").Visibility=Visibility.Collapsed;return;}
        try{
            var s=await Worker("inspect"+flags,active);
            if(closed||current!=generation||paused||running!=null)return;
            if(!active){
                offeredFlags=flags;advertised=s.needed;
                if(s.ready)Get<Border>("Preparation").Visibility=Visibility.Collapsed;
                else ShowReady(s.needed>0?T("还需下载 ","Download required · ")+Bytes(s.needed):
                    T("已找到本地文件","Local files found"),s.selected,s.needed>0?T("下载并准备","Download"):T("准备使用","Prepare"));
                return;
            }
            if(!s.ready){
                if(s.needed>0&&(launch||offeredFlags!=flags||s.needed>advertised)&&!Confirm(T("本次处理还需下载 ","This task needs ")+Bytes(s.needed)+
                   T("，准备好后自动开始。已有模型可在主界面选择。"," of downloads. Processing will start automatically. You can also link local models on the home screen.")+"\n\n"+s.selected)){
                    offeredFlags=flags;advertised=s.needed;
                    ShowReady(T("还需下载 ","Download required · ")+Bytes(s.needed),s.selected,T("下载并准备","Download"));
                    return;
                }
                offeredFlags=flags;advertised=s.needed;
                s=await Worker("prepare"+flags,true);
                if(paused||closed)return;
                if(!s.ready)throw new Exception(T("仍有文件未就绪，请重试。","Some files are still missing. Retry."));
            }
            Get<Border>("Preparation").Visibility=Visibility.Collapsed;
            Info(T("本地文件已就绪。","Local files are ready."));
            startAfter=launch;
        }catch(Exception ex){
            if(!closed&&current==generation&&!paused)
                ShowReady(T("准备未完成","Setup incomplete"),ex.GetBaseException().Message,T("重试","Retry"));
        }finally{
            if(active&&!closed&&current==generation){
                Preparing(false);
                if(!startAfter){trying=false;if(watchBatch)EndWatch();}
                if(paused)ShowReady(T("已暂停","Paused"),T("已下载的部分会保留。","Partial downloads are kept."),T("继续","Resume"));
                else if(startAfter)RunBatch();
            }
        }
    }
}
