using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Text.RegularExpressions;
using System.Runtime.InteropServices;

// The task and the model editor use the same controls. The editor keeps its
// own selection until the user saves the model settings.
sealed class TranslationLanguages {
  readonly ComboBox primary,secondary;
  string[] extraCodes;
  public string First{get;private set;}
  public string Second{get;private set;}
  public string[] Codes{get{return Second==""?new[]{First}:new[]{First,Second};}}
  public event Action Changed;

  public TranslationLanguages(ComboBox primary,ComboBox secondary,string first,string second){
    this.primary=primary;this.secondary=secondary;
    primary.ItemsSource=Lang.Choices.Skip(1).Select(SubTale.CodeChoice).ToArray();
    Set(first,second);
    primary.SelectionChanged+=delegate{
      if(primary.SelectedIndex<0)return;
      string next=Lang.Choices[primary.SelectedIndex+1];
      if(next!=First)Set(next,next==Second?First:Second);
    };
    secondary.SelectionChanged+=delegate{
      if(secondary.SelectedIndex>=0)Set(First,extraCodes[secondary.SelectedIndex]);
    };
  }
  public void Set(string first,string second){
    if(first==First&&second==Second)return;
    bool rebuild=first!=First;
    First=first;
    if(rebuild)extraCodes=new[]{""}.Concat(Lang.Choices.Skip(1).Where(c=>c!=First)).ToArray();
    Second=extraCodes.Contains(second)?second:"";
    primary.SelectedIndex=Array.IndexOf(Lang.Choices,First)-1;
    if(rebuild)secondary.ItemsSource=extraCodes.Select(c=>c==""?Lang.T("不添加","None"):SubTale.CodeChoice(c)).ToArray();
    secondary.SelectedIndex=Array.IndexOf(extraCodes,Second);
    if(Changed!=null)Changed();
  }
}

public sealed partial class SubTale {
  public sealed class FileRow : System.ComponentModel.INotifyPropertyChanged {
    public string FilePath{get;set;}
    string title;
    public string Title{get{return title;}set{if(title!=value){title=value;Changed("Title");}}}
    public string Kind{get;set;}
    string text,tip;
    System.Windows.Media.Brush color;
    public string Text{get{return text;}set{if(text!=value){text=value;Changed("Text");}}}
    public string ToolTip{get{return tip;}set{tip=value;Changed("ToolTip");}}
    public System.Windows.Media.Brush Foreground{get{return color;}set{if(color!=value){color=value;Changed("Foreground");}}}
    public event System.ComponentModel.PropertyChangedEventHandler PropertyChanged;
    void Changed(string property){
      var fn=PropertyChanged;
      if(fn!=null)fn(this,new System.ComponentModel.PropertyChangedEventArgs(property));
    }
    public override string ToString(){return FilePath;}
  }
  public sealed class ProcessingOptions {
    public int batch_size=5;
    public bool follow=true,smart=true;
    public int audio_track=1;
    public bool auto_audio=true, use_tracks=true, relisten=false, speakers=false, resume=true;
    public string format="srt";
    public string original="none",extra="";
  }
  ProcessingOptions options=new ProcessingOptions();
  string ProcessingFile{get{return Path.Combine(Lang.DirectoryPath,"processing.json");}}
  readonly string[] positions={"none","first","last"};
  TranslationLanguages outputs;
  string lastScrolled;
  string[] SubLines(){
    var names=outputs.Codes.ToList();
    if(options.original=="first")names.Insert(0,"orig");
    if(options.original=="last")names.Add("orig");
    return names.ToArray();
  }
  void StoreOptions(){
    try{
      Directory.CreateDirectory(Lang.DirectoryPath);
      File.WriteAllText(ProcessingFile,json.Serialize(options),new System.Text.UTF8Encoding(false));
    }catch(IOException e){Notice(e.Message);}catch(UnauthorizedAccessException e){Notice(e.Message);}
  }
  void ConfigureProcessing(){
    try{
      if(File.Exists(ProcessingFile))options=json.Deserialize<ProcessingOptions>(File.ReadAllText(ProcessingFile))??new ProcessingOptions();
    }catch(Exception){options=new ProcessingOptions();}
    if(options.batch_size<1||options.batch_size>100)options.batch_size=5;
    if(!positions.Contains(options.original))options.original="none";
    outputs=new TranslationLanguages(outputLanguage,Get<ComboBox>("ExtraLanguage"),Lang.PreferredTarget(),options.extra);
    options.extra=outputs.Second;
    outputs.Changed+=delegate{
      options.extra=outputs.Second;
      StoreOptions();
      RefreshMode();
      try{Lang.SaveTarget(outputs.First);}
      catch(IOException ex){Info(ex.Message);}catch(UnauthorizedAccessException ex){Info(ex.Message);}
    };
    var smart=Get<CheckBox>("SmartCaps");
    smart.IsChecked=options.smart;
    RoutedEventHandler split=delegate{options.smart=smart.IsChecked==true;StoreOptions();};
    smart.Checked+=split;smart.Unchecked+=split;
    var audio=Get<ComboBox>("AudioTrack");
    if(options.audio_track<1||options.audio_track>99)options.audio_track=1;
    audio.ItemsSource=new[]{T("自动选择","Automatic")}.Concat(Enumerable.Range(1,99).Select(k=>k.ToString())).ToArray();
    options.auto_audio=options.auto_audio&&options.audio_track==1;
    audio.SelectedIndex=options.auto_audio?0:options.audio_track;
    audio.SelectionChanged+=delegate{if(audio.SelectedIndex>=0){options.auto_audio=audio.SelectedIndex==0;options.audio_track=Math.Max(1,audio.SelectedIndex);AudioAvailability();StoreOptions();}};
    ConfigureExtras();
    var group=Get<ComboBox>("GroupSize");
    var follow=Get<CheckBox>("FollowActive");
    var orig=Get<ComboBox>("OriginalLine");
    group.ItemsSource=new[]{"1","3","5","10","20","50","100"};
    group.Text=options.batch_size.ToString();
    System.ComponentModel.DependencyPropertyDescriptor.FromProperty(ComboBox.TextProperty,typeof(ComboBox)).AddValueChanged(group,delegate{
      int size;
      if(Int32.TryParse(group.Text,out size)&&size>=1&&size<=100&&options.batch_size!=size){
        options.batch_size=size;StoreOptions();
      }
    });
    group.LostKeyboardFocus+=delegate{if(!group.IsKeyboardFocusWithin)group.Text=options.batch_size.ToString();};
    follow.IsChecked=options.follow;
    RoutedEventHandler changed=delegate{options.follow=follow.IsChecked==true;StoreOptions();};
    follow.Checked+=changed;follow.Unchecked+=changed;
    orig.ItemsSource=new[]{T("不显示原文","Translation only"),T("原文在上","Original first"),T("原文在下","Original last")};
    orig.SelectedIndex=Array.IndexOf(positions,options.original);
    orig.SelectionChanged+=delegate{
      if(orig.SelectedIndex<0)return;
      options.original=positions[orig.SelectedIndex];StoreOptions();RefreshMode();
    };
  }
  readonly List<string> pool=new List<string>();
  readonly HashSet<string> folderItems=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
  volatile bool cancelScan;
  bool scanning;
  string Srt{get{return "."+options.format;}}
  static bool Subtitle(string f){return new[]{".srt",".ass",".vtt"}.Contains(Path.GetExtension(f),StringComparer.OrdinalIgnoreCase);}
  // Keep in sync with story.LANG. Only tags at the end of an SRT basename count.
  static readonly Regex LanguageTag=new Regex(@"\.(?:en|zh|ja|ko|de|fr|es|it|pt|ru|ar|nl|pl|tr|vi|th|id|hi|uk|sv|el|he|eng|chi|chs|cht|zho|jpn|kor|spa|fra|deu|rus)(?:-[a-z]{2}|-Hans|-Hant)?$",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
  bool IsTarget(string stem){
    string tag=Target=="zh"?@"(?:中文|zh|zh-hans|zh-cn|zh-sg|zho|chs|chi)":Target=="zh-Hant"?@"(?:zh-hant|zh-tw|zh-hk|zh-mo|cht)":
      Target=="en"?@"(?:eng|en(?:-[a-z]{2})?)":Target=="ja"?@"(?:jpn|ja(?:-jp)?)":@"(?:kor|ko(?:-kr)?)";
    return Regex.IsMatch(stem,@"\."+tag+"$",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
  }
  string Stem(string path){
    string label=Path.GetFileNameWithoutExtension(path);
    if(!Subtitle(path))return label;
    string stem=Regex.Replace(LanguageTag.Replace(label,""),@"\.中文$","");
    return stem.Length==0?label:stem;
  }
  // Queue paths are absolute. Keep the original directory prefix, including UNC roots.
  // Path.GetDirectoryName on older .NET Framework versions rejects long paths even for a preview.
  static string ParentPrefix(string path){return path.Substring(0,path.Length-Path.GetFileName(path).Length);}
  string TranslationPath(string path){
    var stem=Stem(path);
    if(repairing)return Path.ChangeExtension(path,null)+(Lang.Code=="zh"?".修复":Lang.Code=="zh-Hant"?".修復":".fixed")+Srt;
    var plain=ParentPrefix(path)+stem+Srt;
    if(!Tagged&&!String.Equals(plain,path,StringComparison.OrdinalIgnoreCase))return plain;
    var code=Translating?String.Join("+",SubLines()):T("原语言","source");
    return ParentPrefix(path)+stem+"."+code+Srt;
  }
  void SetSteps(bool speech,bool translation){
    changing=true;
    extract.IsChecked=speech;translate.IsChecked=translation;
    changing=false;
  }
  void AdjustSteps(object sender,RoutedEventArgs args){
    if(changing)return;
    manualSteps=true;
    RefreshMode();
  }
  void UpdateNaming(object sender,RoutedEventArgs args){
    RefreshMode();
    try{Lang.SaveNaming(Tagged);}
    catch(IOException ex){Notice(ex.Message);}catch(UnauthorizedAccessException ex){Notice(ex.Message);}
  }
  void SaveOptions(object sender,RoutedEventArgs args){
    try{Lang.SaveFlags(Get<CheckBox>("Recursive").IsChecked==true,memory.IsChecked==true);}
    catch(IOException ex){Notice(ex.Message);}catch(UnauthorizedAccessException ex){Notice(ex.Message);}
  }
  readonly HashSet<string> conflicts=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
  [DllImport("shlwapi.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
  static extern int StrCmpLogicalW(string a,string b);
  public static string CodeChoice(string code){
    switch(code){
      case "zh":return T("简体中文","Simplified Chinese");
      case "zh-Hant":return T("繁体中文","Traditional Chinese");
      case "ja":return T("日语","Japanese");
      case "ko":return T("韩语","Korean");
      default:return T("英语","English");
    }
  }
  void ConfigureTasks(){
    Get<Button>("Repair").Click+=delegate{repairing=!repairing;RefreshMode();};
    var tagged=Get<RadioButton>("ByLanguage");var same=Get<RadioButton>("ByTitle");
    if(Lang.UseSuffix())tagged.IsChecked=true;else same.IsChecked=true;
    tagged.Checked+=UpdateNaming;same.Checked+=UpdateNaming;
    var recursive=Get<CheckBox>("Recursive");
    recursive.IsChecked=Lang.Flag(0);memory.IsChecked=Lang.Flag(1);
    recursive.Checked+=SaveOptions;recursive.Unchecked+=SaveOptions;
    memory.Checked+=SaveOptions;memory.Unchecked+=SaveOptions;
    extract.Checked+=AdjustSteps;extract.Unchecked+=AdjustSteps;
    translate.Checked+=AdjustSteps;translate.Unchecked+=AdjustSteps;
    System.Windows.Automation.AutomationProperties.SetName(outputLanguage,T("选择字幕语言","Choose subtitle language"));
    ConfigureProcessing();
    locale.ItemsSource=new[]{T("跟随系统","System default")}.Concat(Lang.Native.Skip(1)).ToArray();
    locale.SelectedIndex=Array.IndexOf(Lang.Choices,Lang.Preference);
    locale.SelectionChanged+=delegate{
      if(running!=null||scanning||locale.SelectedIndex<0)return;
      string choice=Lang.Choices[locale.SelectedIndex],before=Lang.Preference;
      if(choice==before)return;
      try{
        Lang.SaveTarget(Target);
        Lang.Select(choice);
        var other=new SubTale(new string[0]);
        other.pool.AddRange(pool);other.folderItems.UnionWith(folderItems);
        other.SetSteps(extract.IsChecked==true,translate.IsChecked==true);other.repairing=repairing;other.manualSteps=manualSteps;other.Navigate("General");
        other.outputLanguage.SelectedIndex=outputLanguage.SelectedIndex;
        other.memory.IsChecked=memory.IsChecked;other.report=report;
        other.Get<CheckBox>("Recursive").IsChecked=Get<CheckBox>("Recursive").IsChecked;
        other.RefreshMode();
        foreach(var selected in files.SelectedItems)other.files.SelectedItems.Add(other.files.Items[files.Items.IndexOf(selected)]);
        other.failed.UnionWith(failed);
        foreach(var pair in written)other.written[pair.Key]=pair.Value;
        foreach(var pair in cueNotes)other.cueNotes[pair.Key]=pair.Value;
        other.ProofAvailable();
        foreach(var kv in states)if(other.rows.ContainsKey(kv.Key)){
          other.states[kv.Key]=kv.Value;var status=other.rows[kv.Key];
          status.Text=kv.Value=="ok"?T("完成","Done"):kv.Value=="skip"?T("已跳过","Skipped"):T("失败","Failed");
          status.Foreground=rows[kv.Key].Foreground;status.ToolTip=rows[kv.Key].ToolTip;
        }
        if(completed){
          other.Get<Border>("Progress").Visibility=Visibility.Visible;other.completed=true;other.Get<ProgressBar>("Total").Value=100;
          other.Label("Batch").Text=T("整批进度  ","Batch  ")+states.Count+" / "+items.Count;
          other.Label("Summary").Text=T("完成","Done")+"  "+states.Values.Count(v=>v=="ok")+"     "+T("失败","Failed")+"  "+failed.Count;
        }
        other.ui.WindowStartupLocation=WindowStartupLocation.Manual;other.ui.Left=ui.Left;other.ui.Top=ui.Top;
        other.ui.Width=ui.Width;other.ui.Height=ui.Height;other.ui.WindowState=ui.WindowState;other.ResultActions();
        Application.Current.MainWindow=other.ui;other.ui.Show();ui.Close();
      }catch(Exception e){Notice(e.Message);}
    };
    Get<Button>("AddFolder").Click+=delegate{
      try{
        ChooseFiles(delegate{
          string folder=ExplorerFolder.Pick(ui,T("选择视频或字幕所在的文件夹","Select a media or subtitle folder"));
          if(folder!=null)Add(new[]{folder});
        });
      }catch(COMException ex){Notice(ex.Message);}
    };
    Get<Button>("Proof").Click+=delegate{
      var chosen=files.SelectedItems.Cast<FileRow>().Select(row=>row.FilePath).ToArray();
      var paths=chosen.Length>0?chosen:items.Count>0?items.ToArray():pool.Where(Subtitle).ToArray();
      if(paths.Length>0)Navigate("Proof",paths);
    };
    Get<Button>("EditNames").Click+=delegate{
      if(items.Count==0){Info(T("先添加文件，再选择要管理的作品。","Add files to manage names for a title."));return;}
      var selected=files.SelectedItems.Cast<object>().Select(x=>files.Items.IndexOf(x)).OrderBy(i=>i).Select(i=>items[i]).ToArray();
      Navigate("Series",selected.Length==0?items.ToArray():selected);
    };
  }
  void ProofAvailable(){
    Get<Button>("Proof").Visibility=Show(written.Count>0||items.Any(Subtitle)||(items.Count==0&&pool.Any(Subtitle)));
  }
  void UpdateTask(){
    if(watched!=null&&!Extracting)EndWatch();
    bool both=Extracting&&Translating;
    Get<FrameworkElement>("TargetPanel").Visibility=Translating?Visibility.Visible:Visibility.Collapsed;
    Get<StackPanel>("Steps").Visibility=repairing?Visibility.Collapsed:Visibility.Visible;
    Get<StackPanel>("RepairDetails").Visibility=repairing?Visibility.Visible:Visibility.Collapsed;
    Label("StepsTitle").Text=repairing?T("修复已有字幕","Repair subtitles"):T("处理步骤","Steps");
    Get<Button>("Repair").Content=repairing?T("返回生成字幕","Back to subtitles"):T("修复已有字幕","Repair subtitles");
    Label("ExtractHint").Text=Extracting?T("从视频或音频中听写对白","Create subtitles from video or audio"):T("使用已有的字幕文件","Use an existing subtitle file");
    string layers=String.Join("  +  ",SubLines().Select(code=>code=="orig"?T("原文","Original"):CodeChoice(code)));
    Label("LayerPreview").Text=T("同一条字幕，从上到下  ·  ","One subtitle, top to bottom  ·  ")+layers;
    Label("TranslateHint").Text=Translating&&SubLines().Length>1?layers:Translating?T("翻译后自动检查译文和时间轴","Check text and timing after translation"):T("保留原片语言","Keep the original language");
    Label("TitleExample").Text=T("片名","Film")+Srt;
    Label("TaggedExample").Text=T("片名","Film")+"."+(Extracting&&!Translating?T("原语言","source"):String.Join("+",SubLines()))+Srt;
    Get<ColumnDefinition>("FirstStage").Width=NeedsSrt?new GridLength(0):new GridLength(1,GridUnitType.Star);
    Get<ColumnDefinition>("LastStage").Width=Mode=="en"?new GridLength(0):new GridLength(1,GridUnitType.Star);
    Get<ColumnDefinition>("StageGap").Width=new GridLength(both?24:0);
    Get<StackPanel>("StageA").Visibility=NeedsSrt?Visibility.Collapsed:Visibility.Visible;
    Get<StackPanel>("StageB").Visibility=Mode=="en"?Visibility.Collapsed:Visibility.Visible;
  }
  IEnumerable<string> MatchingFiles(IEnumerable<string> candidates,HashSet<string> fromFolders){
    var tagged=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    if(NeedsSrt&&Translating&&!Tagged){
      foreach(var path in candidates.Where(Subtitle)){
        string stem=Path.GetFileNameWithoutExtension(path);
        if(LanguageTag.IsMatch(stem)&&!IsTarget(stem))tagged.Add(TranslationPath(path));
      }
    }
    foreach(string path in candidates){
      if(HasStep&&NeedsSrt!=Subtitle(path))continue;
      if(HasStep&&NeedsSrt&&fromFolders.Contains(path)){
        string stem=Path.GetFileNameWithoutExtension(path);
        if(Regex.IsMatch(stem,@"\.(修复|修復|fixed|reviewed(?:\.\d+)?)$",RegexOptions.IgnoreCase))continue;
        if(Translating){
          if(IsTarget(stem)||tagged.Contains(path)||Regex.IsMatch(stem,@"\.(?:zh(?:-Hant)?|en|ja|ko|orig)(?:\+(?:zh(?:-Hant)?|en|ja|ko|orig)){1,2}$",RegexOptions.IgnoreCase))continue;
        }
      }
      yield return path;
    }
  }
  void Refilter(){
    items.Clear();conflicts.Clear();
    items.AddRange(MatchingFiles(pool,folderItems));
    if(repairing||Translating||(Extracting&&!Tagged)){
      var inputs=new HashSet<string>(items,StringComparer.OrdinalIgnoreCase);
      foreach(var group in items.GroupBy(TranslationPath,StringComparer.OrdinalIgnoreCase))
        if(group.Count()>1||inputs.Contains(group.Key)&&!group.Contains(group.Key,StringComparer.OrdinalIgnoreCase))conflicts.UnionWith(group);
    }
    Reset();Render();
    var example=T("片名","Film")+(NeedsSrt?".en.srt":".mp4");
    var first=items.Count>0?items[0]:example;
    var preview=Path.GetFileName(TranslationPath(first));
    Label("Preview").Text=HasStep?T("保存示例","Filename preview")+"   "+preview:T("请至少开启一个步骤","Turn on at least one step");
    Label("Preview").ToolTip=Label("Preview").Text;
    Label("Summary").Text=T("保存到原文件夹","Save beside the source")+"  ·  "+T("已有同名字幕会跳过","Existing subtitles will be skipped");
    string message=items.Count==0?"":T("在本机处理","On this device");
    Label("Tip").Text=NeedsSrt?T("拖入字幕或文件夹","Drop subtitles or folders"):T("拖入视频、音频或字幕","Drop video, audio or subtitles here");
    Label("Tip2").Text=T("也可以拖入整个文件夹","You can also drop a folder");
    if(pool.Count>items.Count){
      message=T("按任务筛选","Filtered by task")+"  "+items.Count+" / "+pool.Count;
      if(items.Count==0){
        Label("Tip").Text=T("当前没有符合条件的文件","No matching files");
        Label("Tip2").Text=repairing?T("请添加要修复的字幕。","Add the subtitles to repair."):
          NeedsSrt?T("请添加字幕，或开启提取来处理视频。","Add subtitles or turn on Transcribe for media."):
          T("请添加视频或音频，或关闭提取来使用已有字幕。","Add media or turn off Transcribe to use subtitles.");
      }
    }
    if(!HasStep)message=T("请至少开启一个步骤","Turn on at least one step");
    if(conflicts.Count>0)message=T("输出重名。选中多余的原文件，按 Delete 从队列移除。原文件会保留。","Output conflict. Select unwanted entries and press Delete to remove them from the queue. Source files are kept.");
    Info(message);RefreshExtras();
  }
  void AppendFiles(List<string> direct,List<string> found,int skipped){
    // Leave existing rows, selection, output links and per-file clocks untouched.
    var compare=StringComparer.OrdinalIgnoreCase;
    var folders=new HashSet<string>(found,compare);
    folders.ExceptWith(direct);
    var inputs=new HashSet<string>(items,compare);
    var outputs=Extracting&&!Translating&&Tagged?null:new HashSet<string>(items.Select(TranslationPath),compare);
    var candidates=direct.Concat(found).Distinct(compare).ToList();
    var accepted=new List<string>();
    foreach(string f in MatchingFiles(candidates,folders)){
      if(inputs.Contains(f))continue;
      if(outputs!=null){
        string dest=TranslationPath(f);
        if(outputs.Contains(f)||inputs.Contains(dest)||!outputs.Add(dest))continue;
      }
      inputs.Add(f);accepted.Add(f);
    }
    skipped+=candidates.Count-accepted.Count;
    if(accepted.Count>0){
      var sameNames=new HashSet<string>(items.Concat(accepted).GroupBy(f=>Path.GetFileName(f),compare)
        .Where(g=>g.Count()>1).Select(g=>g.Key),compare);
      foreach(var row in display)if(sameNames.Contains(Path.GetFileName(row.FilePath)))row.Title=RowTitle(row.FilePath,true);
      foreach(string path in accepted){
        if(folders.Contains(path))folderItems.Add(path);
        pool.Add(path);items.Add(path);
        var row=CreateRow(path,sameNames.Contains(Path.GetFileName(path)));
        rows.Add(path,row);display.Add(row);
      }
      Label("Count").Text=T("文件队列  ·  ","Queue  ·  ")+items.Count;
      RefreshBatch();
      RememberQueue(items.ToArray());
    }
    Label("Summary").Text=String.Format(T("已追加 {0} 个文件","Added {0} files"),accepted.Count)+
      (skipped==0?"":String.Format(T("，跳过 {0} 个重复、重名或不适用的文件"," · Skipped {0} duplicates, conflicts or unsupported files"),skipped));
    Label("Summary").ToolTip=Label("Summary").Text;
  }
  void Collect(string dir,bool recursive,List<string> list,ref int skipped){
    var pending=new Stack<string>();pending.Push(dir);
    while(pending.Count>0&&!cancelScan){
      var root=pending.Pop();
      try{
        foreach(string child in Directory.EnumerateFileSystemEntries(root)){
          if(cancelScan)return;
          try{
            var attr=File.GetAttributes(child);
            if((attr&(FileAttributes.ReparsePoint|FileAttributes.System|FileAttributes.Hidden))!=0)continue;
            if((attr&FileAttributes.Directory)!=0){if(recursive)pending.Push(child);}
            else if(media.Contains(Path.GetExtension(child).ToLowerInvariant()))list.Add(Path.GetFullPath(child));
          }catch(IOException){skipped++;}catch(UnauthorizedAccessException){skipped++;}
        }
      }catch(IOException){skipped++;}catch(UnauthorizedAccessException){skipped++;}
    }
  }
  async void Add(IEnumerable<string> paths){
    var inputs=paths.Where(s=>!String.IsNullOrWhiteSpace(s)).ToArray();
    if(inputs.Length==0)return;
    var active=running;
    if(scanning||preparing||(active!=null&&(trying||stopped||closingQueue)))return;
    if(watched!=null)EndWatch();
    if(pool.Count==0)activeQueue=null;
    var direct=new List<string>();var folders=new List<string>();int skipped=0;
    bool recursive=Get<CheckBox>("Recursive").IsChecked==true;
    try{
      foreach(var s in inputs){
        if(Directory.Exists(s))folders.Add(s);
        else if(media.Contains(Path.GetExtension(s).ToLowerInvariant())&&File.Exists(s))direct.Add(Path.GetFullPath(s));
        else skipped++;
      }
      var found=new List<string>();
      if(folders.Count>0){
        scanning=true;cancelScan=false;
        if(active==null){Busy(true);timer.Stop();start.Content=T("取消扫描","Cancel scan");}
        else EnableImports();
        Info(T("正在读取文件夹…","Scanning folders…"));
        await Task.Run(delegate{
          foreach(var d in folders)Collect(d,recursive,found,ref skipped);
          if(!cancelScan)found.Sort((a,b)=>StrCmpLogicalW(a,b));
        });
        if(closed)return;
        if(cancelScan||active!=running){Info(T("已取消添加。","Import cancelled."));return;}
        if(active==null){scanning=false;Busy(false);}
      }
      if(active!=null){AppendFiles(direct,found,skipped);return;}
      var seen=new HashSet<string>(pool,StringComparer.OrdinalIgnoreCase);
      bool initial=pool.Count==0;
      foreach(var f in direct){folderItems.Remove(f);if(seen.Add(f))pool.Add(f);}
      foreach(var f in found)if(seen.Add(f)){pool.Add(f);folderItems.Add(f);}
      if(initial&&!manualSteps&&!repairing&&pool.Count>0&&pool.All(Subtitle))SetSteps(false,true);
      RefreshMode();
      if(pool.Count==0)Info(T("没有可添加的视频、音频或字幕。","No supported media or subtitles found."));
      if(skipped>0)Info(T("未能读取或不支持的项目 · ","Unreadable or unsupported items · ")+skipped);
    }catch(Exception e){Info(e.Message);}
    finally{
      if(scanning){
        scanning=false;
        if(!closed){
          if(running==null)Busy(false);
          else{EnableImports();ReplyToWorker();}
        }
      }
    }
  }
}
