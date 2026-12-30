using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

public sealed partial class SubTale {
  readonly string[] formats={"srt","vtt","ass"};
  readonly DispatcherTimer watching=new DispatcherTimer{Interval=TimeSpan.FromSeconds(5)};
  string watched,watchMessage,sampleFile,sampleText;
  bool polling,watchBatch,trying;
  readonly HashSet<string> seenMedia=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
  readonly Dictionary<string,Tuple<long,long,DateTime>> growing=new Dictionary<string,Tuple<long,long,DateTime>>(StringComparer.OrdinalIgnoreCase);
  string activeQueue,offeredQueue,existingFile;
  string QueueDirectory {get{return Path.Combine(Lang.DirectoryPath,"pending");}}
  string FindQueue(){
    if(!Directory.Exists(QueueDirectory))return null;
    try{
      var entries=new DirectoryInfo(QueueDirectory).EnumerateFiles("*.json")
          .Where(f=>System.Text.RegularExpressions.Regex.IsMatch(f.Name,"^[0-9a-f]{32}\\.json$")&&(f.Attributes&FileAttributes.ReparsePoint)==0)
          .OrderByDescending(f=>f.LastWriteTimeUtc).ToArray();
      foreach(var item in entries.Where(f=>f.LastWriteTimeUtc<DateTime.UtcNow.AddDays(-7)))item.Delete();
      var next=entries.FirstOrDefault(f=>f.LastWriteTimeUtc>=DateTime.UtcNow.AddDays(-7));
      return next==null?null:next.FullName;
    }catch(IOException){return null;}catch(UnauthorizedAccessException){return null;}
  }
  public sealed class PreviousBatch {
    public string[] files;
    public string mode,target;
    public bool sync;
    public long saved;
  }
  bool SyncRequested {get{return repairing&&Get<CheckBox>("SyncVideo").IsChecked==true;}}
  void Switch(string id,string title,string help,bool initial,Action<bool> changed){
    var box=Get<CheckBox>(id);
    box.Content=Label(id+"Title").Text=title;
    Label(id+"Help").Text=help;
    System.Windows.Automation.AutomationProperties.SetName(box,title);
    box.IsChecked=initial;
    RoutedEventHandler toggle=delegate{changed(box.IsChecked==true);AudioAvailability();StoreOptions();RecheckSteps();};
    box.Checked+=toggle;box.Unchecked+=toggle;
  }
  void ConfigureExtras(){
    var format=Get<ComboBox>("OutputFormat");
    Label("FormatTitle").Text=T("字幕格式","Subtitle format");
    System.Windows.Automation.AutomationProperties.SetName(format,Label("FormatTitle").Text);
    if(!formats.Contains(options.format))options.format="srt";
    format.ItemsSource=formats.Select(f=>f.ToUpperInvariant()).ToArray();
    format.SelectedIndex=Array.IndexOf(formats,options.format);
    format.SelectionChanged+=delegate{if(format.SelectedIndex>=0){options.format=formats[format.SelectedIndex];StoreOptions();RefreshMode();}};
    Get<Expander>("MoreAudio").Header=T("音轨与听写选项","Audio and transcription");
    Switch("Tracks",T("优先使用已有字幕","Use existing subtitles first"),
      T("先找同名字幕，再看内嵌文字轨。找不到合适的字幕时再听写。","Check matching files and embedded text tracks before transcribing."),options.use_tracks,x=>options.use_tracks=x);
    Switch("ListenAgain",T("重听不清楚的对白","Recheck unclear speech"),
      T("用内置引擎复听可疑片段，仍听不清的会标记出来。","Use the built-in engine for a second listen and flag uncertain lines."),options.relisten,x=>options.relisten=x);
    Switch("Voices",T("区分说话人","Label speakers"),
      T("从原声听写，用编号标记不同声音。每部影片重新编号。首次约需 27 MB。","Transcribe audio and number voices per file. About 27 MB on first use."),options.speakers,x=>options.speakers=x);
    Switch("ContinueWork",T("记住未完成的进度","Remember unfinished work"),
      T("在本机暂存听写稿和已译内容。完成后移除，过期记录在下次处理时清理。","Keep drafts locally until completion. Expired drafts are cleared on the next run."),options.resume,x=>{options.resume=x;if(!x)activeQueue=null;RefreshExtras();});
    trackExplanation=Label("TracksHelp").Text;
    AudioAvailability();
    var sync=Get<CheckBox>("SyncVideo");
    sync.Content=Label("SyncTitle").Text=T("按原声校准时间","Align to audio");
    System.Windows.Automation.AutomationProperties.SetName(sync,Label("SyncTitle").Text);
    Label("SyncHelp").Text=T("需要同名音视频。关闭时保留原时间，开启后无法可靠对齐的文件会跳过。","Requires matching media. Leave off to keep timestamps. Uncertain matches are not saved.");
    sync.Checked+=delegate{RecheckSteps();};sync.Unchecked+=delegate{RecheckSteps();};
    Label("ContinueTitle").Text=T("上次还有文件没处理完","You have unfinished files");
    Get<Button>("RecallJob").Content=T("恢复队列","Restore queue");
    Get<Button>("RecallJob").Click+=delegate{Recall();};
    Get<Button>("DismissJob").Content=T("忽略","Dismiss");
    Get<Button>("DismissJob").Click+=delegate{activeQueue=offeredQueue;ForgetQueue();RefreshExtras();};
    Get<Button>("TryClip").Click+=delegate{
      if(running!=null||preparing||items.Count==0)return;
      if(existingFile!=null){
        if(!File.Exists(existingFile)){RefreshMode();return;}
        EndWatch();pool.Clear();folderItems.Clear();pool.Add(existingFile);
        manualSteps=true;SetSteps(false,true);RefreshMode();return;
      }
      var row=files.SelectedItem as FileRow;
      sampleFile=row==null?items[0]:row.FilePath;
      sampleText=null;trying=true;Begin();
    };
    Label("WatchTitle").Text=T("监控文件夹","Watch folder");
    watchMessage=T("打开应用时，自动处理新放入的音视频。请先清空队列。","Process new media while the app is open. Start with an empty queue.");
    Get<Button>("WatchFolder").Click+=delegate{ChooseWatch();};
    Get<Button>("WatchState").Click+=delegate{EndWatch();};
    watching.Tick+=delegate{PollMedia();};
    ui.Closed+=delegate{EndWatch();};
    WatchCaption();
  }
  string trackExplanation;
  void AudioAvailability(){
    var box=Get<CheckBox>("Tracks");
    box.IsEnabled=options.auto_audio&&!options.speakers;
    Label("TracksHelp").Text=box.IsEnabled?trackExplanation:
      T("已指定音轨或开启说话人编号，将直接听写原声。","A manual track or speaker labels will use audio directly.");
  }
  void RefreshExtras(){
    var sample=Get<Button>("TryClip");
    sample.Visibility=Show(!repairing&&HasStep&&items.Count>0);
    sample.IsEnabled=!preparing&&!scanning&&running==null;
    sample.Content=Translating?T("试译片段","Try a sample"):T("预览听写","Try a sample");
    sample.ToolTip=T("预览选中文件开头的几句，不保存字幕。","Preview the first few lines of the selected file without saving.");
    offeredQueue=pool.Count==0&&watched==null?FindQueue():null;
    Get<Border>("ContinueBar").Visibility=Show(options.resume&&offeredQueue!=null);
  }
  void RememberQueue(string[] paths){
    if(!options.resume||trying)return;
    try{
      Directory.CreateDirectory(QueueDirectory);
      if(activeQueue==null)activeQueue=Path.Combine(QueueDirectory,Guid.NewGuid().ToString("N")+".json");
      var p=new PreviousBatch{files=paths,mode=Mode,target=Target,sync=SyncRequested,saved=DateTime.UtcNow.Ticks};
      string tmp=activeQueue+"."+Guid.NewGuid().ToString("N")+".tmp";
      File.WriteAllText(tmp,json.Serialize(p),new UTF8Encoding(false));
      if(File.Exists(activeQueue))File.Replace(tmp,activeQueue,null);else File.Move(tmp,activeQueue);
    }catch(Exception ex){Info(ex.Message);}
  }
  void ForgetQueue(){
    try{if(File.Exists(activeQueue))File.Delete(activeQueue);}
    catch(Exception ex){Info(ex.Message);}
    activeQueue=null;
    Get<Border>("ContinueBar").Visibility=Visibility.Collapsed;
  }
  void Recall(){
    try{
      if(pool.Count!=0||offeredQueue==null||watched!=null)return;
      activeQueue=offeredQueue;
      var q=json.Deserialize<PreviousBatch>(File.ReadAllText(activeQueue));
      if(q.files==null||q.files.Length==0||q.files.Any(f=>!Path.IsPathRooted(f)||!media.Contains(Path.GetExtension(f).ToLowerInvariant())))throw new InvalidDataException();
      if(q.saved<DateTime.UtcNow.AddDays(-7).Ticks){ForgetQueue();return;}
      repairing=q.mode=="fix";manualSteps=true;
      SetSteps(!repairing&&!Subtitle(q.files[0]),!repairing&&q.mode!="en");
      Get<CheckBox>("SyncVideo").IsChecked=q.sync;
      int target=Array.IndexOf(Lang.Choices,q.target);
      if(target>0)outputLanguage.SelectedIndex=target-1;
      pool.AddRange(q.files.Distinct(StringComparer.OrdinalIgnoreCase));RefreshMode();
      Info(T("请检查设置，再开始处理。内容或设置改变后会重新处理。","Check settings, then start. Changed files or settings restart processing."));
    }catch(Exception ex){Notice(ex.Message);}
  }
  void ReadSample(Dictionary<string,object> obj){
    var text=new StringBuilder();
    foreach(var value in (System.Collections.IEnumerable)obj["sample"]){
      var cue=(Dictionary<string,object>)value;
      string from=(string)cue["source"],to=(string)cue["text"];
      if(from!=to)text.AppendLine(from);
      text.AppendLine(to).AppendLine();
    }
    sampleText=text.ToString().Trim();
  }
  void DoneSample(){
    trying=false;
    if(closed)return;
    string result=sampleText;
    if(stopped){Info(T("已停止预览","Preview stopped"));return;}
    if(String.IsNullOrEmpty(result)){
      Info(String.IsNullOrWhiteSpace(error)?T("没有可预览的对白。","No dialogue to preview."):error);
      return;
    }
    Label("NoticeTitle").Text=T("片段预览","Sample");
    Notice(result);
    Label("NoticeTitle").Text="SubTale";
    Info(T("预览不会保存文件。点“开始处理”生成完整字幕。","No file was saved. Choose Start for the full subtitles."));
  }
  void WatchCaption(){
    Get<Button>("WatchFolder").Content=watched==null?T("选择文件夹…","Choose folder…"):T("停止监控","Stop watching");
    Label("WatchHelp").Text=watched??watchMessage;
    var stop=Get<Button>("WatchState");
    stop.Visibility=Show(watched!=null);
    stop.ToolTip=watched;
    stop.Content=T("监控中 · 停止","Watching · Stop");
  }
  void EndWatch(){
    watching.Stop();watched=null;watchBatch=false;
    seenMedia.Clear();growing.Clear();WatchCaption();
  }
  List<FileInfo> MediaFiles(string path){
    return new DirectoryInfo(path).EnumerateFiles().Where(f=>media.Contains(f.Extension.ToLowerInvariant())&&!Subtitle(f.Name)
      &&(f.Attributes&(FileAttributes.Hidden|FileAttributes.ReparsePoint|FileAttributes.System))==0).ToList();
  }
  async void ChooseWatch(){
    if(watched!=null){EndWatch();return;}
    if(!Extracting||pool.Count!=0){Notice(T("先清空队列，并打开提取字幕。","Clear the queue and enable transcription first."));return;}
    var button=Get<Button>("WatchFolder");
    try{
      var path=ExplorerFolder.Pick(ui,T("选择要监控的文件夹","Choose a folder to watch"));
      if(path==null||!Confirm(T("仅处理此文件夹里新加入的音视频。字幕保存在原文件旁，退出应用即停止监控。","Process new media in this folder only? Subtitles are saved beside each file. Watching stops on exit.")+"\n\n"+path))return;
      button.IsEnabled=false;
      var initial=await Task.Run(()=>MediaFiles(path));
      if(closed||pool.Count>0)return;
      seenMedia.UnionWith(initial.Select(f=>f.FullName));
      watched=path;WatchCaption();watching.Start();Navigate("Home");RefreshExtras();
    }catch(Exception ex){Notice(ex.Message);}
    finally{button.IsEnabled=true;}
  }
  async void PollMedia(){
    if(polling||watched==null||closed||question!=null||running!=null||preparing||scanning||page!="Home"||!Extracting||trying)return;
    if(pool.Count>0&&!watchBatch)return;
    polling=true;
    string path=watched;
    try{
      var current=await Task.Run(()=>MediaFiles(path));
      if(path!=watched||closed||running!=null||preparing||scanning||page!="Home"||question!=null||!Extracting||pool.Count>0&&!watchBatch)return;
      var available=new HashSet<string>(current.Select(f=>f.FullName),StringComparer.OrdinalIgnoreCase);
      seenMedia.IntersectWith(available);
      foreach(var f in growing.Keys.Where(x=>!available.Contains(x)).ToArray())growing.Remove(f);
      var ready=new List<string>();
      foreach(var f in current){
        if(seenMedia.Contains(f.FullName)||f.Length==0)continue;
        Tuple<long,long,DateTime> before;
        if(!growing.TryGetValue(f.FullName,out before)||before.Item1!=f.Length||before.Item2!=f.LastWriteTimeUtc.Ticks){
          growing[f.FullName]=Tuple.Create(f.Length,f.LastWriteTimeUtc.Ticks,DateTime.UtcNow);continue;
        }
        if((DateTime.UtcNow-before.Item3).TotalSeconds<15)continue;
        try{using(File.Open(f.FullName,FileMode.Open,FileAccess.Read,FileShare.Read)){}}
        catch(IOException){continue;}
        ready.Add(f.FullName);
      }
      if(ready.Count==0)return;
      ready.Sort((a,b)=>StrCmpLogicalW(a,b));
      seenMedia.UnionWith(ready);foreach(string s in ready)growing.Remove(s);
      activeQueue=null;pool.Clear();folderItems.Clear();pool.AddRange(ready);watchBatch=true;RefreshMode();
      if(conflicts.Count>0){EndWatch();return;}
      Begin();
    }catch(Exception ex){if(path==watched){EndWatch();Info(ex.Message);}}
    finally{polling=false;}
  }
}
