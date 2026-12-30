"""Local per-work glossary. Automatic identities use hashes. User-defined labels and names are stored locally."""
from contextlib import closing
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
import hashlib
import accuracy
import breaks
import json
import re
import sqlite3
import unicodedata
from i18n import ui,localized

LANG = re.compile(r"\.(?:en|zh|ja|ko|de|fr|es|it|pt|ru|ar|nl|pl|tr|vi|th|id|hi|uk|sv|el|he|eng|chi|chs|cht|zho|jpn|kor|spa|fra|deu|rus)(?:-[a-z]{2}|-Hans|-Hant)?$",re.I)
SEP = r"[\s._–—\-\[\]()【】#]*"
EP = re.compile(r"(?<![a-z0-9])(?:s(?:eason)?"+SEP+r"(\d{1,2})"+SEP+r")?e(?:p(?:isode)?)?"+SEP+r"(\d{1,3})(?!\d)",re.I)
CN = re.compile(r"(?:第([零一二三四五六七八九十两\d]+)季)?第([零一二三四五六七八九十两\d]+)[集话回]")
TRAILER = re.compile(r"(?:[\s_.-]+#?|#)(\d{1,3})$")
TERM = re.compile(r"([A-Za-z][A-Za-z'’\-]*(?: [A-Za-z][A-Za-z'’\-]*){0,3})\s*(?:=|→|:|：)\s*([\u3400-\u9fff·]{2,20})")
CJK = re.compile(r"[\u3400-\u9fff]")
META = re.compile(r'[{}｛｝]|-->|<[/]?think|\[\s*[{"]|\]\s*\]|"\s*\]\s*(?:[,，]|$)'
                  r'|(?:^|\n|["”]\s*[,，])\s*["“]\d+["”]\s*[:：]\s*["“]|\x60{3}'
                  r'|(?:^|[（(【\n])\s*(?:译者注|注\s*[:：]|修正后|最终正确格式)|实际输出应为|think_never_used', re.I)
SAFE_END = re.compile(r'[”"]?[}｝][\s"”,，\[\]{}｛｝（）()]*(?:[（(]?注[:：].*)?$')
STYLE = re.compile(r"\{\\[a-z][^{}\r\n]*\}",re.I)
EN_META = re.compile(r"^\s*[\[(]?\s*(?:(?:translator['’]?s? note|translation|corrected output|here is the translation|translated text)\s*[:：]|(?:as an AI[ ,]|I (?:cannot|can't) translate this (?:content|text)))",re.I)

@dataclass(frozen=True)
class Series:
    key: str
    index: int
    target: str='zh'
    label: str=field(default='',compare=False)
    kind: str=field(default='series',compare=False)

def numeral(s):
    if s is None: return 1
    if s.isdigit(): return int(s)
    def digit(v):
        return '零一二三四五六七八九'.find(v.replace('两','二')) if len(v)==1 else 0
    left,sep,right=s.partition('十')
    return ((digit(left) or 1)*10+digit(right)) if sep else digit(s)

def episode(source,target='zh',folder=None):
    stem=unicodedata.normalize("NFKC",source.stem)
    if source.suffix.lower() in ('.srt','.ass','.vtt'): stem=LANG.sub('',stem)
    m=EP.search(stem) or CN.search(stem)
    if m:
        season,number=map(numeral,m.groups())
    else:
        m=TRAILER.search(stem)
        if not m or len(m[1])==3 and not m[1].startswith('0'): return None
        season,number=1,int(m[1])
    name=re.sub(r'[\W_]+',' ',stem[:m.start()].casefold()).strip()
    if number<=0 or len(name)<2 or not any(c.isalpha() for c in name): return None
    folder=str(folder if folder is not None else source.parent.resolve()).casefold()
    scope=folder+'\0'+name+('' if target=='zh' else '\0'+target)
    return Series(hashlib.sha256(scope.encode()).hexdigest(),season*1000+number,target,stem[:m.start()].rstrip(' .-_#'))

def ordered(files):
    result=list(files)
    groups=defaultdict(list)
    for pos,source in enumerate(result):
        item=episode(source)
        if item: groups[item.key].append((pos,item.index,source))
    for rows in groups.values():
        for old,new in zip(rows,sorted(rows,key=lambda r:r[1])):
            result[old[0]]=new[2]
    return result

def mentions(text,name):
    return re.search(r"(?<![a-zA-Z])"+re.escape(name)+r"(?![a-zA-Z])",text,re.I) is not None

def confirmed_terms(src,out,profile,target='zh'):
    if target in ('ja','ko','zh-Hant'):
        pairs={}
        for row in profile.get('terms','').splitlines():
            word,sep,form=row.partition('=')
            word,form=word.strip(),form.strip()
            if sep and 2<=len(word)<=32 and 1<=len(form)<=32 and not META.search(row) and any(mentions(a,word) and form in b for a,b in zip(src,out)):
                pairs[word]=form
            if len(pairs)>=32:break
        return pairs
    if target=='en':
        matches=defaultdict(set)
        for left,right in zip(src,out):
            call=re.match(r"^\s*([\u3400-\u9fff]{2,3})[，,]",left)
            answer=re.match(r"^\s*([A-Z][a-z]+ [A-Z][a-z]+),",right)
            # Restrict the fallback to a direct address with a matching romanized family name.
            if call and answer and answer[1].split()[0] in SURNAMES.get(call[1][0],()):
                matches[call[1]].add(answer[1])
        for line in profile.get('terms','').splitlines():
            m=re.fullmatch(r"\s*([\u3400-\u9fff·ぁ-ヿ가-힣]{2,16})\s*[=→]\s*([A-Z][A-Za-z'’-]*(?: [A-Z][A-Za-z'’-]*){0,3})\s*",line)
            if not m or m[2] in ('The','You','Yes','We','Okay','Thank You','No'):continue
            if any(m[1] in a and mentions(b,m[2]) for a,b in zip(src,out)):matches[m[1]].add(m[2])
        return dict(list((k,next(iter(v))) for k,v in matches.items() if len(v)==1)[:32])
    result={}
    calls=defaultdict(set)
    common=set("Okay Look Wait Stop Help Come Thanks Right Sorry Ready Good Really Please Breathe Great Sure Fine Well Hey Hello Damn God Oh Yes Yeah Nope Wow And You This She His Listen Why Now Dad Mom Mother Father Honey Dear Maybe Still Alright No Here Nice See Bye Captain Chief Run Hi Gosh Yeah Man Goodnight Hey First".lower().split())
    for line,target in zip(src,out):
        vocative=re.match(r"^\s*([A-Z][a-z]{2,16})\s*(?:,|[.!?]*$)",line)
        translated=re.match(r"^\s*([\u3400-\u9fff·]{2,6})(?:[，,]|[。？！]*$)",target)
        if vocative and translated and vocative[1].lower() not in common:
            calls[vocative[1]].add(translated[1])
    candidates=profile.get('terms','')
    for match in TERM.finditer(candidates):
        word,zh=match.groups()
        if len(word)<3 or (not word[0].isupper() and ' ' not in word): continue
        if word.lower() in {'the','yes','you','hello','that','what','okay','come','here','where','look','hey','now','well','they','there','his','this','thank','thanks','all','please','she','and'}: continue
        if any(mentions(a,word) and zh in b for a,b in zip(src,out)):
            result[word]=zh
        if len(result)>=32: break
    for name,forms in accuracy.titled_names(src,out).items():calls[name].update(forms)
    for name,forms in calls.items():
        if len(forms)==1 and name not in result:
            result[name]=next(iter(forms))
        if len(forms)>1:
            result.pop(name,None)
        if len(result)>=32:break
    return result

SURNAMES={c:(name,) for c,name in zip('王李张刘陈杨黄赵吴周徐孙马朱胡郭何林高罗郑梁谢宋唐韩冯曹许邓萧肖曾田董潘袁于蒋蔡余杜叶程苏魏',
          'Wang Li Zhang Liu Chen Yang Huang Zhao Wu Zhou Xu Sun Ma Zhu Hu Guo He Lin Gao Luo Zheng Liang Xie Song Tang Han Feng Cao Xu Deng Xiao Xiao Zeng Tian Dong Pan Yuan Yu Jiang Cai Yu Du Ye Cheng Su Wei'.split())}

class Memory:
    def __init__(self,folder):
        folder.mkdir(parents=True,exist_ok=True)
        self.path=folder/'series.sqlite3'
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS episodes (k TEXT,n INTEGER,terms TEXT,scene TEXT,PRIMARY KEY(k,n))')
            db.execute('CREATE TABLE IF NOT EXISTS memberships (file_id TEXT PRIMARY KEY, label TEXT NOT NULL, seq INTEGER NOT NULL, UNIQUE(label,seq))')
            db.execute('CREATE TABLE IF NOT EXISTS pins (k TEXT, word TEXT COLLATE NOCASE, form TEXT NOT NULL, PRIMARY KEY(k,word))')
            self.links={f:(label,seq) for f,label,seq in db.execute('SELECT file_id,label,seq FROM memberships')}

    @staticmethod
    def ident(path):
        return hashlib.sha256(str(Path(path).resolve()).casefold().encode()).hexdigest()

    @staticmethod
    def safe(value):
        if not isinstance(value,str) or not 1<=len(value.strip())<=64 or re.search(r'[\x00-\x1f<>={}|\u2028\u2029]',value) or META.search(value):
            raise ValueError(ui('请填写 1 至 64 个字符的单行名称，不含控制符或标记。','Use one line of 1–64 characters without markup.'))
        return value.strip()

    def resolve(self,path,target,folder=None):
        path=Path(path)
        uid=(self.ident(path) if folder is None else
             hashlib.sha256(str(folder/path.name).casefold().encode()).hexdigest())
        if uid in self.links:
            label,seq=self.links[uid]
            key=hashlib.sha256(('collection\0'+label+'\0'+target).encode()).hexdigest()
            return Series(key,seq,target,label,'collection')
        return episode(path,target,folder) or Series('single-'+target+'-'+uid,1,target,path.stem,'single')

    def ordered(self,files,target):
        result=list(files)
        groups=defaultdict(list)
        folders={}
        for pos,path in enumerate(files):
            path=Path(path)
            if path.parent not in folders:folders[path.parent]=path.parent.resolve()
            item=self.resolve(path,target,folders[path.parent])
            if item.kind=='single':continue
            groups[item.key].append((pos,item.index,path))
        for rows in groups.values():
            for old,new in zip(rows,sorted(rows,key=lambda row:row[1])):result[old[0]]=new[2]
        return result

    def assign(self,files,label):
        if label:label=self.safe(unicodedata.normalize('NFKC',label))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if label:
                existing=db.execute('SELECT label FROM memberships WHERE label=? COLLATE NOCASE LIMIT 1',(label,)).fetchone()
                if existing:label=existing[0]
                seq=db.execute('SELECT COALESCE(MAX(seq),0) FROM memberships WHERE label=?',(label,)).fetchone()[0]
            for path in files:
                uid=self.ident(path)
                if not label:
                    db.execute('DELETE FROM memberships WHERE file_id=?',(uid,))
                else:
                    if db.execute('SELECT 1 FROM memberships WHERE file_id=? AND label=?',(uid,label)).fetchone():continue
                    seq+=1
                    db.execute('INSERT OR REPLACE INTO memberships VALUES(?,?,?)',(uid,label,seq))
            self.links={f:(name,i) for f,name,i in db.execute('SELECT file_id,label,seq FROM memberships')}

    def pin(self,series,word,form):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('INSERT OR REPLACE INTO pins VALUES(?,?,?)',(series.key,self.safe(word),self.safe(form)))

    def unpin(self,series,word):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM pins WHERE k=? AND word=?',(series.key,self.safe(word)))

    def vocabulary(self,series):
        with closing(sqlite3.connect(self.path)) as db:
            fixed=dict(db.execute('SELECT word,form FROM pins WHERE k=? ORDER BY word',(series.key,)))
            learned={}
            for mapping, in db.execute('SELECT terms FROM episodes WHERE k=? ORDER BY n DESC LIMIT 100',(series.key,)):
                for word,form in json.loads(mapping).items():learned.setdefault(word,form)
        return fixed,learned

    def edit(self,req):
        files=[Path(x) for x in req['files']]
        target=req['target']
        if target not in ('zh','en','ja','ko','zh-Hant'):raise ValueError('Invalid target')
        op=req.get('op','list')
        if op=='assign':self.assign(files,req.get('label',''))
        groups={}
        for f in files:
            scope=self.resolve(f,target)
            row=groups.setdefault(scope.key,dict(key=scope.key,kind=scope.kind,label=scope.label,count=0,folder=f.parent.name,first=f.name,scope=scope))
            row['count']+=1
        active=req.get('key') or next(iter(groups),'')
        if op=='assign' and files:active=self.resolve(files[0],target).key
        result=[]
        if active in groups:
            scope=groups[active]['scope']
            if op=='pin':self.pin(scope,req['word'],req['form'])
            if op=='unpin':self.unpin(scope,req['word'])
            if op=='clear':self.clear(scope)
            fixed,learned=self.vocabulary(scope)
            seen={w.casefold() for w in fixed}
            result=[dict(word=w,form=v,pinned=True) for w,v in fixed.items()]
            result.extend(dict(word=w,form=v,pinned=False) for w,v in learned.items() if w.casefold() not in seen)
        elif op not in ('list','assign'):raise ValueError('Invalid selection')
        for group in groups.values():group.pop('scope')
        return dict(groups=list(groups.values()),active=active,names=result,collections=sorted({name for name,_ in self.links.values()}))

    def commit(self,series,src,out,profile):
        if series is None: return 0
        terms=confirmed_terms(src,out,profile,series.target)
        scene=profile.get('scene','').strip()[:200]
        if META.search(scene) or not any(zh in scene or mentions(scene,w) for w,zh in terms.items()):
            scene=''
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('INSERT OR REPLACE INTO episodes VALUES(?,?,?,?)',
                       (series.key,series.index,json.dumps(terms,ensure_ascii=False),scene))
        return len(terms)

    def guide(self,series,src,remember=True):
        if series is None:return {}
        text='\n'.join(src)
        terms={}
        scenes=[]
        with closing(sqlite3.connect(self.path)) as db:
            pins={w:v for w,v in db.execute('SELECT word,form FROM pins WHERE k=?',(series.key,)) if mentions(text,w)}
            fixed={w.casefold() for w in pins}
            for mapping,scene in db.execute('SELECT terms,scene FROM episodes WHERE k=? AND n<? ORDER BY n DESC LIMIT 20',(series.key,series.index)) if remember else ():
                for word,zh in json.loads(mapping).items():
                    if word.casefold() not in fixed and word not in terms and mentions(text,word):
                        terms[word]=zh
                        if scene and len(scenes)<2 and scene not in scenes and (zh in scene or mentions(scene,word)):
                            scenes.append(scene)
                if len(terms)>=28: break
        if pins:return {'terms':{**terms,**pins},'pinned':pins,'previous_episodes':scenes}
        return {'terms':terms,'previous_episodes':scenes} if terms else {}

    def clear(self,series=None):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('PRAGMA secure_delete=ON')
            if series is None:db.execute('DELETE FROM episodes')
            else:db.execute('DELETE FROM episodes WHERE k=?',(series.key,))

@dataclass
class Review:
    fixed:list=field(default_factory=list)
    warnings:list=field(default_factory=list)
    notes:dict=field(default_factory=dict)

def reads_too_fast(text,duration,tracks=()):
    parts=re.sub(r'<[^>]+>|[^\S\n]','',STYLE.sub('',text)).splitlines()
    if len(tracks)<2 and len({bool(breaks.CJK.search(s)) for s in parts})==1:
        parts=[''.join(parts)]
    return any(len(s)>=8 and len(s)*1000>duration*(12 if breaks.CJK.search(s) else 21) for s in parts)

def timing_issues(entries,target=None):
    warnings=[]
    previous=0
    for number,timing,text in entries:
        stamps=re.findall(r'(\d+):(\d\d):(\d\d),(\d{3})',timing)[:2]
        start,end=[((int(h)*60+int(m))*60+int(s))*1000+int(ms) for h,m,s,ms in stamps]
        def mark(issue):
            warnings.append(ui('第 {0} 条{1}','Cue {0} · {1}').format(number,localized(issue)))
        if start<previous:mark('与前一条重叠或时间倒退')
        if end<=start:mark('结束时间异常')
        elif end-start<300:mark('显示时间过短')
        elif target and reads_too_fast(text,end-start):mark('读速偏快')
        previous=end
    return warnings

SPILL='疑似混入其他条目的台词'
SUBJECT='原文是第三人称动作，请核对主语，避免误译为第一人称'
TONE='原文有强烈粗口，请保留粗口和语气强度'

def oversized_fragment(original,output,target):
    raw=re.sub(r'<[^>]+>', '',STYLE.sub('',original))
    text=re.sub(r'<[^>]+>', '',STYLE.sub('',output))
    if target=='en':
        letters=sum(c.isalnum() for c in raw)
        words=re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?",text)
        return 0<letters<=5 and len(words)>max(5,letters*2+1)
    words=re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?",raw)
    return (not re.search(r'[^\W\d_a-zA-Z]',raw) and 0<len(words)<=2 and
            len(CJK.findall(text))>max(12,len(words)*7,len(''.join(words))+6))

def borrowed(i,line,source,entries,target):
    if not source:return False
    def tokens(s):
        return re.findall(r"[a-z]+",s.lower()) if target=='en' else CJK.findall(s)
    def extent(s):
        return sum(c.isalnum() for c in s)
    words=tokens(line)
    limit=7 if target=='en' else 11
    if len(words)<limit:return False
    a=source[i][2]
    for j in range(max(0,i-6),min(len(entries),i+7)):
        if j==i:continue
        b=source[j][2]
        # Avoid penalizing repeated lines or genuine repetitions of the same source fragment.
        if extent(a)*1.7>=extent(b) or a.strip().casefold() in b.casefold():continue
        other=tokens(entries[j][2])
        if len(other)<limit:continue
        same=SequenceMatcher(None,words,other,autojunk=False).find_longest_match().size
        if same>=limit and same>=.65*len(words):return True
    return False

SHOT='原文只说开枪击中，未说明死亡，请保留原意'
ENDING='上下文讨论个人前途或生活，原文未说比赛结束，请保留短句的指代'

# Retry prompts are instructions for the translator. History describes the issue.
def review_reason(issue):
    if issue==SUBJECT:return ui('人称可能有误','Possible pronoun error')
    if issue==SHOT:return ui('原文只说中枪，译文写成了身亡','The translation says someone died. The source only mentions a shooting.')
    if issue==TONE:return ui('译文的语气比原文弱','The translation may soften the original wording')
    if issue==ENDING:return ui('“结束”可能与比赛无关','The line may refer to something other than a game')
    if issue.startswith('前集专名 '):return ui('译名与前几集不一致','Name differs from earlier episodes')
    return localized(issue)

def problem(i,line,source,prior,terms,target='zh'):
    plain=STYLE.sub('',line).strip()
    if not plain or META.search(plain) or EN_META.search(plain): return '正文混入结构标记或说明'
    if target=='en' and re.search(r'[\u3400-\u9fff\u3040-\u30ff가-힣]',plain):return '疑似未翻译的外语对白'
    if not source:return ''
    original=source[i][2]
    if oversized_fragment(original,plain,target):return SPILL
    risk=accuracy.fact_risk(original,plain,target)
    if risk:return risk
    if target=='en':
        if any(c.isalpha() for c in original) and not re.search('[A-Za-z]',plain):return '疑似漏译'
        if len(plain)>max(85,6*len(original)+25):return '译文异常长'
        compact=lambda s:re.sub('[^a-z0-9]','',s.lower())
        for j in range(max(0,i-3),i):
            if len(compact(plain))>=16 and compact(plain)==compact(prior[j][2]) and original.strip()!=source[j][2].strip():
                return '不同台词疑似串行重复'
        for word,name in terms.items():
            if mentions(original,word) and not mentions(plain,name):return f'前集专名 {word} 译作 {name}，核对当前语境'
        return ''
    if target in ('ja','ko'):
        letters=r'[\u3040-\u30ff\u3400-\u9fff]' if target=='ja' else r'[가-힣]'
        if (sum(c.isalpha() for c in original)>3 and not re.search(letters,plain)
              or (plain==original.strip() and CJK.search(plain) and len(plain)>5 and not re.search(r'[ぁ-ヿ가-힣]',plain))):
            return '疑似漏译'
        if len(plain)>max(64,len(original)*3+16):return '译文异常长'
        for word,form in terms.items():
            if mentions(original,word) and form not in plain:return f'前集专名 {word} 译作 {form}，核对当前语境'
        return ''
    # Only flag narrow English -> Chinese patterns. Never insert a swearword or
    # rewrite a cause of death by substitution. The repair pass consults context.
    if (re.match(r"^\s*(?:he|she|they)\s+(?:shot|hit|punched|kicked|stabbed|attacked|killed|arrested|robbed|stole|broke|ran|left|drove|bought|sold|opened|closed)\b",original,re.I)
        and re.match(r'^我(?:们|們)?(?:开枪|開槍|扣动|扣動|打|捅|踢|刺|杀|殺|袭击|襲擊|抢|搶|偷|逮捕|跑|离开|離開|驾车|駕車|开车|開車|买|買|卖|賣|打开|打開|关闭|關閉)',plain)):
        return SUBJECT
    if (re.search(r"\bshot\s+(?:him|her|them|me|someone|somebody|a\s+\w+|(?:\d+|two|three|four|five)\s+\w+)\b",original,re.I)
        and not re.search(r"\b(?:kill\w*|dead|fatal\w*|death\w*|die[ds]?|murder\w*|execut\w*)\b",original,re.I)
        and re.search(r"打死|射杀|射殺|枪杀|槍殺|杀死|殺死|击毙|擊斃",plain)):
        return SHOT
    if (re.search(r"\b(?:get the fuck (?:out|off|away|back)|don['’]t fucking \w+|shut the fuck up)\b",original,re.I)
        and not re.search(r'他[妈媽]|你[妈媽]|[妈媽]的|[操肏艹]|[混王]八|混[蛋账帳]|[狗屁臭]|[該该]死|[他你]娘|[幹干]你|老子|[滾滚]蛋',plain)):
        return TONE
    if '比赛' in plain and re.fullmatch(r"\s*(?:it['’]s|it is|this is|that['’]s|it was) (?:all )?over[.!?… ]*",original,re.I):
        nearby=' '.join(t[2] for t in source[max(0,i-2):i+4])
        if re.search(r'\b(career|scholarship|relationship|marriage|dream|job)\b',nearby,re.I) and not re.search(r'\b(match|game|race|score|final whistle)\b',nearby,re.I):
            return ENDING
    if any(c.isalnum() for c in original) and not any(c.isalnum() for c in plain):return '台词只剩标点'
    if not CJK.search(plain) and len(re.findall(r'[a-zA-Z]+',original))>=3 and re.search('[a-zA-Z]',plain):
        return '疑似漏译'
    if (len(re.findall(r'[\u3040-\u30ff가-힣А-Яа-яก-๙\u0600-\u06ff]',plain))>=3 and
        (not CJK.search(plain) or original.strip()==plain)):return '疑似未翻译的外语对白'
    if len(plain)>max(44,len(original)*1.5+12):return '译文异常长'
    compact=lambda t: ''.join(CJK.findall(t))
    key=compact(plain)
    if len(key)>=6:
        for j in range(max(0,i-3),i):
            if key==compact(prior[j][2]) and original.strip().casefold()!=source[j][2].strip().casefold():
                return '不同台词疑似串行重复'
    for word,zh in terms.items():
        if mentions(original,word) and zh not in line:
            return f'前集专名 {word} 译作 {zh}，核对当前语境'
    return ''

def repair(entries,source,fix,terms=None,target='zh'):
    if source is not None and ([r[:2] for r in source]!=[r[:2] for r in entries]):
        raise ValueError('原文和译文的编号或时间轴不匹配')
    report=Review()
    result=[]
    for i,(number,timing,line) in enumerate(entries):
        issue=problem(i,line,source,result,terms or {},target)
        if not issue and borrowed(i,line,source,entries,target):issue=SPILL
        if issue:
            candidate=''
            if source and fix:
                try:
                    candidate=fix(i,issue).strip()
                except (ValueError,RuntimeError,OSError,KeyError,IndexError,TypeError):
                    pass
            if not candidate and issue.startswith('正文'):
                candidate=SAFE_END.sub('',line).strip()
                if candidate.endswith('“') or line.count('“')>candidate.count('”'):
                    candidate=''
            if candidate and not problem(i,candidate,source,result,terms or {},target) and not borrowed(i,candidate,source,entries,target):
                line=candidate
                report.fixed.append(int(number))
            else:
                label=review_reason(issue)
                report.notes[str(number)]=label
                report.warnings.append(ui('第 {0} 条{1}','Cue {0} · {1}').format(number,label))
        result.append((number,timing,line))
    report.warnings.extend(timing_issues(result,target))
    return result,report
