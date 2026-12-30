using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Automation;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shell;
using System.Windows.Threading;

public sealed partial class SubTale {
  string page="Home";
  ModelPage models;
  SeriesPage series;
  ProofPage proof;
  DispatcherFrame question;
  bool accepted;
  static readonly string[] sections={"General","Manage","OpenLogs","Help","Updates"};
  static Visibility Show(bool visible){return visible?Visibility.Visible:Visibility.Collapsed;}
  [DllImport("dwmapi.dll")]
  static extern int DwmSetWindowAttribute(IntPtr handle,int attribute,ref int value,int size);

  void ConfigureShell(){
    var chrome=new WindowChrome{CaptionHeight=62,ResizeBorderThickness=new Thickness(6),
      GlassFrameThickness=new Thickness(1),UseAeroCaptionButtons=false,CornerRadius=new CornerRadius(11)};
    WindowChrome.SetWindowChrome(ui,chrome);
    foreach(var name in new[]{"WindowActions","Settings","EditNames","Back"})
      WindowChrome.SetIsHitTestVisibleInChrome(Get<FrameworkElement>(name),true);
    ui.SourceInitialized+=delegate{
      int round=2;
      DwmSetWindowAttribute(new WindowInteropHelper(ui).Handle,33,ref round,sizeof(int));
      UpdateCaption();
    };
    ui.StateChanged+=delegate{UpdateCaption();};
    foreach(var key in new[]{"CaptionMin","CaptionMax","CaptionClose","Back","Settings"}){
      var button=Get<Button>(key);
      AutomationProperties.SetName(button,(string)button.ToolTip);
    }
    Get<Button>("CaptionMin").Click+=delegate{SystemCommands.MinimizeWindow(ui);};
    Get<Button>("CaptionMax").Click+=delegate{
      if(ui.WindowState==WindowState.Maximized)SystemCommands.RestoreWindow(ui);else SystemCommands.MaximizeWindow(ui);
    };
    Get<Button>("CaptionClose").Click+=delegate{ui.Close();};
    ConfigureUpdates();
    Get<Button>("Diagnose").Click+=async delegate{
      var button=Get<Button>("Diagnose");button.IsEnabled=false;
      Label("Diagnosis").Text=T("正在检查安装状态…","Checking installation…");
      try{
        var plan=await Worker("inspect --speech --translation"+String.Concat(SubLines().Where(c=>c!="orig").Select(c=>" --target "+c)),false);
        if(!plan.ready){
          Label("Diagnosis").Text=plan.needed>0?T("还需下载 ","Download required · ")+Bytes(plan.needed):
             T("请返回主界面完成准备。","Finish preparing files on the home screen.");
          return;
        }
        var info=Python("--check");
        var result=await System.Threading.Tasks.Task.Run(delegate{
          using(var p=Process.Start(info)){
            var output=p.StandardOutput.ReadToEndAsync();
            var err=p.StandardError.ReadToEndAsync();
            if(!p.WaitForExit(60000)){p.Kill();throw new TimeoutException();}
            if(p.ExitCode==0)return output.Result.Trim();
            var msg=new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string,string>>(output.Result.Trim());
            return msg["fatal"];
          }
        });
        Label("Diagnosis").Text=result;
      }catch(Exception){Label("Diagnosis").Text=T("请确认已完整解压，再从主界面准备缺少的组件。","Extract the whole ZIP, then prepare missing components on the home screen.");}
      finally{button.IsEnabled=true;}
    };
    Get<Button>("Settings").Click+=delegate{Navigate(update==null?"General":"Updates");};
    Get<Button>("Back").Click+=delegate{Navigate("Home");};
    Get<Button>("TaskLanguages").Click+=delegate{Navigate("Manage");};
    Get<Button>("LastReport").Click+=delegate{Navigate("OpenLogs");};
    foreach(string id in sections){
      var target=id;
      Get<Button>(target).Click+=delegate{Navigate(target);};
    }
    Get<Button>("Retry").Click+=delegate{
      if(running!=null||scanning||failed.Count==0)return;
      pool.RemoveAll(f=>!failed.Contains(f));Refilter();
    };
    Get<Button>("Forget").Click+=delegate{
      if(running!=null||scanning||!Confirm(T("清空自动记录的译名？手动添加的译名、分组和字幕会保留。","Clear names from past episodes? Names you entered, groups and subtitles will stay.")))return;
      try{
        using(var p=Process.Start(Python("--clear"))){
          p.WaitForExit();Label("MemoryStatus").Text=p.ExitCode==0?T("已清空剧集记忆。","Series memory cleared."):T("未能清空记忆，请检查目录写入权限。","Could not clear memory. Check folder permissions.");
        }
      }catch(Exception ex){Notice(ex.Message);}
    };
    Get<Button>("LogDetail").Click+=delegate{ShowRaw(Get<TextBox>("DocumentText").Visibility!=Visibility.Visible);};
    Get<ComboBox>("Reports").SelectionChanged+=delegate{
      var selected=Get<ComboBox>("Reports").SelectedItem as HistoryFile;
      if(selected!=null)ShowHistoryFile(selected);
    };
    Get<Button>("Yes").Click+=delegate{Dismiss(true);};
    Get<Button>("No").Click+=delegate{Dismiss(false);};
    ui.KeyDown+=(s,e)=>{
      if(e.Key!=Key.Escape || e.Handled)return;
      var combo=Keyboard.FocusedElement as ComboBox;
      if(combo!=null&&combo.IsDropDownOpen)return;
      if(question!=null)Dismiss(false);
      else if(page!="Home")Navigate("Home");
      else return;
      e.Handled=true;
    };
  }
  void UpdateCaption(){
    bool max=ui.WindowState==WindowState.Maximized;
    Get<Border>("Shell").CornerRadius=new CornerRadius(max?0:11);
    // Chrome extends to the resize border when maximized.
    Get<Border>("Shell").Padding=max?SystemParameters.WindowResizeBorderThickness:new Thickness(0);
    var b=Get<Button>("CaptionMax");
    string title=max?T("还原","Restore"):T("最大化","Maximize");
    b.ToolTip=title;AutomationProperties.SetName(b,title);
    Get<System.Windows.Shapes.Path>("GlyphMax").Data=Geometry.Parse(max?
      "M1,4 H10 V13 H1 Z M4,2 V1 H13 V10 H12":"M2,1 H10 Q12,1 12,3 V10 Q12,12 10,12 H3 Q1,12 1,10 V3 Q1,1 2,1 Z");
  }

  void Dismiss(bool yes){
    if(question==null)return;
    accepted=yes;question.Continue=false;
  }
  void Notice(string message){Prompt(message,false);}
  bool Confirm(string message){return Prompt(message,true);}
  bool Prompt(string message,bool confirm){
    if(question!=null)return false;
    var focus=Keyboard.FocusedElement;
    var overlay=Get<Border>("Overlay");
    var no=Get<Button>("No");var yes=Get<Button>("Yes");
    Label("NoticeText").Text=message;accepted=false;
    yes.Content=confirm?T("确认","Confirm"):T("关闭","Close");
    no.Visibility=Show(confirm);
    question=new DispatcherFrame();
    try{
      Get<Grid>("Pages").IsEnabled=false;
      overlay.Visibility=Visibility.Visible;
      (confirm?no:yes).Focus();
      Dispatcher.PushFrame(question);
      return accepted;
    }finally{
      question=null;
      overlay.Visibility=Visibility.Collapsed;
      Get<Grid>("Pages").IsEnabled=true;
      if(focus!=null)Keyboard.Focus(focus);
    }
  }
  bool LeavePage(){
    if(downloading)return false;
    if(question!=null){Dismiss(false);return false;}
    if(series!=null&&series.IsBusy)return false;
    if(proof!=null){
      if(!proof.CanLeave())return false;
      proof.Dispose();proof=null;
      Get<ContentControl>("ProofHost").Content=null;
    }
    if(models!=null){
      if(models.IsBusy&&!models.Starting&&!Confirm(T("停止当前模型操作并离开？已下载的文件会保留。","Stop the model operation and leave? Downloaded files will be kept.")))return false;
      if(models.Modified&&!Confirm(T("放弃未保存的语言和模型设置？","Discard unsaved language and model changes?")))return false;
      models.Dispose();models=null;
      // The language flags can stay the same when the selected models change.
      observedFlags=null;
      Get<ContentControl>("ModelHost").Content=null;
    }
    if(series!=null){series=null;Get<ContentControl>("SeriesHost").Content=null;}
    return true;
  }
  bool Navigate(string next,string[] selected=null){
    if(page==next)return true;
    if(running!=null||scanning||question!=null)return false;
    if(preparing)return false;
    if(!LeavePage())return false;
    page=next;
    if(page=="Home")RecheckSteps();
    bool workspace=page=="Home", editing=page=="Series", reviewing=page=="Proof";
    Get<Grid>("Workspace").Visibility=Show(workspace);
    Get<Grid>("Preferences").Visibility=Show(!editing&&!workspace&&!reviewing);
    Get<FrameworkElement>("Mark").Visibility=Get<Button>("Settings").Visibility=Show(workspace);
    Get<Button>("EditNames").Visibility=Show(workspace&&items.Count>0&&Translating);
    Get<Button>("Back").Visibility=Show(!workspace);
    Label("PageTitle").Text=workspace?T("SubTale","SubTale"):reviewing?T("校对字幕","Proofread"):editing?T("剧集与译名","Series & names"):T("设置","Settings");
    foreach(string id in sections)Get<Button>(id).Tag=page==id?"active":"";
    Get<ScrollViewer>("GeneralPage").Visibility=Show(page=="General");
    Get<ScrollViewer>("UpdatePage").Visibility=Show(page=="Updates");
    Get<FrameworkElement>("Documents").Visibility=Show(page=="OpenLogs"||page=="Help");
    Get<ContentControl>("SeriesHost").Visibility=Show(editing);
    Get<ContentControl>("ProofHost").Visibility=Show(reviewing);
    Get<ContentControl>("ModelHost").Visibility=Show(page=="Manage");
    if(page=="Manage"){
      models=new ModelPage(outputs.First,outputs.Second);
      models.OutputsSaved+=outputs.Set;
      Get<ContentControl>("ModelHost").Content=models.View;
      models.Start();
    }else if(reviewing){
      proof=new ProofPage(Target,CodeChoice(Target),Confirm);
      Get<ContentControl>("ProofHost").Content=proof.View;
      var tracks=Translating?SubLines():new string[0];
      proof.Start(selected.Select(f=>new{path=f,output=written.ContainsKey(f)?written[f]:"",
        notes=cueNotes.ContainsKey(f)?cueNotes[f]:null,
        tracks=written.ContainsKey(f)&&states.ContainsKey(f)&&states[f]=="ok"&&tracks.Length>1?tracks:null
      }).Cast<object>().ToArray(),options.audio_track,options.auto_audio);
    }else if(editing){
      series=new SeriesPage(selected,Target,CodeChoice(Target),Confirm);
      Get<ContentControl>("SeriesHost").Content=series.View;
      series.Start();
    }else if(page=="OpenLogs"||page=="Help")ShowDocument(page=="Help");
    if(ui.IsVisible)Get<Button>(workspace?"Settings":editing||reviewing?"Back":page).Focus();
    return true;
  }
  void Document(string file){
    var box=Get<TextBox>("DocumentText");
    try{box.Text=File.ReadAllText(file,Encoding.UTF8);}
    catch(Exception ex){box.Text=ex.Message;}
    box.Select(0,0);box.ScrollToHome();
  }
  void ShowDocument(bool help){
    var reports=Get<ComboBox>("Reports");
    reports.Visibility=Get<Button>("LogDetail").Visibility=Visibility.Collapsed;
    reports.ItemsSource=null;
    ShowRaw(true);
    Label("DocTitle").Text=help?T("使用说明","User guide"):T("处理记录","History");
    if(help){Document(Path.Combine(home,Lang.Code.StartsWith("zh")?"使用说明.txt":"Guide.txt"));return;}
    try{
      var dir=new DirectoryInfo(Path.Combine(Lang.DirectoryPath,"logs"));
      var local=new DirectoryInfo(Path.Combine(home,"logs"));
      var logs=new[]{dir,local}.Where(d=>d.Exists).SelectMany(d=>d.GetFiles("*.txt")).OrderByDescending(f=>f.LastWriteTimeUtc)
          .Select(f=>new HistoryFile(f)).ToArray();
      if(logs.Length==0){
        Get<TextBox>("DocumentText").Text=T("还没有处理记录。","No files processed yet.");
      }else{
        reports.DisplayMemberPath="Date";reports.ItemsSource=logs;
        reports.Visibility=Visibility.Visible;
        reports.SelectedIndex=Math.Max(0,Array.FindIndex(logs,f=>String.Equals(f.File.FullName,report,StringComparison.OrdinalIgnoreCase)));
      }
    }catch(Exception ex){Get<TextBox>("DocumentText").Text=ex.Message;}
  }
  void ResultActions(){
    Get<Button>("Retry").Visibility=Show(failed.Count>0);
    Get<Button>("LastReport").Visibility=Show(completed&&!String.IsNullOrWhiteSpace(report));
  }
}
