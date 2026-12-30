using System;
using System.IO;
using System.Windows;
using System.Diagnostics;

public static class UpdateHost {
    [STAThread]
    public static int Main(string[] args){
        string root=Directory.GetParent(AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\')).FullName;
        bool zh=System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="zh";
        try{
            if(args.Length==1&&args[0]=="--local"){
                string dir=ExplorerFolder.Pick(null,zh?"选择 SubTale 的原安装目录":"Select the installed SubTale folder");
                if(dir==null)return 0;
                if(MessageBox.Show((zh?"请关闭 SubTale。确认只更新此目录内的程序文件？":"Close SubTale. Update program files in this folder?")+"\n"+dir,
                    "SubTale",MessageBoxButton.YesNo,MessageBoxImage.Question)!=MessageBoxResult.Yes)return 0;
                UpdateCore.LocalUpgrade(root,dir);
                MessageBox.Show(zh?"更新完成，模型和设置已保留。":"Updated. Models and settings retained.","SubTale");
                return 0;
            }
            if(args.Length!=3||args[0]!="--apply")return 2;
            int pid=Int32.Parse(args[1]);
            try{
                using(var parent=Process.GetProcessById(pid)){
                    if(!parent.WaitForExit(30000))throw new TimeoutException("SubTale");
                }
            }catch(ArgumentException){} // Parent already exited.
            UpdateCore.Install(root,args[2]);
            Process.Start(new ProcessStartInfo(UpdateCore.Launcher(root)){WorkingDirectory=root,UseShellExecute=false});
            return 0;
        }catch(Exception e){
            MessageBox.Show((zh?"更新未完成。请关闭其他窗口，或使用新版完整安装包。":"Update incomplete. Close other instances or run the latest full setup.")+"\n"+e.Message,"SubTale");
            return 1;
        }
    }
}
