using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;

public class ModelPage : IDisposable {
    static string T(string zh,string en){return Lang.T(zh,en);}
    public class Item {
        public string id,name,kind,external,path,hint;
        public int minimum;
        public long size,missing;
        public bool installed,recommended;
        public override string ToString(){return name;}
    }
    public class Hardware { public string name,speech,translation,profile; public int mb; public bool cuda; }
    public class Preferences {
        public string translation,speech,language,source,custom,device,model_root,profile;
        public Dictionary<string,string> languages,external;
        public Dictionary<string,object> local_models,external_checks;
    }
    public class Scheme {
        public string tier,speech,translation,label,description;
        public Dictionary<string,string> directions,preferred;
    }
    public class Inventory {
        public Hardware hw;
        public Preferences config;
        public Item[] models,languages,sources;
        public string quickPick;
        public Dictionary<string,Scheme> schemes,cpuSchemes;
        public string error,library;
    }
    public class Progress { public string message,error,complete; public long done,total; public bool downloading; }
    public readonly UserControl View;
    string saved;
    public bool IsBusy {get{return worker!=null;}}
    public bool Starting {get{return state==null;}}
    public bool Modified {get{return state!=null&&(SitesDirty||saved!=Snapshot());}}
    string Snapshot(){
        var p=Read();
        return codec.Serialize(new object[]{outputs.Codes,p.profile,p.translation,p.speech,p.language,p.source,p.custom,p.device,
            p.languages.OrderBy(x=>x.Key).Select(x=>new[]{x.Key,x.Value}).ToArray(),
            p.external.OrderBy(x=>x.Key).Select(x=>new[]{x.Key,x.Value}).ToArray()});
    }
    public void Start(){Run("status");}
    public void BrowseLibrary(){ShowLibrary(true);}
    public void Dispose(){closed=true;Stop();}
    readonly string home=AppDomain.CurrentDomain.BaseDirectory;
    readonly JavaScriptSerializer codec=new JavaScriptSerializer();
    Inventory state;
    Dictionary<string,string> rules=new Dictionary<string,string>();
    bool filling,closed,cancelled,canDefer;
    Process worker;
    readonly ComboBox language,speech,translation,source,ruleLang,ruleTarget,ruleModel;
    readonly TranslationLanguages outputs;
    public event Action<string,string> OutputsSaved;
    string profile="auto";
    readonly HashSet<string> suggested=new HashSet<string>();
    readonly HashSet<string> optional=new HashSet<string>();
    static readonly string[] Presets={"Auto","Light","Balanced","Quality"};
    readonly TextBox address;
    readonly CheckBox cpu;
    readonly ProgressBar bar;
    readonly Button apply,download,close,reset;
    T Get<T>(string id) where T:class {return (T)View.FindName(id);}
    TextBlock Label(string id){return Get<TextBlock>(id);}
    static string Sel(ComboBox c){return c.SelectedItem==null?"auto":((Item)c.SelectedItem).id;}
    static string Size(long n){return n>=1000000000?(n/1e9).ToString("0.00")+" GB":(n/1e6).ToString("0.#")+" MB";}
    static void Choose(ComboBox c,string id){
        var match=c.Items.Cast<Item>().FirstOrDefault(x=>x.id==id);
        if(match!=null)c.SelectedItem=match;else c.SelectedIndex=0;
    }
    static void Fill(ComboBox c,IEnumerable<Item> items,string id,string first=null){
        c.Items.Clear();
        if(first!=null)c.Items.Add(new Item{id="auto",name=first});
        foreach(var item in items)c.Items.Add(item);
        Choose(c,id);
    }
    public ModelPage():this(Lang.PreferredTarget(),""){}
    public ModelPage(string first,string second){
        View=(UserControl)Lang.Load("Models.xaml");
        outputs=new TranslationLanguages(Get<ComboBox>("TargetLanguage"),Get<ComboBox>("SecondLanguage"),first,second);
        outputs.Changed+=LanguagesChanged;
        speech=Get<ComboBox>("Speech");translation=Get<ComboBox>("Translate");source=Get<ComboBox>("Source");
        language=Get<ComboBox>("Language");ruleLang=Get<ComboBox>("RuleLang");ruleModel=Get<ComboBox>("RuleModel");
        ruleTarget=Get<ComboBox>("RuleTarget");
        Label("RuleTitle").Text=T("按翻译方向指定模型","Choose a model by language pair");
        System.Windows.Automation.AutomationProperties.SetName(ruleLang,T("原片语言","Source language"));
        System.Windows.Automation.AutomationProperties.SetName(ruleTarget,T("译文语言","Target language"));
        System.Windows.Automation.AutomationProperties.SetName(ruleModel,T("翻译模型","Translation model"));
        address=Get<TextBox>("Address");cpu=Get<CheckBox>("Cpu");bar=Get<ProgressBar>("Transfer");
        apply=Get<Button>("Apply");download=Get<Button>("Download");close=Get<Button>("CancelTask");reset=Get<Button>("Reset");
        foreach(string button in Presets)Get<Button>(button).Click+=delegate{Preset(button.ToLowerInvariant());};
        Get<Button>("UseBatch").Click+=delegate{Choose(translation,state.quickPick);};
        Get<Button>("LinkSuggested").Content=T("查看模型","View models");
        Get<Button>("LinkSuggested").Click+=delegate{libraryKind="translation";ShowLibrary(true);};
        Get<Button>("LibraryBtn").Click+=delegate{ShowLibrary(true);};
        Label("StorageTitle").Text=T("模型存放位置","Model folder");
        Get<Button>("ChangeFolder").Content=T("更改位置…","Change folder…");
        Get<Button>("DefaultFolder").Content=T("使用默认位置","Use default");
        Get<Button>("ChangeFolder").Click+=delegate{
            try{
                var path=ExplorerFolder.Pick(Window.GetWindow(View),T("选择模型存放位置","Choose where to store models"));
                if(path!=null)Run("folder",path);
            }catch(Exception e){Message(e.Message,true);}
        };
        Get<Button>("DefaultFolder").Click+=delegate{Run("folder","");};
        Get<Button>("BackToChoices").Click+=delegate{ShowLibrary(false);};
        Get<Button>("ShowSpeech").Click+=delegate{libraryKind="speech";DrawLibrary();};
        Get<Button>("ShowText").Click+=delegate{libraryKind="translation";DrawLibrary();};
        var local=Get<TextBox>("LocalPath");
        local.TextChanged+=delegate{Get<TextBlock>("PathHint").Visibility=local.Text.Length==0?Visibility.Visible:Visibility.Collapsed;};
        local.KeyDown+=(sender,e)=>{
            if(e.Key==System.Windows.Input.Key.Enter){e.Handled=true;LinkPath(local.Text);}
        };
        Get<Button>("AddPath").Click+=delegate{LinkPath(local.Text);};
        Get<Button>("Folder").Click+=delegate{
            try{
                var folder=ExplorerFolder.Pick(Window.GetWindow(View),T("选择模型文件夹","Choose model folder"));
                if(folder!=null)LinkPath(folder);
            }catch(Exception ex){Message(ex.Message,true);}
        };
        Get<Button>("File").Click+=delegate{
            var pick=new Microsoft.Win32.OpenFileDialog{Filter="GGUF|*.gguf",CheckFileExists=true};
            if(pick.ShowDialog(Window.GetWindow(View))==true)LinkPath(pick.FileName);
        };
        Get<Button>("Detach").Click+=delegate{Run("detach");};
        Get<Expander>("Advanced").Expanded+=delegate{
            View.Dispatcher.BeginInvoke(new Action(()=>Get<Expander>("Advanced").BringIntoView(new Rect(0,0,160,400))));
        };
        language.SelectionChanged+=delegate{LanguagesChanged();};
        foreach(var c in new[]{speech,translation,source}) c.SelectionChanged+=delegate{Refresh();};
        foreach(var box in new[]{ruleLang,ruleTarget})box.SelectionChanged+=delegate{if(!filling)LoadRule();};
        ruleModel.SelectionChanged+=delegate{
            if(filling)return;
            string k=RuleKey(),v=Sel(ruleModel);
            if(v=="auto")rules.Remove(k);else rules[k]=v;
            Refresh();
        };
        Get<Button>("RemoveRules").Click+=delegate{rules.Clear();LoadRule();};
        Get<Button>("Edit").Click+=delegate{EditSites();};
        Get<Button>("CancelSites").Click+=delegate{CancelSites();};
        Get<Button>("SaveSites").Click+=delegate{SaveSites();};
        cpu.Click+=delegate{Refresh();};
        Get<Button>("SaveOnly").Content=T("仅保存选择","Save without downloading");
        Get<Button>("SaveOnly").Click+=delegate{Run("save");};
        apply.Click+=delegate{Run("apply");};download.Click+=delegate{Run("download");};
        reset.Click+=delegate{
            filling=true;
            foreach(var c in new[]{language,speech,translation,source})Choose(c,"auto");
            profile="auto";address.Text="";cpu.IsChecked=false;rules.Clear();filling=false;LoadRule();Message(T("已选自动方案，保存后生效。","Automatic settings selected. Save to apply."));
        };
        close.Click+=delegate{Stop();};
        Busy(true);
    }
    string libraryKind="translation";
    void LinkPath(string raw){
        string path=Environment.ExpandEnvironmentVariables(raw.Trim().Trim('"'));
        if(path.Length==0){Get<TextBox>("LocalPath").Focus();Message(T("请先选择或粘贴路径。","Choose a path or paste one first."),true);return;}
        Get<TextBox>("LocalPath").Text=path;
        Run("link",path);
    }
    void ShowLibrary(bool open){
        Get<StackPanel>("Choices").Visibility=open?Visibility.Collapsed:Visibility.Visible;
        Get<StackPanel>("Library").Visibility=open?Visibility.Visible:Visibility.Collapsed;
        if(open)DrawLibrary();
        Get<ScrollViewer>("Scroll").ScrollToTop();
    }
    static string StatusName(Item m){
        if(m.external!=null)return m.installed?T("外部","Linked"):T("路径失效","Missing");
        return m.installed?T("已安装","Installed"):T("可下载","Available");
    }
    static string Detail(Item m){
        string hint=m.hint??"";
        if(hint=="")hint=T("自定义模型，建议先试译一小段。","Custom model. Try a short sample first.");
        var memory=m.minimum>0?"  ·  "+Math.Ceiling(m.minimum/1024.0)+T(" GB 显存"," GB VRAM"):"";
        return StatusName(m)+"  ·  "+Size(m.size)+memory+"    "+hint;
    }
    Button ActionButton(string caption,Item m,string command){
        var button=new Button{Content=caption,Padding=new Thickness(10,5,10,5),Tag=command,Margin=new Thickness(0,0,4,0)};
        System.Windows.Automation.AutomationProperties.SetName(button,caption+"  "+m.name);
        if(command=="select"||command=="download-one")button.Style=(Style)View.FindResource("Soft");
        button.Click+=delegate{
            if(command=="select"){
                Choose(m.kind=="speech"?speech:translation,m.id);
                Message(m.name+"  ·  "+T("保存后从下一批开始使用。","Save to use this preset for the next batch."));
            }else Run(command,m.id);
        };
        return button;
    }
    void DrawLibrary(){
        if(filling||state==null||Get<StackPanel>("Library").Visibility!=Visibility.Visible)return;
        bool listen=libraryKind=="speech";
        Get<Button>("ShowSpeech").Tag=listen?"active":"";
        Get<Button>("ShowText").Tag=listen?"":"active";
        var list=Get<StackPanel>("ModelList");
        list.Children.Clear();
        string fixedId=Sel(listen?speech:translation);
        foreach(var m in state.models.Where(x=>x.kind==libraryKind)
                  .OrderByDescending(x=>optional.Contains(x.id)).ThenByDescending(x=>suggested.Contains(x.id)).ThenByDescending(x=>x.external!=null).ThenBy(x=>x.size)){
            var content=new StackPanel();
            var card=new Border{Style=(Style)View.FindResource("card"),Padding=new Thickness(15,12,15,11),
                Margin=new Thickness(0,7,0,0),Child=content,Tag=m.id};
            var title=new DockPanel();
            bool selected=m.id==fixedId;
            bool recommended=fixedId=="auto"&&suggested.Contains(m.id);
            if(selected||recommended||optional.Contains(m.id)){
                var mark=new TextBlock{Text=selected?T("已选用","Selected"):recommended?T("按方案选用","In this preset"):T("可选升级","Optional upgrade"),
                    FontSize=12,Foreground=Brushes.RoyalBlue,Margin=new Thickness(6,0,0,0),VerticalAlignment=VerticalAlignment.Center};
                DockPanel.SetDock(mark,Dock.Right);title.Children.Add(mark);
            }
            title.Children.Add(new TextBlock{Text=m.name,FontWeight=FontWeights.DemiBold,TextTrimming=TextTrimming.CharacterEllipsis,ToolTip=m.name});
            content.Children.Add(title);
            content.Children.Add(new TextBlock{Text=Detail(m),Style=(Style)View.FindResource("sub"),Margin=new Thickness(0,4,0,0)});
            if(m.installed||m.external!=null){
                var box=new TextBox{Text=m.path,IsReadOnly=true,ToolTip=m.path,Padding=new Thickness(0),Background=Brushes.Transparent,
                    BorderThickness=new Thickness(0),Foreground=Brushes.SlateGray,FontSize=12,Margin=new Thickness(0,4,0,0)};
                System.Windows.Automation.AutomationProperties.SetName(box,m.name);
                content.Children.Add(box);
            }
            var actions=new WrapPanel{Margin=new Thickness(0,8,0,0)};
            if(!selected&&(m.installed||m.external==null))actions.Children.Add(ActionButton(T("选用","Select"),m,"select"));
            if(m.installed)actions.Children.Add(ActionButton(T("校验文件","Verify files"),m,"verify-one"));
            else if(m.external==null)actions.Children.Add(ActionButton(T("仅下载","Download only"),m,"download-one"));
            if(m.external!=null)actions.Children.Add(ActionButton(T("取消关联","Disconnect"),m,"detach"));
            content.Children.Add(actions);
            list.Children.Add(card);
        }
    }
    sealed class Site {
        public string id{get;set;}
        public string name{get;set;}
        public string url{get;set;}
    }
    sealed class DirectoryConfig { public Site[] sources{get;set;} }
    string siteVersion;
    readonly Dictionary<string,TextBox> siteFields=new Dictionary<string,TextBox>();
    string SourceFile {get{return Path.Combine(home,"model-sources.json");}}
    bool SitesDirty {get{return siteFields.Values.Any(f=>f.Text.Trim()!=(string)f.Tag);}}
    void EditSites(){
        try{
            var box=Get<StackPanel>("SiteEditor");
            if(box.Visibility==Visibility.Visible){box.BringIntoView();return;}
            siteVersion=File.ReadAllText(SourceFile,Encoding.UTF8);
            var list=codec.Deserialize<DirectoryConfig>(siteVersion);
            var fields=Get<StackPanel>("SiteFields");
            fields.Children.Clear();siteFields.Clear();
            foreach(var site in list.sources){
                var input=new TextBox{Text=site.url,Tag=site.url,FontSize=13,ToolTip=site.name,Margin=new Thickness(0,4,0,8)};
                System.Windows.Automation.AutomationProperties.SetName(input,site.name);
                fields.Children.Add(new TextBlock{Text=site.name,FontWeight=FontWeights.DemiBold,Margin=new Thickness(1,6,0,0)});
                fields.Children.Add(input);siteFields.Add(site.id,input);
            }
            box.Visibility=Visibility.Visible;
            box.Dispatcher.BeginInvoke(new Action(()=>box.BringIntoView()));
        }catch(Exception ex){Message(ex.Message,true);}
    }
    void CancelSites(){
        Get<StackPanel>("SiteEditor").Visibility=Visibility.Collapsed;
        siteFields.Clear();
    }
    void SaveSites(){
        string tmp=null;
        try{
            // Retain names, region codes and any additional metadata in custom catalogs.
            var obj=codec.Deserialize<Dictionary<string,object>>(siteVersion);
            foreach(var row in (System.Collections.IEnumerable)obj["sources"]){
                var site=(Dictionary<string,object>)row;
                var field=siteFields[(string)site["id"]];
                string url=field.Text.Trim();Uri check;
                if(!Uri.TryCreate(url,UriKind.Absolute,out check)||check.Scheme!=Uri.UriSchemeHttps||
                    !String.IsNullOrEmpty(check.UserInfo)||!url.Contains("{file}")){
                    field.Focus();Message(T("请输入包含 {file} 的 HTTPS 模板。","Use an HTTPS template with {file}."),true);return;
                }
                site["url"]=url;
            }
            if(File.ReadAllText(SourceFile,Encoding.UTF8)!=siteVersion){
                Message(T("地址已在其他地方修改。请取消编辑后再打开。","Sites changed elsewhere. Cancel and reopen the editor."),true);return;
            }
            tmp=SourceFile+"."+Guid.NewGuid().ToString("N")+".tmp";
            File.WriteAllText(tmp,codec.Serialize(obj),new UTF8Encoding(false));
            File.Replace(tmp,SourceFile,null);
            CancelSites();Message(T("地址已保存。","Sites saved."));
        }catch(Exception ex){Message(ex.Message,true);}
        finally{if(tmp!=null&&File.Exists(tmp))try{File.Delete(tmp);}catch(IOException){}}
    }
    void Stop(){
        cancelled=true;
        if(worker!=null)try{if(!worker.HasExited)worker.Kill();}catch(Exception ex){Message(ex.Message,true);}
    }
    void Message(string msg,bool bad=false){
        var label=Label("Message");label.Text=msg;label.ToolTip=msg;
        label.Foreground=bad?Brushes.Firebrick:Brushes.SlateGray;
    }
    void Busy(bool busy){
        bool active=!busy&&state!=null;
        Get<StackPanel>("Form").IsEnabled=active;
        apply.IsEnabled=download.IsEnabled=reset.IsEnabled=active;
        close.Visibility=bar.Visibility=Visibility.Collapsed;
        Get<Button>("SaveOnly").Visibility=active&&canDefer?Visibility.Visible:Visibility.Collapsed;
    }
    void Preset(string selected){
        profile=selected;
        filling=true;Choose(speech,"auto");Choose(translation,"auto");filling=false;
        Refresh();Message(T("保存后从下一批开始使用。","Save to use this preset for the next batch."));
    }
    string DefaultTranslation(Scheme plan,string input,string target){
        string key;
        if(target!="auto"){
            if(rules.TryGetValue(input,out key))return key;
            if(plan.directions.TryGetValue(input+">"+target,out key))return key;
        }
        return plan.translation;
    }
    string RuleKey(){
        return Sel(ruleLang)+(Sel(ruleTarget)=="auto"?"":">"+Sel(ruleTarget));
    }
    string RuleName(string key){
        var parts=key.Split('>');
        var item=state.languages.FirstOrDefault(m=>m.id==parts[0]);
        return (item==null?parts[0]:item.name)+(parts.Length==2?" → "+SubTale.CodeChoice(parts[1]):"");
    }
    IEnumerable<Item> Models(string kind){
        foreach(var m in state.models.Where(x=>x.kind==kind))
            yield return new Item{id=m.id,name=m.name+(m.external!=null?"  ·  "+StatusName(m):m.installed?"":"  ·  "+T("可下载","Available"))};
    }
    string ModelName(string key){return state.models.First(x=>x.id==key).name;}
    void LanguagesChanged(){
        if(filling||state==null)return;
        filling=true;
        if(Sel(language)!="auto")Choose(ruleLang,Sel(language));
        Choose(ruleTarget,outputs.First);
        filling=false;
        LoadRule();
    }
    void LoadRule(){
        filling=true;
        string value;rules.TryGetValue(RuleKey(),out value);Choose(ruleModel,value??"auto");
        filling=false;Refresh();
    }
    public void Populate(Inventory status,Preferences current){
        filling=true;state=status;var hw=state.hw;var p=current??state.config;
        Label("StoragePath").Text=status.library??Path.Combine(home,"models");
        Label("StoragePath").ToolTip=Label("StoragePath").Text;
        Get<Button>("DefaultFolder").Visibility=String.IsNullOrEmpty(p.model_root)?Visibility.Collapsed:Visibility.Visible;
        Label("Hardware").Text=hw.name+(hw.mb>0?T("   ·   显存 ","   ·   VRAM ")+(hw.mb/1024.0).ToString("0.#")+" GB":T("   ·   CPU 模式","   ·   CPU mode"));
        Label("Hardware").ToolTip=T("启动时读取 NVIDIA 驱动。按显存总量推荐，未进行跑分。","Reads the NVIDIA driver. Recommendations use total VRAM, not benchmarks.");
        profile=p.profile??"auto";
        foreach(string id in Presets)Get<Button>(id).Content=state.schemes[id.ToLowerInvariant()].label;
        Get<Button>("UseBatch").Content=T("固定使用 ","Always use ")+ModelName(state.quickPick);
        rules=new Dictionary<string,string>(p.languages);
        string previous=ruleLang.Items.Count==0?p.language:Sel(ruleLang);
        string previousTarget=ruleTarget.Items.Count==0?outputs.First:Sel(ruleTarget);
        Fill(language,state.languages,p.language,T("自动识别","Auto-detect"));
        Fill(speech,Models("speech"),p.speech,T("自动推荐   ·   ","Automatic   ·   ")+ModelName(hw.speech));
        Fill(translation,Models("translation"),p.translation,T("自动推荐   ·   ","Automatic   ·   ")+ModelName(hw.translation));
        Fill(source,state.sources,p.source);
        Fill(ruleLang,state.languages,previous);
        Fill(ruleTarget,Lang.Choices.Skip(1).Select(c=>new Item{id=c,name=SubTale.CodeChoice(c)}),previousTarget,T("所有译文","All targets"));
        Fill(ruleModel,Models("translation"),"auto",T("使用默认方案","Use default"));
        var links=state.models.Where(x=>x.external!=null).ToArray();
        Get<Button>("Detach").Visibility=links.Length>0?Visibility.Visible:Visibility.Collapsed;
        Label("Linked").Visibility=links.Length==0?Visibility.Collapsed:Visibility.Visible;
        Label("Linked").Text=links.Length==0?"":T("原位读取 · ","Linked · ")+String.Join(" / ",links.Select(x=>x.name+(x.installed?"":T("（找不到）"," (missing)"))));
        Label("Linked").ToolTip=String.Join("\n",links.Select(x=>x.name+"  "+x.external));
        cpu.IsChecked=p.device=="cpu";address.Text=p.custom??"";
        filling=false;LoadRule();
    }
    Preferences Read(){
        return new Preferences{profile=profile,translation=Sel(translation),speech=Sel(speech),source=Sel(source),language=Sel(language),
            model_root=state.config.model_root,external=state.config.external,local_models=state.config.local_models??new Dictionary<string,object>(),
            external_checks=state.config.external_checks??new Dictionary<string,object>(),languages=new Dictionary<string,string>(rules),custom=address.Text.Trim(),device=cpu.IsChecked==true?"cpu":"auto"};
    }
    static void AddRoute(Dictionary<string,List<string>> routes,string model,string target,string input){
        string key=model+">"+target;
        if(!routes.ContainsKey(key))routes[key]=new List<string>();
        routes[key].Add(input);
    }
    void SetAutoName(ComboBox box,string name){
        var item=(Item)box.Items[0];
        string text=T("按方案选择 · ","Preset · ")+name;
        if(item.name==text)return;
        filling=true;
        bool active=box.SelectedIndex==0;
        box.Items[0]=new Item{id="auto",name=text};
        if(active)box.SelectedIndex=0;
        filling=false;
    }
    void Refresh(){
        if(filling||state==null)return;
        var p=Read();var hw=state.hw;
        bool auto=p.translation=="auto";
        Get<Grid>("Rules").IsEnabled=auto;
        Get<Button>("RemoveRules").IsEnabled=auto&&rules.Count>0;
        string note=T("指定后优先使用所选模型，其他语言沿用当前方案。","Your choices take priority. Other languages follow the preset.");
        if(rules.Count>0)note=String.Join("    ",rules.Select(r=>RuleName(r.Key)+" · "+ModelName(r.Value)));
        if(!auto)note=T("已固定翻译模型。切回自动选择即可使用下方偏好。","A fixed translator overrides these rules. Switch to automatic to use them.");
        Label("Policy").Text=note;Label("Policy").ToolTip=note;Label("Policy").MaxHeight=54;
        bool custom=p.source=="custom";
        address.Visibility=custom?Visibility.Visible:Visibility.Collapsed;
        Label("SourceTip").Text=custom?T("输入 HTTPS 镜像根地址，或含 {repo}、{revision}、{file} 的模板。","Enter an HTTPS base URL or a template with {repo}, {revision}, {file}."):
             T("仅用于下载缺少的模型。自动模式优先中国大陆站点，失败后切换。","Only for missing models. Automatic tries global sites first, then alternatives.");
        var plans=p.device=="cpu"?state.cpuSchemes:state.schemes;
        var plan=plans[profile];
        string a=p.speech=="auto"?plan.speech:p.speech;
        suggested.Clear();suggested.Add(a);
        bool detect=p.language=="auto";
        language.ToolTip=detect?T("自动识别，每个文件单独判断","Detect for each file"):RuleName(p.language);
        var sources=detect?new[]{"und"}.Concat(state.languages.Select(l=>l.id)):new[]{p.language};
        var routes=new Dictionary<string,List<string>>();
        string first=null;
        optional.Clear();
        var targets=outputs.Codes;
        foreach(string target in targets){
            foreach(string input in sources){
                string pair=input+">"+target;
                string model=p.translation;
                if(auto&&!rules.TryGetValue(pair,out model)){
                    model=DefaultTranslation(plan,input,target);
                    string preferred;
                    if(!rules.ContainsKey(input)&&plan.preferred.TryGetValue(pair,out preferred)&&preferred!=model&&p.device!="cpu"){
                        var other=state.models.First(x=>x.id==preferred);
                        if(!other.installed&&hw.mb>=other.minimum){
                            optional.Add(preferred);AddRoute(routes,preferred,target,input);
                        }
                    }
                }
                if(first==null)first=model;
                suggested.Add(model);
                if(auto&&(detect?model!=plan.translation:targets.Length>1))AddRoute(routes,model,target,input);
            }
        }
        var selected=state.models.Where(m=>suggested.Contains(m.id)).ToList();
        long need=selected.Sum(x=>x.missing);
        bool heavy=selected.Any(x=>x.minimum>hw.mb);
        bool customModels=!auto||p.speech!="auto";
        foreach(string id in Presets){
            var button=Get<Button>(id);bool chosen=!customModels&&profile==id.ToLowerInvariant();
            button.Tag=chosen?"active":"";
            System.Windows.Automation.AutomationProperties.SetItemStatus(button,chosen?T("已选择","Selected"):"");
        }
        Label("Description").Text=customModels?T("自选模型优先。选择上方方案可恢复自动选择。","Manual choices take priority. Pick a preset to restore automatic selection."):
            (profile=="auto"?plans[plan.tier].label+"  ·  ":"")+plan.description;
        Label("SpeechInfo").Text=Detail(state.models.First(m=>m.id==a));
        Label("TextInfo").Text=Detail(state.models.First(m=>m.id==first));
        SetAutoName(ruleModel,ModelName(DefaultTranslation(plan,Sel(ruleLang),Sel(ruleTarget))));
        SetAutoName(speech,ModelName(plan.speech));
        SetAutoName(translation,ModelName(auto?first:plan.translation));
        speech.ToolTip=ModelName(a);translation.ToolTip=ModelName(first);
        var summary=new List<string>();
        foreach(var item in routes){
            var parts=item.Key.Split('>');
            bool availableLater=optional.Contains(parts[0]);
            string prefix=String.Join(T("、",", "),item.Value.Select(RuleName))+" → "+SubTale.CodeChoice(parts[1]);
            summary.Add(prefix+(availableLater?T(" 可选 "," · optional "):" · ")+ModelName(parts[0]));
        }
        string details=!auto?T("所有语言固定使用此模型。","Fixed for every input language."):
            summary.Count==0?T("可在高级设置中按翻译方向指定模型。","Choose a model for each language pair in Advanced."):String.Join("\n",summary);
        Label("Routing").Text=details;Label("Routing").ToolTip=details;
        Get<Button>("LinkSuggested").Visibility=optional.Count>0?Visibility.Visible:Visibility.Collapsed;
        Get<Button>("UseBatch").Visibility=p.translation==state.quickPick?Visibility.Collapsed:Visibility.Visible;
        DrawLibrary();
        Label("Compute").Text=p.device=="cpu"?T("识别和翻译均使用 CPU。","Both stages use the CPU."):heavy?T("显存可能不足，较大的翻译模型会改用 CPU，速度会变慢。","Larger models will use the CPU and may be slow."):
            hw.cuda?T("优先使用显卡，启动失败时改用 CPU。","Uses the GPU when available, with CPU fallback."):hw.mb>=2600?T("听写使用 CPU，翻译优先尝试显卡。","CPU for speech. Tries GPU for translation.") :T("使用 CPU，建议选择轻量模型。","CPU mode. Light is recommended.");
        bool broken=selected.Any(x=>x.external!=null&&!x.installed);
        Label("Amount").Text=broken?T("外部模型已移动，请重新关联或取消关联。","Linked model missing. Relink or disconnect it."):
            need>0?T("还需下载 ","Download required · ")+Size(need):T("所选模型均在本机，无需下载。","All selected models are available locally.");
        canDefer=need>0&&!broken;
        Get<Button>("SaveOnly").Visibility=canDefer&&worker==null?Visibility.Visible:Visibility.Collapsed;
        apply.Content=need>0&&!broken?T("下载并应用","Download and apply"):T("保存并应用","Save changes");
        download.Content=need>0&&!broken?T("仅下载","Download only"):T("校验文件","Verify files");
        bar.Value=0;
    }
    void ShowProgress(Progress progress){
        if(closed||worker==null||cancelled)return;
        close.Visibility=Visibility.Visible;
        bool transferring=progress.downloading&&progress.total>0;
        bar.Visibility=transferring?Visibility.Visible:Visibility.Collapsed;
        if(transferring){
            bar.Value=100.0*progress.done/progress.total;
            Label("Amount").Text=progress.message+"   "+bar.Value.ToString("0.0")+"%";
            Message(Size(progress.done)+" / "+Size(progress.total)+T("   ·   取消后可继续下载。","   ·   Downloads can resume later."));
        }else{
            Label("Amount").Text=progress.message;
            Message(T("正在核验文件，不会写入外部目录。","Checking files without modifying their folder."));
        }
    }
    async void Run(string command,string path=null){
        if(worker!=null||closed)return;
        bool single=command=="verify-one"||command=="download-one";
        bool preview=command=="folder"||command=="link"||command=="detach"||single;
        if(SitesDirty){Message(T("请先保存或取消地址修改。","Save or cancel site edits first."),true);return;}
        bool remember=command=="status"||command=="apply"||command=="save";
        string req=null;var js=new JavaScriptSerializer();
        var current=command=="status"?null:Read();
        string feedback=null;bool success=false;
        Busy(true);cancelled=false;
        if(command=="save"||command=="apply"&&!canDefer)Message(T("正在保存","Saving")+"…");
        else if(preview||command=="download")Message(T("正在检查模型…","Checking models…"));
        try{
            if(current!=null){
                req=Path.Combine(Path.GetTempPath(),"SubTale-model-"+Guid.NewGuid().ToString("N")+".json");
                var doc=codec.Deserialize<Dictionary<string,object>>(codec.Serialize(current));
                doc["targets"]=outputs.Codes;
                if(command=="apply"||command=="download")doc["local_only"]=!canDefer;
                if(path!=null)doc["path"]=path;
                File.WriteAllText(req,codec.Serialize(doc),new UTF8Encoding(false));
            }
            do{
                bool loading=command=="status"||preview;
                var info=new ProcessStartInfo(Path.Combine(home,@"python\python.exe"),
                   "-B -X utf8 -u \""+Path.Combine(home,@"app\modelhub.py")+"\" "+command+(req==null?"":" \""+req+"\"")){
                    UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=home,
                    RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
                info.EnvironmentVariables["SUBTALE_UI"]=Lang.Code;
                string err="";
                Inventory loaded=null;
                using(var proc=new Process{StartInfo=info}){
                    worker=proc;
                    proc.ErrorDataReceived+=(s,e)=>{if(!String.IsNullOrEmpty(e.Data))err=e.Data;};
                    proc.Start();proc.BeginErrorReadLine();
                    await Task.Run(delegate{
                        string line;
                        while((line=proc.StandardOutput.ReadLine())!=null){
                            var evt=js.Deserialize<Progress>(line);
                            if(evt.error!=null){err=evt.error;continue;}
                            if(loading&&evt.message==null&&evt.complete==null)loaded=js.Deserialize<Inventory>(line);
                            else if(evt.complete!=null)feedback=evt.complete;
                            else if(evt.message!=null)View.Dispatcher.BeginInvoke(new Action(()=>ShowProgress(evt)));
                        }
                        proc.WaitForExit();
                    });
                    if(closed)return;
                    if(cancelled){Message(T("已取消，保留之前的选择。","Cancelled. Previous settings retained."));return;}
                    if(proc.ExitCode!=0)throw new Exception(err==""?T("操作没有完成，请检查运行环境和网络。","Check your installation and connection."):err);
                    worker=null;
                }
                if(loading){
                    if(loaded==null)throw new Exception(T("无法读取模型清单。","Could not load model inventory."));
                    if(command=="link"){
                        var match=loaded.models.FirstOrDefault(x=>x.external!=null&&String.Equals(x.external,path,StringComparison.OrdinalIgnoreCase));
                        if(match!=null)libraryKind=match.kind;
                        Get<TextBox>("LocalPath").Clear();
                    }
                    Populate(loaded,null);
                    if(remember)saved=Snapshot();
                    if(command=="folder")Message(T("位置已保存。已有文件仍在原处。","Folder saved. Existing files stay where they are."));
                    else if(preview&&!single)Message(command=="link"?T("已关联，确认所选模型后请保存。","Linked. Check your selections and save."):
                       T("原文件不会删除。保存后取消关联。","Save to disconnect. Original files stay on disk."));
                    if(feedback!=null)Message(feedback);
                    success=true;
                }else{
                    if(command=="apply"||command=="save"){
                        if(OutputsSaved!=null)OutputsSaved(outputs.First,outputs.Second);
                        File.Delete(req);req=null;
                    }
                    command="status";
                }
            }while(!success);
        }catch(Exception ex){Message(ex.Message,true);}
        finally{
            worker=null;Busy(false);
            if(!success&&state!=null)Refresh();
            if(req!=null)try{File.Delete(req);}catch(IOException){}
        }
    }
}
