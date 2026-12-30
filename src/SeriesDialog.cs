using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Web.Script.Serialization;

public class SeriesPage {
  public readonly UserControl View;
  readonly Func<string,bool> Confirm;
  public bool IsBusy { get {return busy;} }
  public void Start(){Run("list","");}
  public class Group {
    public string key,label,folder,kind,first;
    public int count;
    public override string ToString(){
      var tag=kind=="collection"?T("手动合集","Collection"):kind=="single"?T("单片","Standalone"):T("自动分组","Automatic");
      return tag+"  ·  "+label+"   ("+count+")"+(kind=="collection"?"":"   /   "+folder);
    }
  }
  public class NamePair { public string word,form;public bool pinned; }
  public class Result { public Group[] groups;public string active,fatal;public string[] collections;public NamePair[] names; }
  readonly string[] paths;
  readonly string target;
  readonly ComboBox scope,collection;
  readonly TextBox word,form;
  readonly ListBox names;
  bool busy;
  static string T(string a,string b){return Lang.T(a,b);}
  T Get<T>(string id) where T:class {return View.FindName(id) as T;}
  public SeriesPage(string[] selected,string code,string title,Func<string,bool> confirm){
    Confirm=confirm;paths=selected;target=code;View=(UserControl)Lang.Load("Series.xaml");
    scope=Get<ComboBox>("Scope");collection=Get<ComboBox>("Collection");names=Get<ListBox>("Names");
    word=Get<TextBox>("Word");form=Get<TextBox>("Form");
    var summary=Get<TextBlock>("Selected");
    summary.Text=T("管理文件","Files in scope")+"  ·  "+paths.Length+"     "+Path.GetFileName(paths[0])+(paths.Length>1?" …":"");
    summary.ToolTip=String.Join("\n",paths.Take(20));
    Get<TextBlock>("Output").Text=T("字幕语言","Subtitle language")+"  ·  "+title;
    Get<TextBlock>("Placeholder").Text=T("尚无译名。可在下方添加。","No names yet. Add a name below.");
    Get<Button>("Group").Click+=delegate{
      if(collection.Text.Trim()==""){Message(T("输入新合集名称或选择已有合集。","Enter or choose a collection."),true);return;}
      if(Confirm(T("将上方文件归入同一合集？会按队列顺序共享记忆。","Group these files and share memory in queue order?")+
        "\n\n"+T("管理文件","Files in scope")+"  "+paths.Length+"   →   "+collection.Text.Trim()+"\n"+
        String.Join("\n",paths.Take(6).Select(p=>Path.GetFileName(p)))+(paths.Length>6?"\n…":"")))Run("assign",collection.Text.Trim());
    };
    Get<Button>("Auto").Click+=delegate{
      if(Confirm(T("将上方文件恢复为自动分组？","Reset these files to automatic grouping?")))Run("assign","");
    };
    Get<Button>("Forget").Click+=delegate{
      if(Confirm(T("仅清除此作品的自动记忆？保留手动译名。","Forget learned names for this title? Keep pinned names.")))Run("clear","");
    };
    Get<Button>("Pin").Click+=delegate{Run("pin","");};
    Get<Button>("Unpin").Click+=delegate{Run("unpin","");};
    word.TextChanged+=delegate{Enable();};form.TextChanged+=delegate{Enable();};
    names.SelectionChanged+=delegate{
      var item=names.SelectedItem as ListBoxItem;
      if(item==null)return;
      var pair=(NamePair)item.Tag;word.Text=pair.word;form.Text=pair.form;
    };
    scope.SelectionChanged+=delegate{if(!busy&&scope.SelectedIndex>=0)Run("list","");};
  }
  void Message(string text,bool bad=false){
    var label=Get<TextBlock>("Status");label.Text=text;label.ToolTip=text;
    label.Foreground=bad?Brushes.Firebrick:new SolidColorBrush(Color.FromRgb(7,104,198));
  }
  void Enable(){
    Get<Button>("Pin").IsEnabled=scope.SelectedIndex>=0&&word.Text.Trim()!=""&&form.Text.Trim()!="";
    Get<Button>("Unpin").IsEnabled=names.Items.Cast<ListBoxItem>().Select(x=>(NamePair)x.Tag).Any(p=>p.pinned&&String.Equals(p.word,word.Text.Trim(),StringComparison.OrdinalIgnoreCase));
  }
  void Populate(Result r){
    scope.ItemsSource=r.groups;scope.SelectedItem=r.groups.FirstOrDefault(x=>x.key==r.active);
    collection.ItemsSource=r.collections;
    var current=scope.SelectedItem as Group;
    collection.Text=current!=null&&current.kind=="collection"?current.label:"";
    names.Items.Clear();word.Clear();form.Clear();
    foreach(var pair in r.names){
      var grid=new Grid{Margin=new Thickness(9,6,9,6)};
      grid.ColumnDefinitions.Add(new ColumnDefinition());grid.ColumnDefinitions.Add(new ColumnDefinition());
      grid.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
      var first=new TextBlock{Text=pair.word,TextTrimming=TextTrimming.CharacterEllipsis,ToolTip=pair.word};
      var second=new TextBlock{Text=pair.form,TextTrimming=TextTrimming.CharacterEllipsis,ToolTip=pair.form};
      var source=new TextBlock{Text=pair.pinned?T("已固定","Pinned"):T("自动学习","Learned"),FontSize=12,Foreground=pair.pinned?new SolidColorBrush(Color.FromRgb(7,104,198)):Brushes.SlateGray};
      Grid.SetColumn(second,1);Grid.SetColumn(source,2);
      grid.Children.Add(first);grid.Children.Add(second);grid.Children.Add(source);
      names.Items.Add(new ListBoxItem{Content=grid,Tag=pair,HorizontalContentAlignment=HorizontalAlignment.Stretch});
    }
    Get<TextBlock>("Placeholder").Visibility=names.Items.Count==0?Visibility.Visible:Visibility.Collapsed;
    Enable();
  }
  async void Run(string op,string label){
    if(busy)return;
    busy=true;Get<Grid>("Body").IsEnabled=false;
    Message(T("正在读取…","Loading…"));
    var active=scope.SelectedItem as Group;
    var json=new JavaScriptSerializer{MaxJsonLength=32*1024*1024};
    var req=json.Serialize(new {files=paths,target=target,op=op,key=active==null?"":active.key,word=word.Text,form=form.Text,label=label});
    try{
      var result=await Task.Run(delegate{
        var home=AppDomain.CurrentDomain.BaseDirectory;
        var info=new ProcessStartInfo(Path.Combine(home,@"python\python.exe"),"-B -X utf8 -u \""+Path.Combine(home,@"app\engine.py")+"\" --series"){
          UseShellExecute=false,WorkingDirectory=home,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
          StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
        info.EnvironmentVariables["SUBTALE_UI"]=Lang.Code;
        using(var p=Process.Start(info)){
          var output=p.StandardOutput.ReadToEndAsync();var err=p.StandardError.ReadToEndAsync();
          byte[] bytes=Encoding.UTF8.GetBytes(req);
          p.StandardInput.BaseStream.Write(bytes,0,bytes.Length);p.StandardInput.BaseStream.Close();
          if(!p.WaitForExit(30000)){p.Kill();throw new TimeoutException();}
          var data=json.Deserialize<Result>(output.Result);
          if(data==null)throw new IOException(err.Result);
          if(data.fatal!=null)throw new IOException(data.fatal);
          return data;
        }
      });
      Populate(result);
      Message(op=="list"?T("手动译名优先。关闭跨集记忆后仍会使用。","Pinned names apply even when series memory is off."):
        T("已保存。下次翻译时生效，已有字幕保持不变。","Saved for future translations. Existing subtitles are unchanged."));
    }catch(Exception ex){Message(ex.GetBaseException().Message,true);}
    finally{busy=false;Get<Grid>("Body").IsEnabled=true;}
  }
}
