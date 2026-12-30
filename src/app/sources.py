"""Media selection, text tracks, and conservative synchronization of existing captions."""
import re,math,statistics
from difflib import SequenceMatcher
from pathlib import Path
import subtitles as sub
import modelhub as hub
from i18n import ui

CODES={'eng':'en','jpn':'ja','kor':'ko','zho':'zh','chi':'zh','spa':'es','fre':'fr','fra':'fr','ger':'de','deu':'de','ita':'it','rus':'ru','por':'pt','ara':'ar','tha':'th','vie':'vi','hin':'hi','dut':'nl','nld':'nl','pol':'pl','tur':'tr'}
AVOID=re.compile('commentary|description|descriptive|director|解说|讲评|评论|口述|解説|コメンタリー|視覚障害|副音声',re.I)
SIGN=re.compile(r'forced|signs?\b|songs?\s+only|karaoke|特效|强制|标牌|招牌|仅外语|纯歌',re.I)
def audio_choice(streams,language):
    if not streams:return 1
    def rank(s):
        return (not bool(AVOID.search(s['title']) or s.get('comment')),language!='auto' and s['language']==language,
                bool(s.get('original')),s['default'],-s['number'])
    return max(streams,key=rank)['number']

def inspect(path):
    import av
    audio=[];subs=[]
    with av.open(str(path),options={'protocol_whitelist':'file,pipe','probesize':'5000000','analyzeduration':'5000000'}) as src:
        duration=float(src.duration or 0)/av.time_base
        for s in src.streams:
            if s.type not in ('audio','subtitle'):continue
            lang=s.metadata.get('language','und').lower().split('-')[0]
            flags=int(s.disposition)
            data=dict(index=s.index,language=CODES.get(lang,lang),title=s.metadata.get('title',''),
                      default=bool(flags&1),original=bool(flags&4),comment=bool(flags&(8|256)))
            if s.type=='audio':
                audio.append(dict(data,number=len(audio)+1))
            elif (not flags&64 and not data['comment'] and not AVOID.search(data['title']) and not SIGN.search(data['title']) and s.codec_context and
                  s.codec_context.name in ('subrip','srt','ass','ssa','webvtt','mov_text','text')):
                subs.append(data)
    return duration,audio,subs

def coverage(rows,duration):
    if not rows or not math.isfinite(duration) or duration<=0:return False
    total=duration*1000
    spans=[sub.times(r) for r in rows]
    if min(a for a,b in spans)<0 or max(b for a,b in spans)>total+2500:return False
    if any(a>=b for a,b in spans) or any(x[0]>y[0] for x,y in zip(spans,spans[1:])):return False
    if duration<30:return len(rows)>=2 and spans[-1][1]>=.48*total
    if len(rows)<max(4,duration/35) or spans[0][0]>.31*total or spans[-1][1]<.69*total:return False
    return len({min(5,int(a*6/total)) for a,b in spans})>=4

def select(movie,wav,engine,options,prefs,mode,progress):
    lang=prefs.get('language','auto')
    track=progress.audio_track
    if not (options.get('auto_audio') or options.get('use_tracks')):return track,None
    try:duration,audio,text=inspect(movie)
    except (ImportError,RuntimeError,ValueError,OSError,AttributeError):return track,None
    if options.get('auto_audio'):track=audio_choice(audio,lang)
    chosen=next((a for a in audio if a['number']==track),{})
    if not chosen:
        raise ValueError(ui('找不到音轨 {0}。请在设置里检查音轨编号。','Audio track {0} is missing. Check Settings.').format(track))
    if len(audio)>1:progress.log(ui('选择音轨 ','Audio track ')+str(track)+' · '+chosen.get('language','und'))
    if not options.get('use_tracks') or options.get('speakers') or options.get('resync'):return track,None
    # A manual track overrides auto-selection. When the language is unknown we
    # cannot distinguish a translation or a dub from the original dialogue.
    if not options.get('auto_audio'):return track,None
    expected=lang if lang!='auto' else chosen.get('language','und')
    if expected in ('','und','mul','zxx') or (lang!='auto' and chosen['language'] not in ('und',lang)):
        return track,None
    target=engine.TARGETS.get(mode,'').split('-')[0]
    def match(rows,code):
        if not coverage(rows,duration):return None
        actual=hub.detect_language(Path('captions.srt'),rows)
        if actual=='und':actual=code
        if actual=='und' or (expected!='und' and actual!=expected):return None
        if actual==target and expected=='und':return None
        return actual
    def accepted(rows,code,label):
        actual=match(rows,code)
        if actual:
            progress.log(ui('采用已有字幕 · ','Using subtitles · ')+label)
            return rows,actual
    # Exact basename only, never a prefix shared by another episode.
    for ext in ('.srt','.vtt','.ass'):
        for suffix in ['.'+expected]+['.'+k for k,v in CODES.items() if v==expected]+['']:
            path=movie.with_name(movie.stem+suffix+ext)
            if not path.is_file() or path==movie or path in getattr(progress,'destinations',set()):continue
            try:
                found=accepted(engine.read_srt(path),suffix.lstrip('.') or 'und',path.name)
                if found:return track,found
            except (OSError,ValueError):continue
    for rec in sorted(text,key=lambda r:(r['language']==expected,r['default']),reverse=True):
        if expected!='und' and rec['language'] not in ('und',expected):continue
        temp=wav.with_suffix('.track'+str(rec['index'])+'.srt')
        try:
            engine.run([engine.ffmpeg(),'-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',movie,'-map','0:'+str(rec['index']),'-c:s','srt',temp],wav.with_suffix('.track.log'))
            found=accepted(engine.read_srt(temp),rec['language'],ui('内嵌轨 ','Embedded track ')+str(rec['index']))
            if found:return track,found
        except (OSError,ValueError,RuntimeError):continue
    return track,None

def preview_rows(rows):
    if not rows:return []
    t=sub.times(rows[0])[0]
    return [r for r in rows[:12] if sub.times(r)[0]<t+45000]

def sample_audio(engine,movie,wav,track):
    """Decode only up to the preview. Keep PCM off disk until speech starts."""
    import numpy as np,wave,subprocess
    import subkit_vad as vad
    rate=16000
    cmd=[engine.ffmpeg(),'-nostdin','-v','error','-i',movie,'-map',engine.audio_map(track),
         '-af','aresample=async=1:first_pts=0','-ac','1','-ar',str(rate),'-f','s16le','pipe:1']
    with engine.managed_process(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        first=buf=b''
        while block:=proc.stdout.read(2*rate*15):
            if len(first)<rate*90:first+=block
            ts=vad.get_speech_timestamps(np.frombuffer(block,dtype='<i2').astype('float32')/32768,
                           threshold=.5,min_speech_duration_ms=200,speech_pad_ms=500)
            if ts:
                buf=block[2*ts[0]['start']:]
                buf+=proc.stdout.read(2*rate*45-len(buf))
                break
        if not buf:
            if proc.wait()!=0 or not first:raise ValueError(ui('无法读取音频，请检查音轨。','Cannot read audio. Check the track.'))
            buf=first
    with wave.open(str(wav),'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(rate)
        out.writeframes(buf)

def synchronize(rows,reference):
    """Piecewise correction with verified dialogue anchors. Decline uncertain cuts."""
    import bisect
    def tokens(data):
        return [re.sub(r'[\W_]+','',r[2].casefold()) for r in data]
    a,b=tokens(rows),tokens(reference)
    from collections import Counter
    ca,cb=Counter(a),Counter(b)
    clock=[sub.times(r)[0] for r in rows]
    other=[sub.times(r)[0] for r in reference]
    points=[]
    for i,j,n in SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks():
        for k in range(n):
            key=a[i+k]
            if len(key)>=3 and ca[key]==cb[key]==1:points.append((clock[i+k],other[j+k]-clock[i+k]))
    if len(points)<3:
        # Different languages: compare speech activity, demanding a unique peak.
        points=activity_anchors(rows,reference)
    def fail():raise ValueError(ui('无法可靠对齐，请检查片源或先关联同版本音视频。','Could not align reliably. Check the media version.'))
    if (not points or len(points)<3 or len(clock)<3 or
        points[-1][0]-points[0][0]<.45*(clock[-1]-clock[0])):fail()
    points.sort()
    x=[p[0] for p in points]
    if any(x[i+1]<=x[i] or abs(points[i+1][1]-points[i][1])>max(1800,(x[i+1]-x[i])*.15) for i in range(len(points)-1)):fail()
    def delta(t):
        j=bisect.bisect_right(x,t)
        if not j:return points[0][1]
        if j==len(points):return points[-1][1]
        return round(points[j-1][1]+(points[j][1]-points[j-1][1])*(t-x[j-1])/(x[j]-x[j-1]))
    result=[];prev=0
    for number,tm,text in rows:
        a,b=sub.times((number,tm,text))
        change=delta(a)
        start=a+change;end=b+change
        if start<0 or start<prev-400:fail()
        if result and prev>start:
            n,t,s=result[-1]
            if start-sub.times(result[-1])[0]<250:fail()
            result[-1]=(n,t.split(' --> ')[0]+' --> '+sub.stamp(start),s)
        result.append((number,sub.stamp(start)+' --> '+sub.stamp(end),text))
        prev=end
    return result

def activity_anchors(rows,ref):
    if min(len(rows),len(ref))<8:return []
    import numpy as np
    def bitmap(data):
        spans=[sub.times(r) for r in data]
        ticks=max(b for a,b in spans)//100+2
        if ticks>2000000:return np.array([])
        x=np.zeros(ticks,dtype='float32')
        for a,b in spans:x[a//100:b//100]=1
        return x
    a,b=bitmap(rows),bitmap(ref)
    if min(len(a),len(b))<300:return []
    size=min(1500,len(a)//3)
    points=[]
    for start in range(0,len(a)-size+1,size):
        block=a[start:start+size]
        if block.sum()<20 or np.count_nonzero(np.diff(block))<5:continue
        lo=max(0,start-1200);hi=min(len(b),start+size+1200)
        if hi-lo<size:continue
        candidate=b[lo:hi]
        filled=np.correlate(candidate,np.ones(size,dtype='float32'))
        scores=2*np.correlate(candidate,block)/(filled+block.sum())
        pos=int(scores.argmax())
        value=scores[pos]
        scores[max(0,pos-12):pos+13]=0
        if value>=.70 and value-scores.max()>=.07:
            points.append(((start+size//2)*100,(lo+pos-start)*100))
    return points
