"""Choose speech boundaries only at real word timestamps. SRT layout never invents times."""
import json
import math
import re
import unicodedata
from types import SimpleNamespace

CJK = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]')
LINE_WIDTH = 44
END = re.compile(r'[.!?。！？…][”’」』"）)]*$')
ABBR = re.compile(r'(?i)(?:\b(?:mr|ms|mrs|dr|prof|sr|jr|st|vs|no|fig|e\.g|i\.e)|(?:\b[a-z]\.)+[a-z]|^[a-z])\.$')
WEAK = set('a an the in on to by at from of for with and but or if is are was will not my your our his her their'.split())
LEAD = re.compile(r'(?i)^(?:(?:but|because|when|while|so|then|and|if|which|that|although|until|before|after|however)\b|但是|而且|所以|如果|然后|因为|不过|可是|接着|最后|以及|それで|そして|だから|しかし|하지만|그리고)')

def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)

def boundary(a,b):
    left=a.rstrip().split()[-1] if a.strip() else ''
    right=b.lstrip()
    if not left or not right or right[0] in ',.!?;:，。；？！、：…’”）】」』ー' or left[-1] in '（“「『【(':
        return -1000
    if ABBR.search(left) or left[-1].isdigit() and right[0].isdigit() and not b.startswith(' '):
        return -1000
    if END.search(left):return 24
    if left[-1] in ',;:，；：、—':return 13
    if LEAD.match(right):return 9
    if left.casefold() in WEAK or left[-1] in '的和与把被将从在对向每第':return -12
    if left[-1] in '了呢吧啊吗' or left.endswith(('です','ます','ました','から','어요','니다')):return 5
    return 0

def wrap_caption(text):
    """Prefer clauses, then balanced lines. Respect existing line, speaker and style boundaries."""
    if '\n' in text or '<' in text or '{' in text or len(text)>600:return text
    limit=LINE_WIDTH if CJK.search(text) else 42
    total=width(text)
    if total<=limit:return text
    choices=[]
    n=0
    for i in range(1,len(text)):
        n+=width(text[i-1])
        if n<total*.23 or n>total*.77:continue
        if text[i-1].isspace():continue
        if not (text[i].isspace() or CJK.search(text[i-1:i+1])):continue
        a,b=text[:i],text[i:]
        score=boundary(a,b)
        if score<=-1000:continue
        # A character boundary alone is no evidence of a word break.
        if not b[0].isspace() and score<9:continue
        overflow=max(0,n-limit,total-n-(1 if b[0]==' ' else 0)-limit)
        choices.append((score-abs(n-total/2)*.82-overflow*30,i))
    if not choices:return text
    i=max(choices)[1]
    return text[:i]+'\n'+text[i:].lstrip(' ')

def review_wrap(text):
    """Suggest undoing a short mid-clause wrap only in the review screen."""
    if re.fullmatch(r'[\u3400-\u9fff]+，\n[\u3400-\u9fff]+[。！？]?',text):
        joined=text.replace('\n','')
        if width(joined)<=LINE_WIDTH:return joined
    return wrap_caption(text)

def speech_groups(words):
    """Split long stretches at punctuation, pauses or phrase boundaries within each ASR segment."""
    groups=[]
    first=0
    while first<len(words):
        start=words[first].start
        size=0
        best=None
        cut=len(words)
        for i in range(first,len(words)):
            w=words[i]
            span=w.end-start
            delta=width(w.word)
            if i>first and (size+delta>81 or span>6):
                cut=best[1] if best else i
                break
            size+=delta
            if i+1==len(words):break
            nxt=words[i+1]
            gap=nxt.start-w.end
            strength=boundary(w.word,nxt.word)
            # A long real silence takes precedence over grammatical hints.
            if gap>=.65:
                cut=i+1
                break
            if w.end>nxt.start or span<.65 or nxt.start-start<.65 or words[-1].end-nxt.start<.5:continue
            if strength==24 or gap>=.38 and strength>=0 and span>=2.3 and size>=24:
                cut=i+1
                break
            if strength> -1000 and span>=1.15 and size>=15:
                rank=strength+min(.5,max(0,gap))*28-abs(span-3.8)*2-abs(size-52)*.11
                if not best or best[0]<rank:best=rank,i+1
        groups.append(words[first:cut])
        first=cut
    return groups

def word_parts(words):
    return [(g[0].start,g[-1].end,''.join(w.word for w in g).strip()) for g in speech_groups(words)]

def xxl_rows(meta,rows,stamp):
    """Only adopt XXL word boundaries if both the text and time base agree with the SRT."""
    try:
        segments=json.loads(meta.read_bytes())['segments']
        compact=lambda s: ''.join(s.split())
        result=[]
        for segment in segments:
            words=[SimpleNamespace(word=w['word'],start=float(w['start']),end=float(w['end'])) for w in segment['words']]
            if not words or any(not math.isfinite(w.start+w.end) or w.start<0 or w.end<w.start for w in words):return rows
            if any(a.start>b.start for a,b in zip(words,words[1:])):return rows
            for a,b,text in word_parts(words):
                if not text or b-a<.04 or result and a<result[-1][1]:return rows
                result.append((a,b,text))
        if not result or compact(''.join(x[2] for x in result))!=compact(''.join(x[2] for x in rows)):return rows
        def seconds(t):
            h,m,s=t.replace(',','.').split(':')
            return int(h)*3600+int(m)*60+float(s)
        # Check every shared text interval to avoid accepting a compacted VAD clock.
        offset=0
        bounds={}
        for _,t,line in rows:
            a,b=t[:].split(' --> ')
            bounds[offset]=seconds(a)
            offset+=len(compact(line))
            bounds[-offset-1]=seconds(b.split()[0])
        offset=0
        for a,b,line in result:
            if abs(bounds.get(offset,a)-a)>.25:return rows
            offset+=len(compact(line))
            if abs(bounds.get(-offset-1,b)-b)>.25:return rows
        return [(str(i),stamp(a)+' --> '+stamp(b),line) for i,(a,b,line) in enumerate(result,1)]
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return rows
