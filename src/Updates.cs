using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

public sealed partial class SubTale {
    bool downloading,checking;
    UpdateCore.Plan update;
    string OptIn{get{return Path.Combine(Lang.DirectoryPath,"auto-update.txt");}}
    string LastCheck{get{return Path.Combine(Lang.DirectoryPath,"last-check.txt");}}
    void ConfigureUpdates(){
        var check=Get<Button>("CheckUpdates");
        var enable=Get<CheckBox>("AutoCheck");
        var install=Get<Button>("InstallUpdate");
        string version=typeof(SubTale).Assembly.GetName().Version.ToString(3);
        Label("SidebarVersion").Text="v"+version;
        Label("VersionInfo").Text="SubTale  "+version;
        if(!UpdateCore.Configured(home)){
            check.Visibility=Get<StackPanel>("AutoCheckOptions").Visibility=Label("UpdateHint").Visibility=Visibility.Collapsed;
            Label("UpdateStatus").Text=T("升级前请退出程序，备份自定义的 model-sources.json。\n将新版解压到原目录，保留 models、runtime 和 data 文件夹。","Close SubTale and extract the update here. Keep models, runtime and data. Back up model-sources.json if you edited it.");
            return;
        }
        Label("UpdateStatus").Text=T("可以手动检查，也可开启更新提醒。","Check manually or turn on notifications.");
        enable.IsChecked=File.Exists(OptIn);
        enable.Click+=delegate{
            try{
                Directory.CreateDirectory(Lang.DirectoryPath);
                if(enable.IsChecked==true)File.WriteAllText(OptIn,"1");else File.Delete(OptIn);
            }catch(Exception e){enable.IsChecked=File.Exists(OptIn);Notice(e.Message);}
        };
        check.Click+=delegate{CheckNow();};
        install.Click+=delegate{DownloadUpdate();};
        ui.Loaded+=delegate{
            if(enable.IsChecked==true&&(!File.Exists(LastCheck)||(DateTime.UtcNow-File.GetLastWriteTimeUtc(LastCheck)).TotalHours>=24))CheckNow();
        };
    }
    async void CheckNow(){
        if(checking||downloading)return;
        checking=true;
        Get<Button>("CheckUpdates").IsEnabled=false;
        var install=Get<Button>("InstallUpdate");
        install.Visibility=Label("ReleaseNotes").Visibility=Visibility.Collapsed;
        var status=Label("UpdateStatus");
        status.Text=T("正在检查更新…","Checking for updates…");
        try{
            Directory.CreateDirectory(Lang.DirectoryPath);
            File.WriteAllText(LastCheck,DateTime.UtcNow.ToString("o"));
            var found=await Task.Run(()=>UpdateCore.Check(home,UpdateCore.Fetch));
            if(closed)return;
            update=found;
            Label("SettingsLabel").Text=found==null?T("设置","Settings"):T("有新版本","Update available");
            if(found==null){status.Text=T("已是最新版本。","You’re up to date.");return;}
            string title=T("新版本 ","New version ")+new Version(found.release.version).ToString(3);
            status.Text=title+"  ·  "+(found.full?T("运行组件有变化，请使用新版完整安装包。","Runtime changed. Use the full installer."):
                String.Format(T("{0} 个文件，约 {1:0.#} KB","{0} files, about {1:0.#} KB"),found.changes.Length,found.changes.Sum(f=>f.size)/1024.0));
            Label("ReleaseNotes").Text=found.release.notes;
            Label("ReleaseNotes").Visibility=Visibility.Visible;
            install.Visibility=Show(!found.full);
        }catch(Exception){
            update=null;
            Label("SettingsLabel").Text=T("设置","Settings");
            status.Text=T("无法获取或验证更新。请稍后重试，当前版本不受影响。","Could not retrieve or verify the update. Try later. Your installation is unchanged.");
        }finally{checking=false;Get<Button>("CheckUpdates").IsEnabled=true;}
    }
    async void DownloadUpdate(){
        if(update==null||downloading||running!=null||scanning||page!="Updates")return;
        if(!Confirm(T("下载并重启以更新？当前队列会清空，已保存的字幕会保留。","Download and restart? This clears the queue. Saved subtitles will stay on disk.")))return;
        var bar=Get<ProgressBar>("UpdateProgress");
        var install=Get<Button>("InstallUpdate");
        var check=Get<Button>("CheckUpdates");
        downloading=true;
        bar.Value=0;bar.Visibility=Visibility.Visible;
        install.IsEnabled=check.IsEnabled=false;
        try{
            string id=await Task.Run(()=>UpdateCore.Prepare(home,update,UpdateCore.Fetch,
                (n,total)=>Post(()=>bar.Value=100.0*n/total)));
            using(var parent=Process.GetCurrentProcess()){
                var info=new ProcessStartInfo(Path.Combine(home,@"app\UpdateHost.exe"),"--apply "+parent.Id+" "+id){
                    WorkingDirectory=home,UseShellExecute=false,CreateNoWindow=true};
                using(Process.Start(info)){}
            }
            downloading=false;
            ui.Close();
        }catch(Exception){
            Label("UpdateStatus").Text=T("下载或校验失败。请重试，当前版本未更改。","Download or verification failed. Retry when ready. Your installation is unchanged.");
        }finally{
            downloading=false;
            bar.Visibility=Visibility.Collapsed;
            install.IsEnabled=check.IsEnabled=true;
        }
    }
}
