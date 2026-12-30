"""Text subtitles. The engine works with SRT clocks and stable cue ids internally."""
import re,html
from accuracy import ms
from i18n import ui

EXTS=('.srt','.vtt','.ass')
def is_text(p):return p.suffix.lower() in EXTS
def stamp(n):
    h,x=divmod(max(0,int(n)),3600000);m,x=divmod(x,60000);s,x=divmod(x,1000)
    return f'{h:02}:{m:02}:{s:02},{x:03}'
def times(row):return tuple(ms(x) for x in row[1].split()[:3:2])
def bad():return ValueError(ui('无法读取字幕时间或正文，请检查文件。','Invalid subtitle text or timing.'))
def when(text):
    m=re.fullmatch(r'(?:(\d+):)?(\d{1,2}):(\d\d)[.,](\d{1,3})',text.strip())
    if not m or int(m[2])>=60 or int(m[3])>=60:raise bad()
    return (((int(m[1] or 0)*60+int(m[2]))*60+int(m[3]))*1000+int(m[4].ljust(3,'0')))
def cue(index,start,end,text):
    a,b=when(start),when(end)
    if a>=b or not text.strip():raise bad()
    return str(index),stamp(a)+' --> '+stamp(b),text.strip()

def ass_events(source):
    active=False
    columns='layer,start,end,style,name,marginl,marginr,marginv,effect,text'.split(',')
    for i,line in enumerate(source.splitlines()):
        head=line.strip().lower()
        if head.startswith('['):active=head=='[events]'
        if not active:continue
        if head.startswith('format:'):columns=[x.strip() for x in head[7:].split(',')]
        if not head.startswith('dialogue:'):continue
        cells=line.split(':',1)[1].split(',',len(columns)-1)
        data=dict(zip(columns,cells))
        if columns[-1]!='text' or not {'start','end','text'}<=data.keys():raise bad()
        raw=data['text']
        if re.search(r'\\p[1-9]',raw):continue
        clean=re.sub(r'\{\\[^}]*\}','',raw).replace(r'\h',' ').replace(r'\N','\n').replace(r'\n','\n')
        if clean.strip():yield i,columns,cells,data,clean

def parse(source,ext):
    import engine
    text=source.replace('\r\n','\n').replace('\r','\n').lstrip('\ufeff')
    rows=[]
    if ext=='.ass':
        for _,_,_,d,s in ass_events(text):rows.append(cue(len(rows)+1,d['start'],d['end'],s))
    elif ext=='.vtt':
        if not text.startswith('WEBVTT'):raise bad()
        for block in re.split(r'\n[ \t]*\n',text.strip()):
            lines=block.splitlines()
            if not lines or re.match(r'^(WEBVTT|NOTE|STYLE|REGION)(?:\s|$)',lines[0]):continue
            if '-->' not in lines[0]:lines=lines[1:]
            if len(lines)<2:raise bad()
            match=re.match(r'(\S+)\s+-->\s+(\S+)',lines[0])
            if not match:raise bad()
            visible=html.unescape(TAGS.sub('','\n'.join(lines[1:])))
            if visible.strip():rows.append(cue(len(rows)+1,match[1],match[2],visible))
    else:return engine.parse_srt(text)
    if not rows:raise bad()
    return rows

HEADER="""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,52,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,48,48,50,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
TAGS=re.compile(r'</?(?:v|c|i|b|u|lang|ruby|rt|font)(?:[.\s][^>]*)?>|<(?:\d+:)?\d\d:\d\d\.\d{3}>',re.I)
def ass_clock(t):
    h,ms=divmod(t,3600000)
    return str(h)+stamp(ms)[2:-1].replace(',','.')
def ass_text(line):
    return re.sub(r'\{\\[^}]*\}','',TAGS.sub('',line)).replace('\n',r'\N')

def update_vtt(src,rows):
    chunks=re.split(r'(\n[ \t]*\n)',src)
    count=0
    for i in range(0,len(chunks),2):
        block=chunks[i]
        if not block.strip() or re.match(r'^(WEBVTT|NOTE|STYLE|REGION)(?:\s|$)',block):continue
        m=re.fullmatch(r'((?:[^\n]*\n)?)(\S+)([ \t]+-->[ \t]+)(\S+)([^\n]*\n)(.*?)(\n*)',block,re.S)
        if not m:raise bad()
        old=html.unescape(TAGS.sub('',m[6])).strip()
        if not old:continue
        if count>=len(rows):raise bad()
        row=rows[count]
        count+=1
        a,b=times(row)
        start=m[2] if when(m[2])==a else stamp(a).replace(',','.')
        end=m[4] if when(m[4])==b else stamp(b).replace(',','.')
        body=m[6]
        if row[2]!=old:
            content=html.escape(TAGS.sub('',row[2]),quote=False)
            # Keep a single enclosing voice/style. Do not invent word-level tags.
            wrap=re.fullmatch(r'(<(v|c|i|b|u|lang)(?:[.\s][^>]*)?>)([^<]*)(</\2>)?',body,re.S|re.I)
            body=wrap[1]+content+(wrap[4] or '') if wrap else content
        chunks[i]=m[1]+start+m[3]+end+m[5]+body+m[7]
    if count!=len(rows):raise bad()
    return ''.join(chunks)
def render(rows,ext='.srt',template=None):
    if ext=='.vtt':
        if template and template.suffix.lower()==ext:
            return update_vtt(template.read_text(encoding='utf-8-sig'),rows)
        def block(row):
            n,t,line=row
            txt=html.escape(re.sub(r'</?(?:i|u|b|font)\b[^>]*>','',line,flags=re.I),quote=False)
            return n+'\n'+t.replace(',','.')+'\n'+txt
        return 'WEBVTT\n\n'+'\n\n'.join(map(block,rows))+'\n'
    if ext=='.ass':
        src=template.read_text(encoding='utf-8-sig') if template and template.suffix.lower()==ext else ''
        events=list(ass_events(src))
        if len(events)==len(rows) and events:
            lines=src.splitlines()
            for row,(i,columns,cells,data,old) in zip(rows,events):
                a,b=times(row)
                cells[columns.index('start')]=ass_clock(a)
                cells[columns.index('end')]=ass_clock(max(a+10,b))
                if row[2]!=old.strip():
                    prefix=re.match(r'(?:\{\\[^}]*\})*',data['text'])[0]
                    cells[-1]=prefix+ass_text(row[2])
                lines[i]='Dialogue:'+','.join(cells)
            return '\n'.join(lines)+'\n'
        return HEADER+''.join('Dialogue: 0,'+ass_clock(a)+','+ass_clock(max(a+10,b))+',Default,,0,0,0,,'+ass_text(r[2])+'\n'
                              for r in rows for a,b in [times(r)])
    return '\n\n'.join(f'{i}\n{t}\n{s}' for i,t,s in rows)+'\n'
