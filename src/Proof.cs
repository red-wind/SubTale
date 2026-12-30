using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;

// One local worker per open review page. It keeps drafts out of the media folder.
public sealed class ProofPage : IDisposable {
    public readonly UserControl View;
    readonly JavaScriptSerializer codec=new JavaScriptSerializer{MaxJsonLength=32*1024*1024};
    readonly Func<string,bool> confirm;
    readonly string home=AppDomain.CurrentDomain.BaseDirectory;
    readonly ComboBox groups,filter,suggestions;
    readonly ListBox lines;
    readonly TextBox oldName,newName,begin,end,heard,draft;
    readonly string target;
    Process worker;
    StreamWriter input;
    Task<string> error;
    Reply state;
    Row active;
    bool filling,busy,closed,writing;
    string lastOld="",lastNew="";
    static string T(string zh,string en){return Lang.T(zh,en);}
    U Get<U>(string id) where U:class{return View.FindName(id) as U;}
    Button Btn(string key){return Get<Button>(key);}
    TextBlock Label(string key){return Get<TextBlock>(key);}
    static string NL(string s){return (s??"").Replace("\r\n","\n");}
    public class Row {
        public int id;
        public bool changed;
        public string name,path,number,start,end,before,time,source,note,draft,media;
        public string text {get;set;}
        public string Header {get{return "#"+number+"   "+start+"    "+name;}}
        public string Note {get{return changed?"✓  "+T("已修改","Edited"):note;}}
        public Visibility NoteVisibility {get{return String.IsNullOrEmpty(Note)?Visibility.Collapsed:Visibility.Visible;}}
        public Visibility ProposalVisibility {get{return String.IsNullOrEmpty(draft)?Visibility.Collapsed:Visibility.Visible;}}
        public string Proposal {get{return String.IsNullOrEmpty(draft)?"":"→  "+draft;}}
        public string PathTip {get{return path+"\n"+time+"\n"+before;}}
    }
    public class Suggestion {
        public string word,old,@new;
        public bool pinned;
        public override string ToString(){return word+"   "+old+" → "+@new+(pinned?"  ✓":"");}
    }
    public class Reply {
        public string[] groups,written;
        public Row[] rows;
        public Suggestion[] suggestions;
        public string warning,fatal,heard,translated,media;
        public int group,total,page,pages,count,affected;
        public bool undo,dirty;
    }
    public ProofPage(string code,string lang,Func<string,bool> ask){
        View=(UserControl)Lang.Load("Proof.xaml");
        target=code;confirm=ask;
        groups=Get<ComboBox>("TitleGroup");filter=Get<ComboBox>("Filter");suggestions=Get<ComboBox>("Suggestions");
        lines=Get<ListBox>("Lines");oldName=Get<TextBox>("Old");newName=Get<TextBox>("New");
        begin=Get<TextBox>("Begin");end=Get<TextBox>("End");heard=Get<TextBox>("Heard");draft=Get<TextBox>("Draft");
        Btn("TranslateLine").Content=T("翻译为","Translate to")+" "+lang;
        filter.ItemsSource=new[]{T("全部台词","All lines"),T("待复核","Flagged"),T("已修改","Edited"),T("断句建议","Line breaks")};
        filter.SelectedIndex=0;
        groups.SelectionChanged+=delegate{
            if(filling||groups.SelectedIndex<0)return;
            filling=true;oldName.Clear();newName.Clear();filter.SelectedIndex=0;filling=false;
            Query(0);
        };
        filter.SelectionChanged+=delegate{
            if(filling||busy)return;
            if(filter.SelectedIndex==3){oldName.Clear();newName.Clear();}
            Query(0);
        };
        suggestions.SelectionChanged+=delegate{
            if(filling||suggestions.SelectedIndex<0)return;
            var item=suggestions.SelectedItem as Suggestion;
            oldName.Text=item==null?"":item.old;newName.Text=item==null?"":item.@new;
            filling=true;filter.SelectedIndex=0;filling=false;
            Query(0);
        };
        lines.SelectionChanged+=delegate{if(!filling)Select();};
        oldName.TextChanged+=delegate{Enable();};newName.TextChanged+=delegate{Enable();};
        foreach(var box in new[]{oldName,newName})box.KeyDown+=(s,args)=>{if(args.Key==Key.Enter){Query(0);args.Handled=true;}};
        foreach(var box in new[]{begin,end,draft,heard})box.TextChanged+=delegate{if(!filling)Enable();};
        Btn("Prev").Click+=delegate{Query(state.page-1);};
        Btn("Next").Click+=delegate{Query(state.page+1);};
        Btn("Find").Click+=delegate{Query(0);};
        Btn("All").Click+=delegate{lines.SelectAll();};
        Btn("Replace").Click+=delegate{
            var ids=lines.SelectedItems.Cast<Row>().Where(x=>!String.IsNullOrEmpty(x.draft)).Select(x=>x.id).ToArray();
            if(ids.Length>0&&confirm((filter.SelectedIndex==3?T("断句建议","Line breaks"):oldName.Text+" → "+newName.Text)+"\n"+T("修改预览中选中的台词？可撤销。","Apply the selected previews? You can undo this.")+"  ("+ids.Length+")"))
                Send(new{op="replace",ids=ids});
        };
        Btn("Edit").Click+=delegate{Send(new{op="edit",id=active.id,text=NL(draft.Text),start=begin.Text,end=end.Text});};
        Btn("Revert").Click+=delegate{Select();};
        Btn("Undo").Click+=delegate{Send(new{op="undo"});};
        Btn("Export").Click+=delegate{
            if(confirm(T("在原文件旁另存校对副本，保留原文件。","Save reviewed copies beside the originals?")+
                       "\n"+T("涉及文件","Files")+"  "+state.affected+"    "+T("已修改","Edited")+"  "+state.count))
                Send(new{op="export"},true);
        };
        Btn("Play").Click+=delegate{Clip("play");};
        Btn("Listen").Click+=delegate{Clip("listen");};
        Btn("Use").Click+=delegate{Suggest(heard.Text);};
        Btn("TranslateLine").Click+=delegate{Send(new{op="translate",id=active.id,text=NL(heard.Text)});};
        Btn("Media").Click+=delegate{
            var pick=new OpenFileDialog{Title=T("关联音视频","Link media"),Filter=T("音视频","Media")+"|*.mp4;*.mkv;*.mov;*.avi;*.m4v;*.wmv;*.webm;*.mpg;*.mpeg;*.ts;*.m2ts;*.flv;*.mp3;*.wav;*.m4a;*.aac;*.opus;*.ogg;*.mka;*.flac"};
            if(pick.ShowDialog(Window.GetWindow(View))==true)
                Send(new{op="link",id=active.id,media=pick.FileName});
        };
    }
    void Clip(string op){
        Send(new{op=op,id=active.id,start=begin.Text,end=end.Text,media=active.media});
    }
    bool Pending {get{return active!=null&&(NL(draft.Text)!=active.text||begin.Text!=active.start||end.Text!=active.end);}}
    void Enable(){
        if(filling)return;
        bool locked=Pending;
        foreach(var field in new Control[]{groups,filter,suggestions,lines,oldName,newName,Btn("All"),Btn("Find"),Btn("Prev"),Btn("Next")})field.IsEnabled=!locked;
        oldName.IsEnabled=newName.IsEnabled=Btn("Find").IsEnabled=!locked&&filter.SelectedIndex!=3;
        Btn("Replace").IsEnabled=!locked&&lastOld==oldName.Text.Trim()&&lastNew==newName.Text.Trim()&&
            lines.SelectedItems.Cast<Row>().Any(x=>!String.IsNullOrEmpty(x.draft));
        Btn("Undo").IsEnabled=!locked&&state!=null&&state.undo;
        Btn("Export").IsEnabled=!locked&&state!=null&&state.dirty&&state.count>0;
        Btn("Edit").IsEnabled=locked&&draft.Text.Trim()!="";
        Btn("Revert").IsEnabled=locked;
        Btn("Play").IsEnabled=Btn("Listen").IsEnabled=active!=null&&!String.IsNullOrEmpty(active.media);
        Btn("Use").IsEnabled=Btn("TranslateLine").IsEnabled=heard.Text.Trim()!="";
    }
    void Select(){
        filling=true;
        active=lines.SelectedItem as Row;
        Get<StackPanel>("Editor").IsEnabled=active!=null;
        Label("Clip").Text=active==null?"":"#"+active.number+"   "+active.name;
        Label("Clip").ToolTip=active==null?"":active.path;
        Btn("Media").ToolTip=active==null?"":active.media;
        begin.Text=active==null?"":active.start;
        end.Text=active==null?"":active.end;
        heard.Text=active==null?"":active.source;
        draft.Text=active==null?"":active.text;
        Label("Before").Text=active==null?"":T("修改前","Before")+"   "+active.before;
        Label("Before").ToolTip=active==null?"":active.time+"\n"+active.before;
        filling=false;Enable();
    }
    void Suggest(string content){
        if(active==null)return;
        // A replacement suggested for a single language must not consume the other tracks.
        if(NL(draft.Text).Contains("\n")){
            if(draft.SelectionLength==0||NL(draft.SelectedText).Contains("\n")){
                Message(T("请先在下方选中要替换的一行，保留其他语言。","Select one line in the lower box to keep the other languages."),true);
                return;
            }
            draft.SelectedText=content;
        }else draft.Text=content;
        draft.Focus();
    }
    void Query(int page){
        if(busy||groups.SelectedIndex<0)return;
        Send(new{op="query",group=groups.SelectedIndex,page=page,view=new[]{"all","issues","changed","wrap"}[filter.SelectedIndex],
                 old=oldName.Text.Trim(),@new=newName.Text.Trim()});
    }
    void Message(string message,bool bad=false){
        var s=Label("Status");
        s.ToolTip=s.Text=message;s.Foreground=bad?Brushes.Firebrick:Brushes.SlateGray;
    }
    void Refresh(Reply reply){
        if(reply.fatal!=null){Message(reply.fatal,true);return;}
        if(reply.rows==null){
            Message("");
            if(reply.heard!=null){
                heard.Text=reply.heard;
                Message(T("请核对听写，再采用原文或翻译。","Check the transcript before using or translating it."));
            }
            if(reply.translated!=null)Suggest(reply.translated);
            if(reply.media!=null&&active!=null){
                foreach(var row in state.rows.Where(x=>x.path==active.path))row.media=reply.media;
                Btn("Media").ToolTip=reply.media;
                Enable();
            }
            return;
        }
        filling=true;
        var previous=active;
        state=reply;
        if(reply.groups!=null)groups.ItemsSource=reply.groups;
        groups.SelectedIndex=reply.group;
        lastOld=oldName.Text.Trim();lastNew=newName.Text.Trim();
        suggestions.Items.Clear();
        suggestions.Items.Add(T("译名差异","Name variants")+"   "+reply.suggestions.Length);
        foreach(var s in reply.suggestions)suggestions.Items.Add(s);
        suggestions.SelectedItem=(object)reply.suggestions.FirstOrDefault(x=>x.old==lastOld&&x.@new==lastNew)??suggestions.Items[0];
        suggestions.ToolTip=suggestions.SelectedItem.ToString();
        lines.ItemsSource=state.rows;
        var current=state.rows.FirstOrDefault(r=>previous!=null&&r.id==previous.id)??state.rows.FirstOrDefault();
        lines.SelectedItem=current;
        if(current!=null)lines.ScrollIntoView(current);
        Get<StackPanel>("Paging").Visibility=state.pages>1?Visibility.Visible:Visibility.Collapsed;
        Label("Page").Text=(reply.page+1)+" / "+reply.pages;
        Label("Counts").Text=T("台词","Lines")+"  "+state.total+"    ·    "+T("已修改","Edited")+"  "+state.count;
        Label("NoLines").Visibility=state.total==0?Visibility.Visible:Visibility.Collapsed;
        Select();
        if(reply.written!=null&&reply.written.Length>0)Message(T("已保存副本","Saved copies")+"  "+reply.written.Length+"   ·   "+String.Join("\n",reply.written));
        else if(!String.IsNullOrEmpty(reply.warning))Message(reply.warning,true);
        else if(filter.SelectedIndex==3)Message(T("仅调整换行，保留时间轴。","Only line breaks change. Timing stays intact."));
        else if(lastNew!=""&&lastOld!="")Message(T("选中要修改的行。已手动修改的台词会跳过。","Select the previews to apply. Edited lines are skipped."));
        else Message(T("原文件保持不变。没有声音时可关联对应的视频。","Originals stay intact. Link a video to hear the audio."));
    }
    public void Start(object[] files,int track,bool autoAudio=false){
        try{
            var info=new ProcessStartInfo(Path.Combine(home,@"python\python.exe"),"-B -X utf8 -u \""+Path.Combine(home,@"app\proof.py")+"\""){
                UseShellExecute=false,WorkingDirectory=home,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,
                RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
            info.EnvironmentVariables["SUBTALE_UI"]=Lang.Code;
            worker=Process.Start(info);
            error=worker.StandardError.ReadToEndAsync();
            input=new StreamWriter(worker.StandardInput.BaseStream,new UTF8Encoding(false)){AutoFlush=true};
            Send(new{op="open",target=target,files=files,track=track,auto_audio=autoAudio});
        }catch(Exception ex){Failed(ex);}
    }
    async void Send(object req,bool save=false){
        if(busy||closed)return;
        busy=true;writing=save;View.IsEnabled=false;
        Message(T("正在本机处理…","Working locally…"));
        try{
            var response=await Task.Run(delegate{
                input.WriteLine(codec.Serialize(req));
                var text=worker.StandardOutput.ReadLine();
                if(text==null)throw new IOException(error.Result);
                return codec.Deserialize<Reply>(text);
            });
            if(!closed){View.IsEnabled=true;Refresh(response);}
        }catch(Exception ex){if(!closed)Failed(ex);}
        finally{busy=false;writing=false;}
    }
    void Failed(Exception ex){View.IsEnabled=false;Message(ex.GetBaseException().Message,true);}
    public bool CanLeave(){
        if(writing)return false;
        if(busy||Pending||(state!=null&&state.dirty&&state.count>0))
            return confirm(T("退出校对并放弃尚未保存的修改？","Leave review and discard unsaved changes?"));
        return true;
    }
    public void Dispose(){
        closed=true;
        if(worker==null)return;
        try{
            if(!worker.HasExited){
                if(!busy&&input!=null)input.Close();
                if(!worker.WaitForExit(600))worker.Kill();
            }
        }catch(InvalidOperationException){}catch(IOException){}catch(System.ComponentModel.Win32Exception){}
        finally{worker.Dispose();}
    }
}
