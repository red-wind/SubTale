"""In-memory review of a selected group of SRT files. JSON lines over a private pipe."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from types import SimpleNamespace

import engine as e
import story
from i18n import ui, localized

MEDIA=set('.mkv .mp4 .avi .mov .m4v .mpg .mpeg .ts .m2ts .webm .flv .wmv .mp3 .aac .m4a .flac .wav .ogg .opus .mka'.split())
SUFFIX=re.compile(r'\.(?:orig|zh(?:-Hant)?|en|ja|ko)(?:\+(?:orig|zh(?:-Hant)?|en|ja|ko)){1,2}$',re.I)
TAG=re.compile(r'(<[^>\n]*>|\{\\[^{}\n]+\})')
PAGE=250

def base(path):
    stem=re.sub(r'\.(?:reviewed(?:\.\d+)?|fixed|修复|修復)$','',path.stem,flags=re.I)
    return story.LANG.sub('',SUFFIX.sub('',stem)).removesuffix('.中文') or stem

def media_index(folder):
    files={}
    for f in folder.iterdir():
        if f.suffix.lower() in MEDIA and f.is_file():
            files.setdefault(f.stem.casefold(),[]).append(f)
    return files

def pair(srt,index=None):
    """An ambiguous neighbouring file is never chosen for the user."""
    names={srt.stem.casefold(),base(srt).casefold()}
    if index is None:index=media_index(srt.parent)
    candidates=[f for name in names for f in index.get(name,[])]
    return candidates[0] if len(candidates)==1 else None

def substitute(text,old,new):
    if not old:return text
    # A literal name in dialogue, never a regex, a tag attribute or part of another Latin name.
    left=r'(?<![^\W_])' if old[0].isascii() and old[0].isalnum() else ''
    right=r'(?![^\W_])' if old[-1].isascii() and old[-1].isalnum() else ''
    parts=TAG.split(text)
    pattern=re.compile(left+re.escape(old)+right,re.I)
    for i in range(0,len(parts),2):
        parts[i]=pattern.sub(lambda _:new,parts[i])
    return ''.join(parts)

def ms(value):
    m=re.fullmatch(r'(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})',value.strip())
    if not m:raise ValueError(ui('时间示例 00:01:23,450','Use 00:01:23,450 for time.'))
    h,n,s,t=map(int,m.groups())
    return ((h*60+n)*60+s)*1000+t

def check_span(start,end):
    a,b=ms(start),ms(end)
    if a>=b:raise ValueError(localized('结束时间异常'))
    return a,b

def extract(movie,wav,start,end,track):
    if not movie or not movie.is_file():raise ValueError(ui('请先选择对应的音视频。','Choose the matching media file first.'))
    if end-start>30000:raise ValueError(ui('请选择 30 秒以内的片段。','Choose a clip of at most 30 seconds.'))
    try:
        e.run([e.ffmpeg(),'-nostdin','-hide_banner','-loglevel','error','-ss',f'{start/1000:.3f}',
               '-i',movie,'-t',f'{(end-start)/1000:.3f}','-map',e.audio_map(track),
               '-af','aresample=async=1:first_pts=0','-ac','1','-ar','16000','-c:a','pcm_s16le',wav],wav.with_suffix('.log'))
    except RuntimeError as ex:
        raise ValueError(ui('无法读取片段，请检查音轨和时间。','Cannot read clip. Check the audio track and times.')) from ex
    if not wav.exists() or wav.stat().st_size<100:raise ValueError(localized('未检测到对白'))

def local():
    prefs=e.hub.settings(e.DATA)
    hw=e.hub.hardware()
    e.hub.plan(prefs,hw)
    return SimpleNamespace(prefs=prefs,hw=hw,smart=True,local_clip=True,log=lambda *a,**kw:None)

def listen(wav):
    progress=local()
    e.recognize_batch([wav],wav.parent,progress.prefs['language'],lambda _:None,progress)
    output=wav.with_suffix('.srt')
    if not output.is_file() or not output.read_bytes().strip():raise ValueError(localized('未检测到对白'))
    return ' '.join(x[2] for x in e.read_srt(output)),wav.with_suffix('.lang').read_text(encoding='ascii').strip()

def translate(text,target,context):
    progress=local()
    lang=e.hub.detect_language(Path('clip.srt'),[('1','',text)],progress.prefs['language'])
    available={k for k,m in e.hub.inventory(progress.prefs).items() if m['kind']=='translation' and e.hub.ready(e.ROOT,m,progress.prefs)}
    key=e.hub.route(progress.hw,progress.prefs,lang,available,target)
    with e.batch_workspace() as work,e.translator(work,progress,key) as url:
        candidate=e.translate_batch(url,[text],context,retry=True,target=target)[0]
        e.check_dialogues([('1','',candidate)],target)
        return candidate

def aliases(mem,scope):
    """Use attested episode variants. A pinned spelling takes precedence over the most frequent."""
    if not mem:return []
    with closing(sqlite3.connect(mem.path)) as db:
        pins={a.casefold():(a,b) for a,b in db.execute('SELECT word,form FROM pins WHERE k=?',(scope.key,))}
        counts={}
        for entry, in db.execute('SELECT terms FROM episodes WHERE k=? ORDER BY n DESC',(scope.key,)):
            for word,form in json.loads(entry).items():
                name,forms=counts.setdefault(word.casefold(),(word,{}))
                forms[form]=forms.get(form,0)+1
    result=[]
    for key,(word,forms) in counts.items():
        preferred=pins[key][1] if key in pins else max(forms,key=forms.get)
        for old in forms:
            if preferred!=old:
                result.append(dict(word=word,old=old,new=preferred,pinned=key in pins))
    return result

@dataclass
class Document:
    source:Path
    path:Path
    scope:object
    media:Path|None
    digest:bytes=b''
    cues:list=field(default_factory=list)
    original:list=field(default_factory=list)
    notes:dict=field(default_factory=dict)
    tracks:tuple=()

    def source_line(self,pos):
        if self.original:return self.original[pos][2]
        parts=self.cues[pos].initial[2].splitlines()
        if 'orig' in self.tracks and len(self.tracks)==len(parts):
            return parts[self.tracks.index('orig')]
        return ''

    def replace_name(self,text,old,new):
        if not self.tracks:return substitute(text,old,new)
        # A combined subtitle may omit a duplicated language or contain a wrapped line.
        # Do not assume its layout when it no longer has one line per declared track.
        parts=text.splitlines()
        if len(parts)!=len(self.tracks) or self.scope.target not in self.tracks:return text
        i=self.tracks.index(self.scope.target)
        parts[i]=substitute(parts[i],old,new)
        return '\n'.join(parts)

@dataclass
class Cue:
    doc:Document
    pos:int
    key:int
    initial:tuple
    current:tuple
    reason:str=''

    def value(self,text,start,end):
        text=text.replace('\r\n','\n').strip()
        if '\r' in text or any(ord(c)<32 and c not in '\n\t' for c in text):
            raise ValueError(localized('模型返回了无效的字幕正文'))
        e.validate_dialogue(text)
        a,b=check_span(start,end)
        n,time,_=self.current
        suffix=time.split(' --> ')[1].partition(' ')[2]
        updated=start.strip()+' --> '+end.strip()+(' '+suffix if suffix else '')
        if updated!=time:
            rows=self.doc.cues
            if ((self.pos and ms(rows[self.pos-1].current[1].split()[2])>a) or
                (self.pos+1<len(rows) and ms(rows[self.pos+1].current[1].split()[0])<b)):
                raise ValueError(ui('时间与相邻字幕重叠。','These times overlap an adjacent cue.'))
        return (n,updated,text)

    def preview(self,old,new,wrap=False):
        if self.current!=self.initial:return ''
        if wrap:
            if len(self.doc.tracks)>1:return ''
            candidate=e.breaks.review_wrap(self.current[2])
        elif old and new:candidate=self.doc.replace_name(self.current[2],old,new)
        else:return ''
        return candidate if candidate!=self.current[2] else ''

    def item(self,old,new,wrap=False):
        n,t,line=self.current
        a,_,b,*_=t.split()
        return dict(id=self.key,name=self.doc.path.name,path=str(self.doc.path),number=n,start=a,end=b,
                    before=self.initial[2],time=self.initial[1],text=line,draft=self.preview(old,new,wrap),
                    source=self.doc.source_line(self.pos),
                    note=self.reason,changed=self.current!=self.initial,media=str(self.doc.media or ''))

class Session:
    def __init__(self):
        self.groups=[]
        self.docs=[]
        self.media={}
        self.cache={}
        self.index={}
        self.changes={}
        self.saved={}
        self.history=[]
        self.group=0
        self.view='all'
        self.old=self.new=''
        self.page=0
        self.visible=set()
        self.playing=None

    def open(self,req):
        self.target=req['target']
        if self.target not in e.TARGET_NAMES:raise ValueError('Invalid language')
        self.track=req.get('track',1)
        self.auto_audio=bool(req.get('auto_audio'))
        e.audio_map(self.track)
        try:self.mem=story.Memory(e.DATA)
        except (OSError,sqlite3.Error):self.mem=None
        grouped={}
        seen=set()
        folders={}
        for item in req['files']:
            src=Path(item['path'])
            video=not e.subtitles.is_text(src)
            dest=Path(item['output']) if item.get('output') else src.with_suffix('.srt') if video else src
            if not e.subtitles.is_text(dest) or dest in seen:continue
            seen.add(dest)
            identity=src if video else src.with_name(base(src)+'.srt')
            if identity.parent not in folders:folders[identity.parent]=identity.parent.resolve()
            parent=folders[identity.parent]
            if self.mem:
                scope=self.mem.resolve(src,self.target,parent)
                if scope.kind!='collection' and identity!=src:scope=self.mem.resolve(identity,self.target,parent)
            else:
                scope=story.episode(identity,self.target,parent) or story.Series(str(src),1,self.target,src.stem,'single')
            tag=SUFFIX.search(re.sub(r'\.reviewed(?:\.\d+)?$','',dest.stem,flags=re.I))
            tracks=tuple(tag[0][1:].split('+')) if tag else tuple(item.get('tracks') or ())
            grouped.setdefault(scope.key,[]).append(Document(src,dest,scope,src if video else None,
                                                              notes=item.get("notes") or {},tracks=tracks))
        for docs in grouped.values():
            docs.sort(key=lambda d:d.scope.index)
            first=docs[0]
            self.groups.append(first.scope.label+'  ·  '+str(len(docs))+'  /  '+first.path.parent.name)
            self.docs.append(docs)
        if not self.groups:raise ValueError(ui('请先添加字幕文件。','Add subtitles first.'))

    def load(self,g):
        if g in self.cache:return self.cache[g]
        cues=[]
        issues=[]
        try:suggestions=aliases(self.mem,self.docs[g][0].scope)
        except (ValueError,sqlite3.Error,AttributeError):suggestions=[]
        used=set()
        for doc in self.docs[g]:
            try:
                raw=doc.path.read_bytes()
                rows=e.subtitles.parse(raw.decode('utf-8-sig'),doc.path.suffix.lower())
                doc.digest=hashlib.sha256(raw).digest()
            except (ValueError,OSError) as exc:
                issues.append(doc.path.name+' · '+localized(str(exc))[:135])
                continue
            if e.subtitles.is_text(doc.source) and doc.source!=doc.path:
                try:
                    other=e.read_srt(doc.source)
                    if [x[:2] for x in rows]==[x[:2] for x in other]:doc.original=other
                except (OSError,ValueError):pass
            if doc.media is None:
                folder=doc.path.parent
                if folder not in self.media:
                    try:self.media[folder]=media_index(folder)
                    except OSError:self.media[folder]={}
                doc.media=pair(doc.path,self.media[folder])
            prev=0
            for i,row in enumerate(rows):
                n,t,line=row
                a,b=check_span(t.split()[0],t.split()[2])
                notes=[doc.notes[n]] if n in doc.notes else []
                if a<prev:notes.append(localized('与前一条重叠或时间倒退'))
                prev=b
                if b-a<300:notes.append(localized('显示时间过短'))
                elif story.reads_too_fast(line,b-a,doc.tracks):notes.append(localized('读速偏快'))
                if any(e.breaks.width(TAG.sub('',s))>e.breaks.LINE_WIDTH for s in line.splitlines()):
                    notes.append(ui('行太长','Long line'))
                if i and rows[i-1][2]==line and len(line)>=8:notes.append(ui('相邻重复','Repeated line'))
                if story.META.search(story.STYLE.sub('',line)) or story.EN_META.search(line):
                    notes.append(localized('正文混入结构标记或说明'))
                if doc.original and '\n' not in line:
                    reason=story.problem(i,line,doc.original,rows,{},self.target)
                    if reason:notes.append(story.review_reason(reason))
                for j,entry in enumerate(suggestions):
                    if entry['old'].casefold() in line.casefold() and doc.replace_name(line,entry['old'],entry['new'])!=line:
                        notes.append(entry['old']+' → '+entry['new'])
                        used.add(j)
                key=len(self.index)
                obj=Cue(doc,i,key,row,row,' · '.join(dict.fromkeys(notes)))
                self.index[key]=obj
                doc.cues.append(obj)
                cues.append(obj)
        warning=('  (+%s)'%(len(issues)-1) if len(issues)>1 else '')
        self.cache[g]=(cues,[s for j,s in enumerate(suggestions) if j in used],issues[0]+warning if issues else '')
        return self.cache[g]

    def query(self):
        cues,suggestions,warning=self.load(self.group)
        if self.view=='wrap':cues=[c for c in cues if c.preview('','',True)]
        if self.view=='issues':cues=[c for c in cues if c.reason and c.initial==c.current]
        if self.view=='changed':cues=[c for c in cues if c.initial!=c.current]
        if self.old:cues=[c for c in cues if self.old.casefold() in c.current[2].casefold()
                          and c.doc.replace_name(c.current[2],self.old,'')!=c.current[2]]
        self.page=min(max(0,self.page),max(0,(len(cues)-1)//PAGE))
        subset=cues[self.page*PAGE:(self.page+1)*PAGE]
        self.visible={c.key for c in subset}
        return dict(group=self.group,rows=[c.item(self.old,self.new,self.view=='wrap') for c in subset],total=len(cues),
                    suggestions=suggestions,warning=warning,count=len(self.changes),page=self.page,
                    pages=max(1,(len(cues)+PAGE-1)//PAGE),undo=bool(self.history),dirty=self.changes!=self.saved,
                    affected=len({self.index[k].doc.path for k in self.changes}))

    def apply(self,changes,record=True):
        previous={}
        for key,value in changes.items():
            cue=self.index[key]
            if cue.current==value:continue
            previous[key]=cue.current
            cue.current=value
            if value==cue.initial:self.changes.pop(key,None)
            else:self.changes[key]=value
        if record and previous:self.history.append(previous)

    def export(self):
        # Preflight every changed input before publishing any copy, including network files.
        docs={self.index[k].doc.path:self.index[k].doc for k in self.changes
              if self.changes[k]!=self.saved.get(k)}
        for key in self.saved.keys()-self.changes.keys():
            doc=self.index[key].doc
            if any(c.current!=c.initial for c in doc.cues):docs[doc.path]=doc
        for path,doc in docs.items():
            if hashlib.sha256(path.read_bytes()).digest()!=doc.digest:
                raise ValueError(ui('字幕已被其他程序修改，请重新打开。','Subtitles changed on disk. Reopen them.')+' '+path.name)
        written=[]
        for path,doc in docs.items():
            rows=[c.current for c in doc.cues]
            for n in range(1,10001):
                dst=path.with_suffix('.reviewed'+('' if n==1 else '.'+str(n))+path.suffix)
                if dst.exists():continue
                try:e.save(dst,rows,False,template=path)
                except FileExistsError:continue
                written.append(str(dst))
                for c in doc.cues:
                    if c.key in self.changes:self.saved[c.key]=c.current
                    else:self.saved.pop(c.key,None)
                break
            else:raise FileExistsError(str(path))
        self.saved=dict(self.changes)
        return written

    def cue(self,key):
        if key not in self.visible:raise ValueError('Refresh the selection.')
        return self.index[key]

    def stop(self):
        if self.playing:
            import winsound
            winsound.PlaySound(None,0)
            self.playing.cleanup()
            self.playing=None

    def clip(self,req):
        cue=self.cue(req['id'])
        doc=cue.doc
        if req.get('media'):
            path=Path(req['media'])
            if path.suffix.lower() not in MEDIA or not path.is_file():raise ValueError('Invalid media')
            doc.media=path
        self.stop()
        if req['op']=='link':return dict(media=str(doc.media))
        start,end=check_span(req['start'],req['end'])
        track=self.track
        if self.auto_audio:
            try:
                from sources import inspect,audio_choice
                track=audio_choice(inspect(doc.media)[1],e.hub.settings(e.DATA).get('language','auto'))
            except (ImportError,AttributeError,RuntimeError,OSError,ValueError):
                pass
        if req['op']=='play':
            import winsound
            self.playing=tempfile.TemporaryDirectory(prefix='SubTale-play-')
            file=Path(self.playing.name)/'cue.wav'
            extract(doc.media,file,max(0,start-350),end+350,track)
            winsound.PlaySound(str(file),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
            return dict(media=str(doc.media))
        with e.batch_workspace() as work:
            wav=work/'clip.wav'
            extract(doc.media,wav,start,end,track)
            text,lang=listen(wav)
            return dict(heard=text,lang=lang,media=str(doc.media))

    def handle(self,req):
        op=req['op']
        extra={}
        if op=='open':
            self.open(req)
            extra['groups']=self.groups
        elif op=='query':
            self.group=req.get('group',self.group)
            self.page=req.get('page',0)
            self.view=req.get('view','all')
            self.old=req.get('old','').strip()
            self.new=req.get('new','').strip()
        elif op=='edit':
            cue=self.cue(req['id'])
            self.apply({cue.key:cue.value(req['text'],req['start'],req['end'])})
        elif op=='replace':
            if self.view!='wrap':
                story.Memory.safe(self.old)
                story.Memory.safe(self.new)
            changes={}
            for key in req['ids']:
                cue=self.cue(key)
                line=cue.preview(self.old,self.new,self.view=='wrap')
                if not line:continue
                a,_,b,*_=cue.current[1].split()
                changes[key]=cue.value(line,a,b)
            if not changes:raise ValueError(ui('请先预览并选择要修改的台词。','Preview and select the lines to change.'))
            self.apply(changes)
        elif op=='undo':
            if self.history:self.apply(self.history.pop(),False)
        elif op=='export':
            extra['written']=self.export()
        elif op in ('play','listen','link'):return self.clip(req)
        elif op=='stop':
            self.stop()
            return {}
        elif op=='translate':
            cue=self.cue(req['id'])
            text=req['text'].strip()
            e.validate_dialogue(text)
            if len(text)>1500:raise ValueError('Clip too long')
            nearby=cue.doc.original or [c.current for c in cue.doc.cues]
            i=cue.pos
            guide=self.mem.guide(cue.doc.scope,[text]) if self.mem else {}
            context={'previous':[x[2] for x in nearby[max(0,i-2):i]],'next':[x[2] for x in nearby[i+1:i+3]],'series':guide}
            return dict(translated=translate(text,self.target,context))
        else:raise ValueError('Invalid action')
        return dict(self.query(),**extra)

def main():
    session=Session()
    try:
        for line in sys.stdin:
            try:result=session.handle(json.loads(line))
            except Exception as exc:
                result={'fatal':localized(str(exc)[:350]) or type(exc).__name__}
            print(json.dumps(result,ensure_ascii=False),flush=True)
    finally:session.stop()

if __name__=='__main__':main()
