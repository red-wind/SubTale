"""Conservative, explainable review signals. An alert is never a text substitution."""
import re
from collections import Counter
from decimal import Decimal
from i18n import ui

def dominant(rows):
    # Uniform sample across the whole film. Cap long cards so one credit cannot dominate.
    votes=Counter()
    for i in range(0,len(rows),max(1,(len(rows)+299)//300)):
        line=re.sub(r'<[^>]*>|\{[^}]*\}|https?://\S+','',rows[i][2])[:220]
        for pat,lang in [(r'[ぁ-ヿ]','ja'),(r'[가-힣]','ko'),(r'[\u3400-\u9fff]','zh'),
                         (r'[ก-๙]','th'),(r'[\u0600-\u06ff]','ar'),(r'[А-Яа-яЁё]','ru'),(r'[ऀ-ॿ]','hi')]:
            count=len(re.findall(pat,line))
            if count>=2 or (count and lang in ('ja','ko')):
                votes[lang]+=1
                break
        if len(re.findall(r'[A-Za-zÀ-ÿ]',line))>=3:votes['latin']+=1
    if not votes:return '',0,0
    lang,n=votes.most_common(1)[0]
    return lang,n,sum(votes.values())

def wrong_passthrough(rows,target):
    script,n,total=dominant(rows)
    if n<2 or n<.55*total:return False
    return script!=('latin' if target=='en' else target.split('-')[0])

def unchanged(source,output):
    # Single names and short interjections are not reliable evidence of a missing translation.
    def key(s):return ''.join(c for c in s.casefold() if c.isalpha())
    pairs=[(key(a[2]),key(b[2])) for a,b in zip(source,output) if len(key(a[2]))>=6]
    return len(pairs)>=3 and sum(a==b for a,b in pairs)>=.8*len(pairs)

SMALL='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
WORDS={w:i for i,w in enumerate(SMALL)}
WORDS.update({w:i*10 for i,w in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(),2)})
SCALE={'hundred':100,'thousand':1000,'million':1000000,'billion':1000000000}
DIGITS=dict(zip('零一二三四五六七八九',range(10)))
DIGITS.update({'〇':0,'两':2,'兩':2})
UNITS={'十':10,'百':100,'千':1000,'万':10000,'萬':10000,'亿':100000000,'億':100000000}
TOKEN=re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?[万萬亿億]?|[零〇一二三四五六七八九两兩十百千万萬亿億]+|\b(?:'+'|'.join((*WORDS,*SCALE))+r')\b',re.I)
def han(s):
    total=block=current=0
    for c in s:
        if c in DIGITS:current=current*10+DIGITS[c]
        elif UNITS[c]<10000:block+=(current or 1)*UNITS[c];current=0
        else:total+=(block+current or 1)*UNITS[c];block=current=0
    return total+block+current

def explicit_amounts(txt):
    """Spell out only exact multiples of 万/亿 in retry input, never edit a translation."""
    han_digits='一二三四五六七八九两兩'
    adjacent=han_digits+'十百千万萬亿億零〇点點几幾多余餘'
    return re.sub(rf'(?<![{adjacent}\d])(?:[{han_digits}]?十[{han_digits}]?|[{han_digits}])[万萬亿億](?=$|[，。！？、,.;:!?？\s元圆圓美块塊港日欧英人])',
                  lambda m:str(han(m[0])),txt)

def quantities(txt):
    s=re.sub(r'<[^>]+>|\{[^}]*\}','',txt.lower()).replace('百分之','')
    # Expressions such as 万一 and 千万别 are not amounts. Avoid computing
    # an exact value from colloquial, abbreviated or approximate numbers.
    s=re.sub(r'(?<![零〇一二三四五六七八九十百千万亿两兩萬億\d])[万萬]一|千[万萬](?=别|別|不|要|记|記|小心)|十[万萬]火急|一旦|一起|一直|一定|一下|一点儿|一點兒|一个人都|两三|兩三',' ',s)
    s=re.sub(r'[一二三四五六七八九兩两十百千万萬亿億]+(?:几|幾|多|余|餘)[十百千万萬亿億]*|[一二三四五六七八九兩两十百千万萬亿億]+[万萬亿億千百][一二三四五六七八九]([^\d零〇十百千万萬亿億]|$)|[一二三四五六七八九兩两]{2,}[万萬亿億]',' ',s)
    values=[]
    acc=chunk=0
    end=-1
    for m in TOKEN.finditer(s):
        w=m[0]
        if end>=0 and (not re.fullmatch(r'[\s-]*(?:and\s+)?',s[end:m.start()])
                       or w[0].isdigit() or w not in WORDS and w not in SCALE
                       or w in WORDS and not (chunk>=100 or chunk>=20 and chunk%10==0 and WORDS[w]<10 or (acc and not chunk))):
            values.append(acc+chunk);acc=chunk=0
        if w in WORDS:chunk+=WORDS[w]
        elif w=='hundred':chunk=(chunk or 1)*100
        elif w in SCALE:acc+=(chunk or 1)*SCALE[w];chunk=0
        else:
            if w[0] in DIGITS or w[0] in UNITS:chunk+=han(w)
            elif w[-1] in UNITS:chunk+=Decimal(w[:-1].replace(',',''))*UNITS[w[-1]]
            else:chunk+=Decimal(w.replace(',',''))
        end=m.end()
    if end>=0:values.append(acc+chunk)
    return values

def fact_risk(src,dst,target):
    if target not in ('zh','zh-Hant','en','ko','ja'):return ''
    left,right=quantities(src),quantities(dst)
    if len(left)==len(right)==2 and sorted(left)==sorted(right):
        def denied(text):
            marker=re.search(r'\bnot\b|不是|并非|並非',text,re.I)
            if not marker:return None
            values=quantities(text[marker.end():])
            return values[0] if values else None
        a,b=denied(src),denied(dst)
        if a is not None and b is not None and a!=b:
            return ui('请核对被否定的数值','Check which amount was negated')
    if left and right and sorted(left)!=sorted(right) and (max(left+right)>=10 or re.search(r'\d',src+dst)):
        return ui('数字或金额可能不一致','Check numbers or amounts')
    if left and not right and max(left)>=10 and re.search(r'\d{2,}|[十百千万亿萬億]|\b(?:hundred|thousand|million)\b',src,re.I):
        return ui('可能遗漏数字','A number may be missing')
    percent=r'%|％|百分之|\bpercent\b|パーセント|퍼센트'
    if left and right and re.search(percent,src,re.I) and not re.search(percent,dst,re.I):
        return ui('请核对百分比','Check the percentage')
    if target in ('zh','zh-Hant'):
        if (re.search(percent,src,re.I) and re.search('利润|利潤|股份|股权|股權',dst)
                and not re.search(r'profit|equity|stake|share|ownership|interest|stock|margin|利润|股权',src,re.I)):
            return ui('原文没有说明百分比所指，请勿补写','Do not infer what a percentage refers to')
        if re.search(r"\b(?:didn['’]t|doesn['’]t|isn['’]t|wasn['’]t|never|not|don['’]t|can['’]t|cannot|won['’]t|haven['’]t)\b",src,re.I) and not re.search(r'[勿无無没沒不未非别別莫甭休难難免禁拒否错錯停]|算了|放弃|哪有|从来|從來',dst):
            return ui('请核对否定语气','Check the negation')
        if (re.search(r'\b(?:she|he|they) (?:lent|gave|sold|sent) me\b',src,re.I) and re.search(r'我.{0,3}[借给給卖賣送].{0,3}[他她]',dst)
            or re.search('代わってもら|代わってくれ',src) and re.search(r'我.{0,3}[替帮幫][您你]',dst)):
            return ui('请核对谁在帮谁','Check who is helping whom')
        if re.search(r'\bball four\b',src,re.I) and '好球' in dst:return ui('请核对好球和坏球','Check ball versus strike')
    if target=='en' and re.search(r'并非|並非|不是|没有|沒有|从未|從未|千万别|千萬別',src) and not re.search(r"\b(no|not|never|without|neither|none|cannot|nothing|nobody|stop|avoid)\b|n['’]t",dst,re.I):
        return ui('请核对否定语气','Check the negation')
    return ''

def titled_names(src,out):
    forms={}
    role=r'(?:上尉|队长|隊長|船长|船長|警官|医生|醫生|博士|教授|警长|警長|探员|探員|先生|女士|小姐|律师|律師|中尉|局长|局長)'
    for a,b in zip(src,out):
        m=re.match(r'^(?:Captain|Capt\.|Chief|Officer|Dr\.?|Doctor|Professor|Detective|Lieutenant|Mr\.?|Mrs\.?|Ms\.?|Miss|Sheriff)\s+([A-Z][a-zA-Z’\'-]{2,22})[,!.?，]',a.strip())
        n=re.match(r'^([\u3400-\u9fff·]{2,7}?)'+role+r'[，,。！!？?]',b.strip())
        if m and n:forms.setdefault(m[1],set()).add(n[1])
    return forms

def ms(t):
    h,m,s,x=map(int,re.split('[:,.]',t))
    return ((h*60+m)*60+s)*1000+x

def boundaries(entries):
    edges=[0]
    for i in range(1,len(entries)):
        try:gap=ms(entries[i][1].split()[0])-ms(entries[i-1][1].split()[2])
        except (IndexError,ValueError):continue
        if gap>=8000:edges.append(i)
    return edges+[len(entries)]
