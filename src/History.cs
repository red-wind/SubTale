using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;

public sealed partial class SubTale {
    sealed class HistoryFile {
        public readonly FileInfo File;
        public string Date {get;private set;}
        public override string ToString(){return Date;}
        public HistoryFile(FileInfo file) {
            File=file;
            var match=Regex.Match(file.Name,@"(\d{8}-\d{6})(?:-\d+)?\.txt$");
            DateTime date;
            if(!DateTime.TryParseExact(match.Groups[1].Value,
                "yyyyMMdd-HHmmss",CultureInfo.InvariantCulture,DateTimeStyles.None,out date))date=file.LastWriteTime;
            Date=date.ToString("yyyy-MM-dd  HH:mm:ss");
        }
    }

    // Existing logs remain the source of truth, even after a display language change.
    // Only complete, anchored result lines end a file. A retried group is not a failure.
    public sealed class HistoryRow {
        static readonly Regex FileLine=new Regex(@"^\[\d+/\d+\] (.+)$");
        static readonly Regex Outcome=new Regex(@"^(?:(?<ok>完成|Done|完了|완료)|(?<skip>跳过|跳過|已略過|Skipped|スキップ|건너뜀)|失败|失敗|Failed|실패) · (?<detail>.*)$");
        static readonly Regex Warning=new Regex(@"^(?:第 (?<id>\d+) [条條]|(?:Cue|字幕|자막) (?<id>\d+) · )(?<note>.+)$");
        static readonly Regex ReviewEnd=new Regex(@"(?:，请复核|，請複查| · (?:Review|要確認|검토 필요))$");
        static readonly Regex Saved=new Regex(@"^(?:已保存|已儲存|Saved|保存しました|저장됨) (.+\.(?:srt|vtt|ass))(?: · .+)?$",RegexOptions.IgnoreCase);
        static readonly Regex Repairs=new Regex(@"^(?:已修复条目|已修復條目|Repaired cues|修復した字幕|복구한 자막) ([\d, ]+)$");

        public string Title {get;private set;}
        public string State {get;private set;}
        public string Color {get;private set;}
        public string Detail {get;private set;}
        public string Notes {get;private set;}
        public string Result {get;private set;}

        public static List<HistoryRow> Read(string log) {
            var rows=new List<HistoryRow>();
            HistoryRow current=null;
            var notes=new List<KeyValuePair<string,string>>();
            using(var reader=new StringReader(log)){
                string line;
                while((line=reader.ReadLine())!=null){
                    var header=FileLine.Match(line);
                    if(header.Success){
                        current=new HistoryRow{Title=header.Groups[1].Value,State=T("未完成","Incomplete"),
                            Color="#8A5300",Detail="",Notes="",Result="incomplete"};
                        rows.Add(current);
                        notes.Clear();
                        continue;
                    }
                    if(current==null)continue;
                    var result=Outcome.Match(line);
                    if(result.Success){
                        current.Complete(result,notes);
                        current=null;
                        continue;
                    }
                    var cue=Warning.Match(line);
                    if(cue.Success){
                        var reason=ReviewEnd.Replace(cue.Groups["note"].Value,"");
                        // Reports before 0.8.1 sometimes include instructions used to retry a translation.
                        if(reason.StartsWith("原文是第三人称动作"))reason="人称可能有误";
                        else if(reason.StartsWith("原文有强烈粗口"))reason="译文的语气比原文弱";
                        else if(reason.StartsWith("原文只说开枪击中"))reason="原文只说中枪，译文写成了身亡";
                        else if(reason.StartsWith("上下文讨论个人前途"))reason="“结束”可能与比赛无关";
                        else if(reason.StartsWith("前集专名 "))reason="译名与前几集不一致";
                        if(reason.StartsWith("拆分重试")||reason.StartsWith("拆分重試"))continue;
                        notes.Add(new KeyValuePair<string,string>(reason,cue.Groups["id"].Value));
                    }
                    var fixes=Repairs.Match(line);
                    if(fixes.Success)notes.Add(new KeyValuePair<string,string>("",fixes.Groups[1].Value));
                }
            }
            return rows;
        }
        void Complete(Match outcome,List<KeyValuePair<string,string>> notes){
            Detail=outcome.Groups["detail"].Value;
            if(outcome.Groups["ok"].Success){
                Result="ok";
                var saved=Saved.Match(Detail);
                if(saved.Success)Detail=saved.Groups[1].Value;
                bool review=notes.Any(pair=>pair.Key.Length>0);
                State=review?T("需查看","Review"):T("已保存","Saved");
                Color=review?"#9B5902":"#087459";
                Notes=String.Join("\n",notes.GroupBy(p=>p.Key).Select(g=>{
                    string ids=String.Join(Lang.Code.StartsWith("zh")?"、":", ",g.SelectMany(p=>p.Value.Split(',')).Select(id=>id.Trim()).Distinct());
                    return g.Key.Length==0?String.Format(T("已修正第 {0} 条","Corrected cues {0}"),ids):
                        String.Format(T("{0}　·　第 {1} 条","{0}  ·  Cues {1}"),g.Key,ids);
                }));
            }else if(outcome.Groups["skip"].Success){
                Result="skip";State=T("已跳过","Skipped");Color="#606778";
                if(Detail=="已存在同名输出")Detail="已有同名字幕";
                else if(Detail=="Output already exists")Detail="A subtitle file with this name already exists.";
            }else{
                Result="error";State=T("失败","Failed");Color="#BA3128";
                Detail=Detail.Replace("译文混入了 JSON 结构、模型注释或控制标记","译文里有多余的符号或说明")
                    .Replace("模型达到了输出上限","这段译文不完整");
            }
        }
    }

    void ShowHistoryFile(HistoryFile selection){
        var list=Get<ListBox>("HistoryRows");
        var toggle=Get<Button>("LogDetail");
        Document(selection.File.FullName);
        var rows=HistoryRow.Read(Get<TextBox>("DocumentText").Text);
        list.ItemsSource=rows;
        toggle.Visibility=Show(rows.Count!=0);
        if(rows.Count>0){
            var totals=new List<string>();
            foreach(var group in rows.GroupBy(r=>r.Result)){
                string label=group.Key=="ok"?T("完成","Done"):group.Key=="skip"?T("已跳过","Skipped"):
                    group.Key=="error"?T("失败","Failed"):T("未完成","Incomplete");
                totals.Add(label+" "+group.Count());
            }
            Label("HistoryTotals").Text=String.Join("      ",totals);
            list.ScrollIntoView(rows[0]);
        }
        ShowRaw(rows.Count==0);
    }
    void ShowRaw(bool raw){
        Get<Button>("LogDetail").Content=raw?T("返回记录","Back to results"):T("详细日志","View log");
        Get<Border>("HistoryPanel").Visibility=Get<ListBox>("HistoryRows").Visibility=Show(!raw);
        Get<TextBox>("DocumentText").Visibility=Show(raw);
        if(raw)Get<TextBox>("DocumentText").ScrollToHome();
    }
}
