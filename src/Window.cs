using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Markup;
using System.Windows.Threading;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Web.Script.Serialization;
using Microsoft.Win32;
using System.Reflection;
using System.ComponentModel;

[assembly: AssemblyTitle("SubTale")]
[assembly: AssemblyVersion("1.1.0.4")]
[assembly: AssemblyInformationalVersion("1.1.0")]
public sealed partial class SubTale {
  readonly string home = AppDomain.CurrentDomain.BaseDirectory;
  readonly JavaScriptSerializer json = new JavaScriptSerializer{MaxJsonLength=Int32.MaxValue};
  readonly Window ui;
  readonly Button start,add,clear,empty;
  readonly ListBox files;
  readonly ComboBox outputLanguage,locale;
  readonly CheckBox extract,translate;
  readonly Dictionary<string,object> cueNotes=new Dictionary<string,object>(StringComparer.OrdinalIgnoreCase);
  bool repairing,changing,manualSteps;
  readonly Dictionary<string,string> written=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
  static string T(string zh,string en){return Lang.T(zh,en);}
  readonly CheckBox memory;
  readonly DispatcherTimer timer = new DispatcherTimer();
  readonly List<string> items = new List<string>();
  readonly ObservableCollection<FileRow> display=new ObservableCollection<FileRow>();
  readonly Dictionary<string,FileRow> rows = new Dictionary<string,FileRow>(StringComparer.OrdinalIgnoreCase);
  readonly HashSet<string> failed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
  readonly Dictionary<string,string> states = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
  readonly HashSet<string> media = new HashSet<string>(".srt .ass .vtt .mkv .mp4 .avi .mov .m4v .mpg .mpeg .ts .m2ts .webm .flv .wmv .mp3 .aac .m4a .flac .wav .ogg .opus .mka".Split(' '));
  Process running;
  string request, scratch, error="",report="";
  bool stopped,closed,completed;
  DateTime tick;
  Dictionary<string,object> asr,tran;
  T Get<T>(string id) where T:class {return ui.FindName(id) as T;}
  TextBlock Label(string name){return Get<TextBlock>(name);}
  string Target{get{return Lang.Choices[outputLanguage.SelectedIndex+1];}}
  bool Extracting{get{return !repairing&&extract.IsChecked==true;}}
  bool Translating{get{return !repairing&&translate.IsChecked==true;}}
  bool NeedsSrt{get{return !Extracting;}}
  bool HasStep{get{return repairing||Extracting||Translating;}}
  bool Tagged{get{return Get<RadioButton>("ByLanguage").IsChecked==true;}}
  string Mode{get{return repairing?"fix":!Translating?"en":Target=="zh"?"zh":"to-"+Target;}}
  void Info(string s){Label("Info").ToolTip=s; Label("Info").Text=s;}
  public SubTale(string[] args) {
    ui=(Window)Lang.Load("Main.xaml");
    ui.Width=Math.Min(ui.Width,SystemParameters.WorkArea.Width);
    ui.Height=Math.Min(ui.Height,SystemParameters.WorkArea.Height);
    ConfigureShell();
    start=Get<Button>("Start");add=Get<Button>("Add");clear=Get<Button>("Clear");empty=Get<Button>("Empty");
    files=Get<ListBox>("Files"); memory=Get<CheckBox>("Memory");
    extract=Get<CheckBox>("Extract");translate=Get<CheckBox>("Translate");outputLanguage=Get<ComboBox>("OutputLanguage");locale=Get<ComboBox>("Locale");
    ConfigureTasks();
    add.Click+=delegate{Pick();};empty.Click+=delegate{Pick();};
    clear.Click+=delegate{activeQueue=null;EndWatch();pool.Clear();folderItems.Clear();if(!manualSteps)SetSteps(true,true);RefreshMode();};
    ui.PreviewDragOver+=(sender,e)=>{e.Effects=CanDrop&&e.Data.GetDataPresent(DataFormats.FileDrop)?DragDropEffects.Copy:DragDropEffects.None;e.Handled=true;};
    ui.Drop+=(sender,e)=>{if(CanDrop&&e.Data.GetDataPresent(DataFormats.FileDrop)&&Navigate("Home"))Add((string[])e.Data.GetData(DataFormats.FileDrop));};
    files.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Delete&&running==null&&!scanning&&!preparing){
      if(watched!=null)EndWatch();
      var removing=new HashSet<string>(files.SelectedItems.Cast<FileRow>().Select(row=>row.FilePath),StringComparer.OrdinalIgnoreCase);
      pool.RemoveAll(removing.Contains);
      Refilter();}};
    files.MouseDoubleClick+=delegate{if(files.SelectedIndex>=0)Process.Start("explorer.exe","/select,\""+items[files.SelectedIndex]+"\"");};
    start.Click+=delegate{if(running!=null){if(Confirm(T("停止本批处理？已保存的字幕会保留。","Stop this batch? Saved subtitles will be kept.")))Stop();}else if(scanning)cancelScan=true;else if(HasStep&&items.Count>0&&conflicts.Count==0)Begin();};
    ui.Closing+=(s,e)=>{if(!LeavePage()){e.Cancel=true;return;}if(running!=null&&!Confirm(T("退出并停止处理？已完成的字幕会保留。","Stop processing and exit? Saved subtitles will be kept."))){e.Cancel=true;return;}
       closed=cancelScan=true;StopPreparation();Stop();Cleanup();};
    timer.Interval=TimeSpan.FromMilliseconds(500);timer.Tick+=delegate{DrawStages();};
    RefreshMode();Add(args);ConfigurePortable();
  }
  static string Quote(string s){return "\""+s+"\"";}
  ProcessStartInfo Python(string arg){
    var info=new ProcessStartInfo(Path.Combine(home,@"python\python.exe"),"-X utf8 -u "+Quote(Path.Combine(home,@"app\engine.py"))+" "+arg){
      UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=home,
      RedirectStandardError=true,RedirectStandardOutput=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
    info.EnvironmentVariables["SUBTALE_UI"]=Lang.Code;
    return info;
  }
  void RefreshMode(){
    Label("NameB").Text=Mode=="fix"?T("字幕修复","Repair"):T("字幕翻译","Translation");
    UpdateTask();Refilter();RecheckSteps();
  }
  void Pick(){
    var dialog=new OpenFileDialog{Title=T("选择文件","Choose files"),Multiselect=true,Filter=NeedsSrt?T("字幕|*.srt;*.ass;*.vtt","Subtitles|*.srt;*.ass;*.vtt"):T("视频、音频和字幕|","Movies, audio and subtitles|")+String.Join(";",media.Select(m=>"*"+m))+T("|所有文件|*.*","|All files|*.*")};
    ChooseFiles(delegate{if(dialog.ShowDialog(ui)==true)Add(dialog.FileNames);});
  }
  void Reset(){
    existingFile=null;
    Get<Border>("Progress").Visibility=Visibility.Collapsed;
    asr=tran=null;written.Clear();cueNotes.Clear();completed=false;failed.Clear();states.Clear();ResultActions();Get<ProgressBar>("Total").Value=0;
    Get<ProgressBar>("P1").Value=Get<ProgressBar>("P2").Value=0;
    Label("TimeA").Text=Label("TimeB").Text=Label("Active").Text="";
    Label("LabelA").Text=Label("LabelB").Text=T("等待开始","Waiting");
    Label("Summary").Text=T("就绪","Ready");
    Label("Summary").ToolTip=null;
    Label("Batch").Text=T("整批进度  0 / ","Batch  0 / ")+items.Count;
  }
  void Render(){
    files.ItemsSource=null;rows.Clear();lastScrolled=null;groupCaption="";
    Get<Button>("EditNames").Visibility=page=="Home"&&items.Count>0&&Translating?Visibility.Visible:Visibility.Collapsed;
    clear.Visibility=pool.Count>0?Visibility.Visible:Visibility.Collapsed;
    start.IsEnabled=scanning||running!=null||(HasStep&&items.Count>0&&conflicts.Count==0);
    empty.Visibility=items.Count>0?Visibility.Collapsed:Visibility.Visible;
    clear.IsEnabled=pool.Count>0&&running==null&&!scanning;
    Label("Count").Text=items.Count==0?T("文件","Files"):T("文件队列  ·  ","Queue  ·  ")+items.Count;
    var duplicateNames=new HashSet<string>(items.GroupBy(f=>Path.GetFileName(f),StringComparer.OrdinalIgnoreCase).Where(g=>g.Count()>1).Select(g=>g.Key),StringComparer.OrdinalIgnoreCase);
    display.Clear();
    foreach(string f in items){
      var row=CreateRow(f,duplicateNames.Contains(Path.GetFileName(f)));
      if(conflicts.Contains(f)){row.Text=T("输出重名","Output conflict");row.Foreground=Brushes.Firebrick;row.ToolTip=TranslationPath(f);}
      rows.Add(f,row);display.Add(row);
    }
    files.ItemsSource=display;
    ProofAvailable();
  }
  static string RowTitle(string f,bool duplicate){
    return duplicate?Path.GetFileName(ParentPrefix(f).TrimEnd('\\','/'))+"  /  "+Path.GetFileName(f):Path.GetFileName(f);
  }
  static FileRow CreateRow(string f,bool duplicate){
    return new FileRow{FilePath=f,Kind=Path.GetExtension(f).TrimStart('.').ToUpperInvariant(),
      Title=RowTitle(f,duplicate),Text=T("等待中","Waiting"),Foreground=Brushes.SlateGray};
  }
  void Busy(bool yes){
    Get<Button>("TryClip").IsEnabled=!yes;
    Get<Border>("ContinueBar").IsEnabled=!yes;
    locale.IsEnabled=Get<Button>("Manage").IsEnabled=Get<Button>("AddFolder").IsEnabled=Get<CheckBox>("Recursive").IsEnabled=empty.IsEnabled=!yes;
    add.IsEnabled=clear.IsEnabled=Get<Border>("Options").IsEnabled=!yes;
    Get<Button>("Settings").IsEnabled=Get<Button>("EditNames").IsEnabled=!yes;
    start.IsEnabled=yes||(HasStep&&items.Count>0&&conflicts.Count==0);
    clear.IsEnabled=!yes&&pool.Count>0;
    start.Content=yes?T("停止处理","Stop"):T("开始处理","Start");
    Get<Button>("Proof").IsEnabled=!yes;
    if(yes&&!trying)timer.Start();else timer.Stop();
  }
  void Begin(){
    if(preparing)return;
    if(repairing&&!SyncRequested){RunBatch();return;}
    CheckPreparation(true,false);
  }
  void RunBatch(){
    try{
      var paths=trying?new[]{sampleFile}:items.ToArray();
      RememberQueue(paths);
      if(!trying){
        Reset();Render();
        Get<Border>("Progress").Visibility=Visibility.Visible;
        Label("Summary").Text=T("处理中…","Processing…");
      }
      Busy(true);stopped=false;error="";
      closingQueue=awaitingQueue=false;sentCount=paths.Length;
      currentGroup=1;groupEnd=Math.Min(sentCount,options.batch_size);
      Info(trying?T("正在生成预览…","Preparing preview…"):T("正在检查文件…","Checking files…"));
      scratch=Path.Combine(Path.GetTempPath(),"SubTale-job-"+Guid.NewGuid().ToString("N"));
      Directory.CreateDirectory(scratch);
      request=Path.Combine(scratch,"input.json");
      File.WriteAllText(request,json.Serialize(new {files=paths,live=!trying,mode=Mode,memory=memory.IsChecked==true,naming=Tagged?"language":"title",batch_size=options.batch_size,original=options.original,extra=options.extra,captions=options.smart?"smart":"classic",audio_track=options.audio_track,
        options=new { sample=trying,resync=SyncRequested,auto_audio=options.auto_audio,use_tracks=options.use_tracks,
          resume=options.resume,relisten=options.relisten,speakers=Extracting&&options.speakers,format=options.format }}),new UTF8Encoding(false));
      var proc=new Process{StartInfo=Python("--job "+Quote(request))};
      proc.StartInfo.RedirectStandardInput=!trying;
      proc.StartInfo.EnvironmentVariables["TEMP"]=scratch;
      proc.StartInfo.EnvironmentVariables["TMP"]=scratch;
      running=proc;
      proc.OutputDataReceived+=(s,e)=>{if(e.Data!=null)Post(()=>Update(e.Data));};
      proc.ErrorDataReceived+=(s,e)=>{if(e.Data!=null)error=e.Data;};
      proc.Start();proc.BeginOutputReadLine();proc.BeginErrorReadLine();
      EnableImports();
      System.Threading.ThreadPool.QueueUserWorkItem(_=>{proc.WaitForExit();Post(()=>Finish());});
    }catch(Exception ex){error=ex.Message;Finish();}
  }
  void Post(Action a){if(!closed)ui.Dispatcher.BeginInvoke(a);}
  void Stop(){
    if(running==null)return;
    stopped=cancelScan=true;
    EnableImports();
    try{if(!running.HasExited)running.Kill();}catch(InvalidOperationException){}catch(Win32Exception e){Info(e.Message);}
  }
  void Cleanup(){
    if(scratch==null)return;
    for(int i=0;i<8;i++){
      try{
        var dir=new DirectoryInfo(scratch);
        if(dir.Exists && dir.Name.StartsWith("SubTale-job-") &&
           dir.Parent.FullName==new DirectoryInfo(Path.GetTempPath().TrimEnd(Path.DirectorySeparatorChar)).FullName &&
           !dir.Attributes.HasFlag(FileAttributes.ReparsePoint)) dir.Delete(true);
        scratch=null;return;
      }catch(IOException){System.Threading.Thread.Sleep(100);}
      catch(UnauthorizedAccessException){return;}
    }
  }
  void Finish(){
    Cleanup();Busy(false);
    if(running!=null)running.Dispose();running=null;
    closingQueue=awaitingQueue=false;
    if(scanning){cancelScan=true;Busy(true);timer.Stop();start.IsEnabled=false;}
    if(trying){DoneSample();return;}
    if(watchBatch&&(!completed||failed.Count>0||stopped))EndWatch();
    if(completed&&options.resume){
      if(failed.Count==0)ForgetQueue();
      else RememberQueue(items.Where(f=>failed.Contains(f)).ToArray());
    }
    if(!completed){
      Label("Summary").Text=stopped?T("已停止，已保存的字幕保留。","Stopped. Saved subtitles were kept."):T("处理未完成","Processing incomplete");
      Info(stopped?T("再次开始将跳过已生成的字幕。","Restart to skip files already saved."):String.IsNullOrEmpty(error)?T("请检查文件夹权限和可用空间。","Check folder permissions and available disk space."):error);
      foreach(var kv in rows)if(!states.ContainsKey(kv.Key)){kv.Value.Text=T("未完成","Incomplete");failed.Add(kv.Key);}
    }
    Label("Active").Text="";ResultActions();ProofAvailable();
    if(items.Count==1&&!Tagged&&Translating&&Extracting&&states.Values.Contains("skip")&&written.ContainsKey(items[0])){
      existingFile=written[items[0]];
      Get<Button>("TryClip").Content=T("翻译已有字幕","Translate existing");
      Get<Button>("TryClip").ToolTip=existingFile;
      Info(T("同名字幕已保留。可直接翻译这份字幕，译文会加上语言后缀。","Original kept. Translate the existing subtitle to save a language-tagged copy."));
    }
  }
  string ItemPath(Dictionary<string,object> obj,string key){
    if(trying)return sampleFile;
    int ix;
    if(obj.ContainsKey("queue_index")&&Int32.TryParse(obj["queue_index"].ToString(),out ix)&&ix>=0&&ix<items.Count)return items[ix];
    if(obj.ContainsKey(key))return (string)obj[key];
    return null;
  }
  void RowStatus(Dictionary<string,object> obj){
    var path=ItemPath(obj,"active_path");
    FileRow row;
    if(path==null||!rows.TryGetValue(path,out row)||states.ContainsKey(path))return;
    string phase=obj.ContainsKey("phase")?(string)obj["phase"]:"";
    bool only=obj.ContainsKey("row_only");
    if(phase=="waiting")return;
    if(phase=="")phase=(bool)tran["running"]?"translate":(bool)asr["running"]?"asr":"waiting";
    row.Foreground=Brushes.SteelBlue;
    switch(phase){
      case "align":row.Text=T("准备音频","Preparing audio");break;
      case "ready":row.Text=T("等待听写","Audio ready");break;
      case "asr":row.Text=T("提取中","Transcribing")+Percent(asr);break;
      case "extracted":row.Text=T("已提取","Transcribed");row.Foreground=Brushes.Teal;break;
      case "translate":row.Text=T("翻译中","Translating")+Percent(tran);break;
      case "review":row.Text=T("复核中","Reviewing");break;
      case "saving":row.Text=T("保存中","Saving");break;
      case "failed":row.Text=T("提取失败","Transcription failed");row.Foreground=Brushes.Firebrick;break;
      default:return;
    }
    if(!only&&options.follow&&lastScrolled!=path&&files.IsVisible){
      lastScrolled=path;
      files.ScrollIntoView(row);
    }
  }
  static string Percent(Dictionary<string,object> stage){
    double n=Convert.ToDouble(stage["fraction"]);
    return n>0?"  "+(100*n).ToString("0")+"%":"";
  }
  string groupCaption="";
  int currentGroup,groupEnd,sentCount;
  bool closingQueue,awaitingQueue,choosing;
  bool CanImport{get{return !closed&&!scanning&&!preparing&&!choosing&&
    (running==null||(!trying&&!stopped&&!closingQueue));}}
  bool CanDrop{get{return CanImport&&question==null&&series==null&&proof==null&&models==null;}}
  void EnableImports(){
    add.IsEnabled=Get<Button>("AddFolder").IsEnabled=CanImport;
  }
  // The final reply closes the queue. A picker or folder scan already in flight
  // owns a place at that boundary until it completes or is cancelled.
  void ChooseFiles(Action pick){
    if(!CanImport)return;
    choosing=true;
    try{pick();}
    finally{choosing=false;ReplyToWorker();}
  }
  void ReplyToWorker(){
    if(!awaitingQueue||closed||running==null||stopped)return;
    if((scanning||choosing)&&workerWaiting==0&&sentCount==items.Count)return;
    var paths=items.Skip(sentCount).ToArray();
    awaitingQueue=false;
    closingQueue=workerWaiting==0&&paths.Length==0;
    EnableImports();
    try{
      // Use the underlying pipe: the .NET Framework console code page may
      // otherwise replace characters in international filenames.
      var bytes=Encoding.UTF8.GetBytes(json.Serialize(paths)+"\n");
      var pipe=running.StandardInput.BaseStream;
      pipe.Write(bytes,0,bytes.Length);pipe.Flush();
      sentCount+=paths.Length;
    }catch(Exception ex){
      error=ex.Message;
      try{running.StandardInput.Close();}catch(IOException){}
    }
  }
  int workerWaiting;
  void RefreshBatch(){
    int groups=currentGroup+(Math.Max(0,items.Count-groupEnd)+options.batch_size-1)/options.batch_size;
    groupCaption=groups>1?"   ·   "+T("分组 ","Group ")+currentGroup+"/"+groups:"";
    ShowBatch(states.Count);
    Get<ProgressBar>("Total").Value=100.0*states.Count/Math.Max(1,items.Count);
  }
  void ShowBatch(int done){
    Label("Batch").Text=T("整批进度  ","Batch  ")+done+" / "+items.Count+groupCaption;
  }
  public void Update(string line){
    try{
      var obj=json.Deserialize<Dictionary<string,object>>(line);
      if(obj.ContainsKey("queue_request")){
        workerWaiting=Convert.ToInt32(obj["waiting"]);
        awaitingQueue=true;ReplyToWorker();return;
      }
      if(trying){
        if(obj.ContainsKey("sample"))ReadSample(obj);
        else if(obj.ContainsKey("fatal"))error=(string)obj["fatal"];
        else if(obj.ContainsKey("result")&&obj["result"].ToString()!="ok")error=(string)obj["detail"];
        else if(obj.ContainsKey("asr"))Info(T("正在生成预览…","Preparing preview…")+"  "+Path.GetFileName(sampleFile));
        return;
      }
      if(obj.ContainsKey("log"))Info(obj.ContainsKey("technical")&&(bool)obj["technical"]?T("在本机处理","On this device"):(string)obj["log"]);
      if(obj.ContainsKey("fatal"))error=(string)obj["fatal"];
      if(obj.ContainsKey("row_only")){RowStatus(obj);return;}
      if(obj.ContainsKey("asr")){
        Get<Border>("Progress").Visibility=Visibility.Visible;
        string name=(string)obj["name"];
        Label("Active").Text=name;tick=DateTime.UtcNow;
        asr=(Dictionary<string,object>)obj["asr"];tran=(Dictionary<string,object>)obj["translation"];
        DrawStages();
        if(obj.ContainsKey("group_end")){
          currentGroup=Convert.ToInt32(obj["group"]);
          groupEnd=Convert.ToInt32(obj["group_end"]);
          RefreshBatch();
        }else if(obj.ContainsKey("groups")&&Convert.ToInt32(obj["groups"])>1){
          groupCaption="   ·   "+T("分组 ","Group ")+obj["group"]+"/"+obj["groups"];ShowBatch(states.Count);
        }
        RowStatus(obj);
      }
      if(obj.ContainsKey("result")){
        string f=ItemPath(obj,"path"),state=(string)obj["result"],detail=(string)obj["detail"];
        states[f]=state;
        if(obj.ContainsKey("notes"))cueNotes[f]=obj["notes"];
        if(obj.ContainsKey("output")&&!String.IsNullOrWhiteSpace(obj["output"] as string))written[f]=(string)obj["output"];
        if(items.Count==1){
          Label("Preview").Text=detail;
          Label("Preview").ToolTip=detail;
        }
        if(rows.ContainsKey(f)){
          var row=rows[f];row.Text=state=="ok"?(obj.ContainsKey("review")&&(bool)obj["review"]?T("完成 · 待复核","Done · Review"):T("完成","Done")):state=="skip"?T("已跳过","Skipped"):T("失败","Failed");
          row.Foreground=state=="ok"?Brushes.Teal:state=="skip"?Brushes.SlateGray:Brushes.Firebrick;row.ToolTip=detail;
        }
        if(state=="error")failed.Add(f);
        ShowBatch(states.Count);
        Get<ProgressBar>("Total").Value=100.0*states.Count/Math.Max(1,items.Count);
      }
      if(obj.ContainsKey("summary")){
        completed=true;report=(string)obj["report"];Label("Summary").Text=(string)obj["summary"];
        Label("Summary").ToolTip=null;
        if(failed.Count>0)Info(T("点“仅保留失败项”后可重新处理。","Choose “Keep failed files only” to try them again."));
        else if(states.Values.Contains("skip")&&!String.IsNullOrWhiteSpace(report))
          Info(T("在“处理记录”中查看跳过原因。","See History for skipped files."));
        else if(states.Values.Contains("ok"))Info(T("字幕已保存到原文件夹。","Subtitles saved alongside the source files."));
        else Info("");
      }
    }catch(Exception ex){error=ex.Message;}
  }
  static string Clock(double n){return ((int)(n/60)).ToString("00")+":"+((int)n%60).ToString("00");}
  void Stage(Dictionary<string,object> obj,string bar,string label,string time){
    if(obj==null)return;
    double p=Convert.ToDouble(obj["fraction"]),elapsed=Convert.ToDouble(obj["elapsed"]);
    double delta=(bool)obj["running"]?Math.Max(0,(DateTime.UtcNow-tick).TotalSeconds):0;
    elapsed+=delta;
    Get<ProgressBar>(bar).Value=p*100;
    Label(label).Text=(string)obj["status"];Label(label).ToolTip=Label(label).Text;
    object estimate;
    double seconds=obj.TryGetValue("remaining",out estimate)?
      (estimate==null?-1:Convert.ToDouble(estimate)-delta):(p>0?elapsed*(1-p)/p:-1);
    string left=p>=1?"00:00":seconds>0?Clock(Math.Ceiling(seconds)):"--:--";
    Label(time).Text=T("已用 ","Elapsed ")+Clock(elapsed)+T("   剩余 ","   Left ")+left;
  }
  void DrawStages(){Stage(asr,"P1","LabelA","TimeA");Stage(tran,"P2","LabelB","TimeB");}
  [STAThread]
  public static int Main(string[] args){
    try{
      var app=new Application();var window=new SubTale(args);
      return app.Run(window.ui);
    }catch(Exception e){MessageBox.Show(e.GetBaseException().Message,T("无法启动 SubTale","Could not start SubTale"));return 1;}
  }
}
