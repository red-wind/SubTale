using System;
using System.IO;
using System.Text;
using System.Xml;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Reflection;
using System.Globalization;
using System.Windows;
using System.Windows.Markup;
using System.Collections.Generic;

public static class Lang {
    public static string DirectoryPath {
        get {return Environment.GetEnvironmentVariable("SUBTALE_DATA")??Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"data");}
    }
    static string Setting { get {return Path.Combine(DirectoryPath,"ui.txt");} }
    static string OptionsPath {get{return Path.Combine(DirectoryPath,"steps.txt");}}
    public static bool Flag(int index){
        try{var s=File.ReadAllText(OptionsPath).Trim();return s.Length!=2||s[index]!='0';}
        catch(IOException){}catch(UnauthorizedAccessException){}
        return true;
    }
    public static void SaveFlags(bool recursive,bool memory){
        Directory.CreateDirectory(DirectoryPath);
        File.WriteAllText(OptionsPath,(recursive?"1":"0")+(memory?"1":"0"),Encoding.ASCII);
    }
    static string NamingPath {get{return Path.Combine(DirectoryPath,"naming.txt");}}
    public static bool UseSuffix(){
        try{return File.ReadAllText(NamingPath).Trim()=="language";}
        catch(IOException){}catch(UnauthorizedAccessException){}
        return false;
    }
    public static void SaveNaming(bool suffix){
        Directory.CreateDirectory(DirectoryPath);
        File.WriteAllText(NamingPath,suffix?"language":"title",Encoding.ASCII);
    }
    static string SubtitleSetting { get {return Path.Combine(DirectoryPath,"subtitle-language.txt");} }
    public static string PreferredTarget(){
        try{
            var code=File.ReadAllText(SubtitleSetting).Trim();
            if(Array.IndexOf(Choices,code)>0)return code;
        }catch(IOException){}catch(UnauthorizedAccessException){}
        return Code;
    }
    public static void SaveTarget(string code){
        if(Array.IndexOf(Choices,code)<1)return;
        Directory.CreateDirectory(DirectoryPath);
        File.WriteAllText(SubtitleSetting,code,Encoding.ASCII);
    }
    public static readonly string[] Choices={"auto","zh","zh-Hant","en","ja","ko"};
    public static readonly string[] Native={"","简体中文","繁體中文","English","日本語","한국어"};
    public static string Preference=Initial();
    public static string Code {get {
        if(Preference!="auto")return Preference;
        var c=CultureInfo.CurrentUICulture;
        if(c.TwoLetterISOLanguageName=="zh")return c.Name=="zh-TW"||c.Name=="zh-HK"||c.Name=="zh-MO"||c.Name.Contains("Hant")?"zh-Hant":"zh";
        return c.TwoLetterISOLanguageName=="ja"||c.TwoLetterISOLanguageName=="ko"?c.TwoLetterISOLanguageName:"en";
    }}
    static string Initial(){
        var env=Environment.GetEnvironmentVariable("SUBTALE_UI");
        if(Array.IndexOf(Choices,env)>=0)return env;
        try{if(File.Exists(Setting)){var p=File.ReadAllText(Setting).Trim();if(Array.IndexOf(Choices,p)>=0)return p;}}
        catch(IOException){}catch(UnauthorizedAccessException){}
        return "auto";
    }
    public static void Select(string choice){
        if(Array.IndexOf(Choices,choice)<0)throw new ArgumentException("Unknown locale");
        Directory.CreateDirectory(DirectoryPath);
        File.WriteAllText(Setting,choice,Encoding.ASCII);
        Preference=choice;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
    static extern int LCMapStringEx(string locale,uint flags,string source,int count,StringBuilder dest,int size,IntPtr v,IntPtr p,IntPtr h);
    static readonly Dictionary<string,Dictionary<string,string>> resources=ReadResources();
    static Dictionary<string,Dictionary<string,string>> ReadResources(){
        using(var data=Assembly.GetExecutingAssembly().GetManifestResourceStream("languages.json"))
        using(var input=new StreamReader(data,Encoding.UTF8))
            return new JavaScriptSerializer().Deserialize<Dictionary<string,Dictionary<string,string>>>(input.ReadToEnd());
    }
    public static string T(string zh,string en){
        string code=Code,translation;
        if(code=="zh")return zh;
        if(resources.ContainsKey(code)&&resources[code].TryGetValue(en,out translation))return translation;
        if(code=="zh-Hant"){
            var output=new StringBuilder(zh.Length*2+2);
            if(LCMapStringEx("zh-CN",0x04000000,zh,-1,output,output.Capacity,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero)>0)return output.ToString();
        }
        return en;
    }
    static readonly Dictionary<string,string> labels=new Dictionary<string,string>{
        {"校对字幕","Proofread"},
        {"智能断句","Smart breaks"},
        {"听写时按停顿和语句断开。已有字幕只换行，保留时间轴。","Split speech at pauses and phrases. Existing subtitles keep their timing and only wrap long lines."},
        {"音轨编号","Audio track number"},
        {"显示范围","Show"},
        {"译名差异","Name variants"},
        {"查找","Find"},
        {"替换为","Replace with"},
        {"预览","Preview"},
        {"修改选中项","Apply to selected"},
        {"全选本页","Select page"},
        {"没有匹配的台词","No matching lines"},
        {"关联音视频","Link media"},
        {"开始时间","Start time"},
        {"结束时间","End time"},
        {"重新听写","Transcribe again"},
        {"▶  回听","▶  Listen"},
        {"原声听写","Transcript"},
        {"采用原文","Use transcript"},
        {"修改后","New text"},
        {"修改这一条","Apply edit"},
        {"还原此条","Reset line"},
        {"保存校对副本","Save copies"},
        {"撤销","Undo"},
        {"检查安装","Check setup"},
        {"检查音频组件、听写和翻译模型。","Check audio tools and both models."},
        {"字幕内容","Subtitle layout"},
        {"原文位置","Original dialogue"},
        {"原片语言","Source language"},{"译文语言","Target language"},{"第二种译文","Second translation"},
        {"语言与质量","Languages & quality"},{"语言与模型","Languages & models"},
        {"批量处理","Batch processing"},
        {"每组文件数","Files per group"},
        {"每组可设 1–100 个文件。保存这一组后再处理下一组。","Choose 1–100 files. Each group is saved before the next starts."},
        {"自动滚动到当前文件","Scroll to the active file"},
        {"软件更新","Software update"},
        {"检查更新","Check for updates"},
        {"下载并重启","Download and restart"},
        {"启动时检查更新","Check on startup"},
        {"每天最多检查一次。确认后才会下载和安装。","Checks once a day at most. Downloads require your approval."},
        {"只下载有变化的文件。模型、剧集译名和设置都会保留。","Only changed files are downloaded. Your models, names and settings stay in place."},
        {"选择模型","Choose models"},
        {"模型库与自定义","Model library & custom models"},
        {"选用 Hy-MT2 7B","Use Hy-MT2 7B"},
        {"返回模型选择","Back to selection"},
        {"全部取消关联","Disconnect all"},
        {"从本机添加模型","Add a local model"},
        {"请选择可信的 GGUF 对话模型或 Faster Whisper 文件夹。试载后从原位置读取。","Choose a trusted GGUF chat model or Faster Whisper folder. Files stay in place."},
        {"加载","Load"},
        {"粘贴模型文件或文件夹的完整路径","Paste a full model file or folder path"},
        {"听写模型","Transcription models"},
        {"翻译模型","Translation models"},
        {"最小化","Minimize"},
        {"最大化","Maximize"},
        {"还原","Restore"},
        {"处理记录","History"},
        {"自动记录的译名","Names from past episodes"},
        {"清空后仍保留手动译名和分组。","Clearing keeps your saved names and groups."},
        {"确认","Confirm"},
        {"本机已有模型","Models on this computer"},
        {"高级设置","Advanced settings"},
        {"保存地址","Save sites"},
        {"请输入包含 {file} 的 HTTPS 模板。","Use an HTTPS template with {file}."},
        {"地址已保存。","Sites saved."},
        {"适合对白密集、有口音或背景声的影片。处理时间较长。","Best for accents or dialogue over background noise. Takes more time."},
        {"兼顾速度和细节，适合日常剧集和多语言对白。","Balances speed and detail for series and multilingual dialogue."},
        {"适合清晰对白和快速预览。轻声对白可能漏听。","For clear speech and quick previews. Quiet words may be missed."},
        {"按当前设备推荐 · ","Recommended for this device · "},
        {"已使用自选组合","Custom selection"},
        {"在高级设置里查看当前的识别和翻译模型。","See the selected models under Advanced settings."},
        {"选择处理时间","Choose a date and time"},
        {"离开后将放弃未保存的模型设置，是否继续？","Discard unsaved model settings and leave?"},
        {"停止当前模型操作并离开？已下载的文件会保留。","Stop the model operation and leave? Downloaded files will be kept."},
        {"还没有处理记录。","No files processed yet."},
        {"取消","Cancel"},
        {"轻量","Light"},
        {"均衡","Balanced"},
        {"设置","Settings"},
        {"返回","Back"},
        {"处理步骤","Steps"},
        {"提取字幕","Transcribe"},
        {"翻译字幕","Translate"},
        {"修复已有字幕","Repair subtitles"},
        {"返回生成字幕","Back to subtitles"},
        {"从视频或音频中听写对白","Create subtitles from video or audio"},
        {"直接使用已有的 SRT 字幕","Use an existing SRT file"},
        {"翻译后自动检查译文和时间轴","Check text and timing after translation"},
        {"保留原片语言","Keep the original language"},
        {"请至少开启一个步骤","Turn on at least one step"},
        {"检查字幕文本和时间轴，修复结果另存。","Check text and timing. Save corrections in a separate file."},
        {"找到对应原文时会重译有问题的句子。时间轴保持不变，重叠和闪过的字幕会标在“处理记录”里。","With matching source subtitles, suspect lines are translated again. History lists overlaps and short cues. Timings stay the same."},
        {"拖入视频、音频或字幕","Drop video, audio or subtitles here"},
        {"也可以拖入整个文件夹","You can also drop a folder"},
        {"添加文件","Add files"},
        {"文件","Files"},
        {"字幕命名","Subtitle filenames"},
        {"与影片同名","Match the video"},
        {"加上语言后缀","Add language code"},
        {"保存在原文件旁。同名文件会跳过，原字幕不会被覆盖。","Saved next to the source. Existing subtitles are never overwritten."},
        {"通用","General"},
        {"其他选项","Options"},
        {"包含子文件夹","Include subfolders"},
        {"添加文件夹时一并查找下级目录","Search nested folders on import"},
        {"翻译下一集时参考之前的译名","Reuse names from earlier episodes"},
        {"识别与翻译","Speech and translation"},
        {"默认自动选择。可在此调整原片语言、速度和质量。","Automatic by default. Adjust input language, speed and quality here."},
        {"在本机处理","On this device"},
        {"已有同名字幕会跳过","Existing subtitles will be skipped"},
        {"保存到原文件夹","Save beside the source"},
        {"片名","Film"},
        {"原语言","source"},
        {"请添加视频或音频，或关闭提取来使用已有字幕。","Add media or turn off Transcribe to use SRT files."},
        {"请添加 SRT 字幕，或开启提取来处理视频。","Add an SRT file or turn on Transcribe for media."},
        {"请添加要校准的 SRT 字幕。","Add the SRT files you want to review."},
        {"请拖入文件或点击添加文件","Drop files or choose Add files"},
        {"当前没有符合条件的文件","No matching files"},
        {"选择字幕语言","Choose subtitle language"},
        {"保存示例","Filename preview"},
        {"正在判断原片语言","Detecting speech language"},
        {"已提取 {0} 条字幕","Transcribed {0} cues"},
        {"兼容引擎未完成，使用内置识别重试。","Retrying with the built-in speech engine."},
        {"SubTale","SubTale"},{"更多   ···","More   ···"},{"详细日志","View log"},
        {"仅保留失败项","Keep failed files only"},{"清空剧集记忆…","Clear series memory…"},{"使用说明","User guide"},
        {"界面语言","Interface language"},{"模型管理","Models"},{"选择原始语言、识别与翻译模型，下载或切换来源","Choose models, input language and download sites"},
        {"在本机处理  ·  字幕保存在原文件旁","Runs locally · saves next to the source"},
        {"处理任务","Task"},{"字幕语言","Subtitle language"},{"跨集记忆","Series memory"},{"剧集与译名","Series & names"},
        {"关闭后仍会使用手动添加的译名。","Names you enter still apply when this is off."},
        {"添加文件夹","Add folder"},{"含子文件夹","Subfolders"},
        {"剧集与译名  ·  SubTale","Series & names · SubTale"},{"所选文件","Selected files"},
        {"合集名称","Collection name"},{"归入合集","Group files"},{"恢复自动分组","Reset grouping"},
        {"作品","Title"},{"原文名称","Original name"},{"固定译名","Preferred name"},{"保存译名","Save name"},
        {"取消固定","Unpin"},{"清除本作品记忆","Forget this title"},{"使用所选文件的顺序。相同合集名可以跨目录共享译名。","Uses queue order. A named collection can span folders."},
        {"点选译名即可修改。保存后只用于这部作品和当前字幕语言。","Select a name to edit it. Changes apply to this title and subtitle language only."},
        {"＋ 添加文件","+ Add files"},{"清空","Clear"},{"文件队列","Queue"},{"字幕提取","Transcription"},{"字幕翻译","Translation"},
        {"等待开始","Waiting"},{"开始处理","Start"},{"就绪","Ready"},
        {"模型管理  ·  SubTale","Models · SubTale"},{"恢复推荐","Reset to auto"},{"正在读取设备和模型…","Detecting hardware and models…"},
        {"选择处理方案","Choose a preset"},{"自动推荐","Automatic"},{"轻量 · 省资源","Light"},{"均衡 · 日常使用","Balanced"},{"质量优先","Quality first"},
        {"取消关联","Disconnect all"},{"已经在其他软件里下载过模型？","Already have models on this computer?"},
        {"选择模型文件夹或单个 GGUF。通过校验后直接从原位置读取，节省磁盘空间。","Link a supported folder or GGUF file. Models stay in their original location."},
        {"选择模型文件夹…","Choose folder…"},{"选择 GGUF 文件…","Choose GGUF…"},
        {"高级设置 · 原片语言、单独选模型和下载站点","Advanced · input language, individual models and download sites"},
        {"原片说什么语言","Input language"},{"听写原话","Transcription"},{"翻译台词","Translation"},{"只用 CPU","CPU only"},
        {"只给某种原片语言换模型（可选）","Use a different model for one input language (optional)"},
        {"例如只让日语片使用 Qwen，其他影片照常处理。字幕输出语言仍由主窗口决定。","For example, use Qwen for Japanese films only. Choose the output language in the main window."},
        {"清除偏好","Clear rules"},{"模型下载站点","Download site"},{"编辑地址","Edit sites"},
        {"HTTPS 镜像根地址，也可以使用 {repo}、{revision}、{file}、{id} 模板","HTTPS URL or template with {repo}, {revision}, {file}, {id}"},
        {"正在检查安装状态…","Checking installed models…"},{"已下载的模型会保留。切换模型后，下个批次开始生效。","Changes apply to the next batch. Other model files stay on disk."},
        {"保存并应用","Save changes"},{"仅下载","Download only"},{"关闭","Close"}
    };
    static ResourceDictionary theme;
    public static FrameworkElement Load(string name){
        if(theme==null){
            using(var x=Assembly.GetExecutingAssembly().GetManifestResourceStream("Theme.xaml"))
                theme=(ResourceDictionary)XamlReader.Load(x);
            Application.Current.Resources.MergedDictionaries.Add(theme);
        }
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name)){
            if(Code=="zh")return (FrameworkElement)XamlReader.Load(stream);
            var doc=new XmlDocument();doc.Load(stream);
            foreach(XmlAttribute a in doc.SelectNodes("//@Title | //@*[name()='AutomationProperties.Name'] | //@Text | //@Header | //@Content | //@ToolTip | //@FontFamily")){
                string translation;
                if(a.Name=="FontFamily"&&a.Value=="Segoe MDL2 Assets")continue;
                if(a.Name=="FontFamily")a.Value=Code=="ja"?"Yu Gothic UI":Code=="ko"?"Malgun Gothic":Code=="zh-Hant"?"Microsoft JhengHei UI":"Segoe UI";
                else if(labels.TryGetValue(a.Value,out translation))a.Value=T(a.Value,translation);
            }
            using(var reader=new XmlNodeReader(doc))return (FrameworkElement)XamlReader.Load(reader);
        }
    }
}
