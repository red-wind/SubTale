"""SubTale model inventory and transfer. A mirror may provide bytes, never the trusted hashes."""
import argparse
from contextlib import contextmanager
from functools import lru_cache
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import i18n
from i18n import ui, localized
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

APP = Path(__file__).resolve().parent
ROOT = APP.parent
DATA = Path(os.environ.get('SUBTALE_DATA',str(ROOT/'data')))
AUTO = 'auto'
LANGUAGES = {'en':'英语','ja':'日语','ko':'韩语','es':'西班牙语','fr':'法语','de':'德语',
             'ru':'俄语','pt':'葡萄牙语','it':'意大利语','zh':'中文','th':'泰语','vi':'越南语',
             'hi':'印地语','ar':'阿拉伯语','id':'印尼语','tr':'土耳其语','nl':'荷兰语',
             'pl':'波兰语','uk':'乌克兰语','sv':'瑞典语','el':'希腊语','he':'希伯来语'}

@lru_cache(None)
def catalog():
    records=json.loads((APP/'catalog.json').read_bytes())
    for key,item in records.items():
        item['id']=key
        if not re.fullmatch('[a-z][a-z0-9-]*',key):raise ValueError('模型标识无效')
        for f in item['files']:
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]+',f['name']) or not re.fullmatch('[0-9a-f]{64}',f['sha256']):
                raise ValueError('模型清单中的文件名或校验值无效')
    return records

# Files are kept at their original locations. Preferences store only fingerprints,
# never download locations, executable names, or user-provided launch arguments.
SPEECH_FILES=('model.bin','config.json','tokenizer.json','vocabulary.txt','vocabulary.json','preprocessor_config.json')
def local_id(files):
    packed=json.dumps(files,sort_keys=True,separators=(',',':')).encode()
    return 'local-'+hashlib.sha256(packed).hexdigest()

def inventory(prefs):
    known=dict(catalog())
    for key,files in (prefs.get('local_models') or {}).items():
        path=Path(prefs.get('external',{}).get(key,''))
        if (not path.is_absolute() or key!=local_id(files) or not isinstance(files,list) or not files
            or any(not isinstance(f,dict) or set(f)!={'name','size','sha256'} or not isinstance(f['size'],int)
                   or f['size']<=0 or not re.fullmatch('[0-9a-f]{64}',f['sha256']) for f in files)):
            raise ValueError(ui('外部模型关联无效。','Invalid local model reference.'))
        names=[f['name'] for f in files]
        if len(names)==1 and names[0]==path.name and path.suffix.lower()=='.gguf':
            kind,title='translation',path.stem
        elif (names==[n for n in SPEECH_FILES if n in names] and set(SPEECH_FILES[:3])<=set(names)
              and {'vocabulary.txt','vocabulary.json'}.intersection(names)):
            kind,title='speech',path.name
        else:raise ValueError(ui('外部模型关联无效。','Invalid local model reference.'))
        mb=sum(f['size'] for f in files)//1048576
        known[key]=dict(id=key,title=title,kind=kind,files=files,external_only=True,
                        min_vram=mb+max(1500,mb//2))
    return known

def probe_local(path,kind,hw,prefs,key):
    """Test the actual bundled reader. Only the explicitly picked model is opened."""
    import portable
    portable.prepare_components(ROOT,{'lib','vad'} if kind=='speech' else {'cpu'},
                                notify=lambda msg,d,t:emit(message=msg,done=d,total=t))
    try:
        if kind=='speech':
            import recognize
            model=recognize.setup()(str(path),device='cpu',compute_type='int8',cpu_threads=2,local_files_only=True)
            del model
        else:
            import engine
            from types import SimpleNamespace
            progress=SimpleNamespace(hw=hw,prefs=prefs,log=lambda *a,**k:None)
            with engine.batch_workspace() as work, engine.translator(work,progress,key) as url:
                # A text completion alone is insufficient. We require one numbered subtitle.
                engine.translate_batch(url,['Hello.'],{})
    except Exception as exc:
        if kind=='translation':
            raise ValueError(ui('试译失败。请选择兼容的单文件 GGUF 对话模型，并检查可用内存。',
                                'Test translation failed. Check memory and choose a compatible single-file GGUF chat model.')) from exc
        raise ValueError(ui('无法加载听写模型。请选择完整的 Faster Whisper 目录。','Cannot load speech model. Choose a complete Faster Whisper folder.')) from exc

def register_local(prefs,path,hw,notify):
    if path.is_file() and path.suffix.lower()=='.gguf':
        with path.open('rb') as f:
            if f.read(4)!=b'GGUF':raise ValueError(ui('这不是有效的 GGUF 文件。','Invalid GGUF file.'))
        paths=[path]
    elif path.is_dir() and (path/'model.bin').is_file():
        paths=[path/n for n in SPEECH_FILES if (path/n).is_file()]
        names={p.name for p in paths}
        if not set(SPEECH_FILES[:3])<=names or not names.intersection(('vocabulary.txt','vocabulary.json')):
            raise ValueError(ui('无法加载听写模型。请选择完整的 Faster Whisper 目录。','Cannot load speech model. Choose a complete Faster Whisper folder.'))
    else:
        raise ValueError(ui('未找到清单内的模型。自定义模型请直接选择单个 GGUF 文件或含 model.bin 的文件夹。',
                            'No catalog match. For custom models select one GGUF file or the exact folder with model.bin.'))
    notify(path.name)
    files=[]
    for p in paths:
        stamp=tuple(signature(p))
        digest=_linked_digest(p,stamp)
        if not digest:raise ValueError(ui('文件已改变，请重试。','File changed. Try again.'))
        files.append(dict(name=p.name,size=int(stamp[3]),sha256=digest))
    key=local_id(files)
    trial=dict(prefs,external={**prefs.get('external',{}),key:str(path)},
               local_models={**(prefs.get('local_models') or {}),key:files})
    kind=inventory(trial)[key]['kind']
    trial['external_checks']=dict(prefs.get('external_checks',{}))
    trial['external_checks'].pop(key,None)
    trial[kind]=key
    emit(message=ui('正在试载自定义模型','Testing custom model'),done=0,total=0)
    probe_local(path,kind,hw,trial,key)
    return trial

def link(prefs,path,hw):
    def notify(name):
        emit(message=ui('正在核验 ','Verifying ')+name,done=0,total=0)
    path=Path(path)
    if not path.is_absolute():raise ValueError(ui('需要完整模型路径。','Select an absolute model path.'))
    # Do not scan adjacent models when a specific Whisper directory is selected.
    direct=path.is_dir() and (path/'model.bin').is_file()
    found=discover(path/'model.bin' if direct else path,notify)
    if found:return import_choices(prefs,found,hw)
    candidate=register_local(prefs,path,hw,notify)
    prefs.update(candidate)
    return prefs

def detach(prefs,key=None):
    choices=inventory(prefs)
    linked=prefs.get('external',{})
    removed=set(linked) if not key else {key}
    for k in removed:
        if k not in linked:continue
        linked.pop(k)
        (prefs.get('local_models') or {}).pop(k,None)
        prefs.get('external_checks',{}).pop(k,None)
        if choices[k].get('external_only'):
            kind=choices[k]['kind']
            if prefs[kind]==k:prefs[kind]=AUTO
            prefs['languages']={c:v for c,v in prefs['languages'].items() if v!=k}
    return prefs

def verify_one(root,key,prefs):
    item=inventory(prefs)[key]
    total=sum(f['size'] for f in item['files'])
    done=0
    for f in item['files']:
        emit(message=ui('正在核验 ','Verifying ')+item['title'],done=done,total=total)
        path=location(root,item,f,prefs)
        if not linked_stamp(path,f):
            raise ValueError(ui('文件缺失或校验失败。','Missing file or checksum mismatch.')+' '+f['name'])
        done+=f['size']
    record_verified(root,item,prefs)
    emit(message=item['title']+ui(' · 已校验',' · Verified'),done=done,total=total)

def sources(root=ROOT):
    path=root/'model-sources.json'
    if not path.exists():path=ROOT/'model-sources.json'
    items=json.loads(path.read_bytes())['sources']
    if not isinstance(items,list) or not items:raise ValueError('请至少保留一个模型下载源')
    seen={'auto','cn','global','custom'}
    for row in items:
        if (not isinstance(row,dict) or not re.fullmatch('[a-zA-Z0-9_-]+',str(row.get('id','')))
            or row['id'] in seen or not row.get('name') or not row.get('url') or '{file}' not in row['url']):
            raise ValueError('请检查 model-sources.json 中的名称、地址和标识')
        seen.add(row['id'])
    return items

def library(root, prefs=None):
    configured=(prefs or {}).get('model_root') or ''
    if not configured:return root/'models'
    folder=Path(configured)
    if not folder.is_absolute():raise ValueError(ui('需要完整模型路径。','Select an absolute model path.'))
    return folder

@lru_cache(maxsize=12)
def _loose_models(folder):
    # Index only media weights in the chosen library, never import code from it.
    by_size={}
    if folder.is_dir():
        for current,dirs,names in os.walk(folder):
            base=Path(current)
            dirs[:]=[d for d in sorted(dirs) if not d.startswith('.') and not
                     (base/d).is_junction() and not (base/d).is_symlink()] if len(base.relative_to(folder).parts)<6 else []
            for name in sorted(names):
                if name.lower()!='model.bin' and not name.lower().endswith('.gguf'):continue
                path=base/name
                try:
                    if not path.is_symlink():by_size.setdefault(path.stat().st_size,[]).append(path)
                except OSError:continue
    return by_size

def location(root,item,f,prefs=None):
    link=(prefs or {}).get('external',{}).get(item['id'])
    if link:
        path=Path(link)
        if not path.is_absolute():raise ValueError(ui('需要完整模型路径。','Select an absolute model path.'))
        return path if item['kind']=='translation' else path/f['name']
    folder=library(root,prefs)
    speech=item['kind']=='speech'
    primary=next(rec for rec in item['files'] if not speech or rec['name']=='model.bin')
    dest=folder/'whisper'/item['id'] if speech else folder/'translation'
    if (dest/primary['name']).is_file():return dest/f['name']
    if not (prefs or {}).get('model_root'):
        old=(root/'whisper' if item.get('legacy_layout') else root/'whisper-models'/item['id']) if speech else root/'translate'
        if (old/primary['name']).is_file():return old/f['name']
    for p in _loose_models(folder).get(primary['size'],[]):
        if speech!=(p.name.lower()=='model.bin'):continue
        files=[(p.parent/rec['name'] if speech else p,rec) for rec in item['files']]
        if not all(valid(path,rec,False) for path,rec in files):continue
        saved=verification_records(root).get(item['id'])
        if (saved=={rec['name']:signature(path) for path,rec in files}
            or all(linked_stamp(path,rec) for path,rec in files)):
            return p.parent/f['name'] if speech else p
    return dest/f['name']

def cache_file(folder,item,f):
    if item.get('legacy_layout'):return folder/f['name']
    return folder/'models'/item['id']/f['name']

def urls(item,f,prefs,rows):
    choice=prefs.get('source','auto')
    if choice=='auto' and prefs.get('ui',i18n.language())!='zh':
        rows=sorted(rows,key=lambda r:r.get('region')!='global')
    if choice=='custom':
        template=prefs.get('custom','').strip().rstrip('/')
        if '{file}' not in template:template+='/{repo}/resolve/{revision}/{file}'
        rows=[dict(id='custom',url=template)]
    elif choice!='auto':
        rows=[x for x in rows if x['id']==choice or x.get('region')==choice]
    result=[]
    for row in rows:
        repo=item.get(row['id'],item['repo'])
        if not repo:continue
        url=row['url'].replace('{repo}',repo).replace('{revision}',item['revision']).replace('{file}',f['name']).replace('{id}',item['id'])
        parts=urlsplit(url)
        if (parts.scheme!='https' or not parts.hostname or parts.username or parts.password
            or re.search('[{}\\s]',url) or parts.fragment):
            raise ValueError('下载地址应为不含账户信息的 HTTPS 地址，可用 {repo}、{revision}、{file}、{id}')
        if url not in result:result.append(url)
    if not result:raise ValueError(item['title']+ui(' 在该站点没有相同版本，请选择自动切换或其他来源。',' is unavailable on this site. Choose Automatic or another source.'))
    return result

def emit(**payload):
    if 'error' in payload:payload['error']=localized(payload['error'])
    print(json.dumps(payload,ensure_ascii=False),flush=True)

def emit_transfer(label,done,total):
    emit(message=label,done=done,total=total,downloading=True)

def valid(path,f,verify=True):
    if not path.is_file() or path.stat().st_size!=f['size']:return False
    if not verify:return True
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()==f['sha256']

def signature(path):
    st=path.stat()
    return [str(path.resolve()),str(st.st_dev),str(st.st_ino),str(st.st_size),str(st.st_mtime_ns)]

@lru_cache(maxsize=64)
def _linked_digest(path,before):
    # Only deduplicate read-only link checks inside this one worker.
    with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    return digest if tuple(signature(path))==before else None

def linked_stamp(path,f):
    if not valid(path,f,False):return None
    stamp=signature(path)
    return stamp if _linked_digest(path,tuple(stamp))==f['sha256'] else None

def ready(root,item,prefs=None):
    if item.get('external_only') and item['id'] not in (prefs or {}).get('external',{}):return False
    try:
        key=item['id']
        checks=(prefs or {}).get('external_checks',{})
        for f in item['files']:
            path=location(root,item,f,prefs)
            if not valid(path,f,False):return False
            if key in (prefs or {}).get('external',{}) and key in checks:
                if checks[key].get(f['name'])!=signature(path):return False
        return True
    except (ValueError,OSError):return False

def write_json(path,value,indent=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode='w',encoding='utf8') as tmp:
        json.dump(value,tmp,ensure_ascii=False,indent=indent)
    os.replace(tmp.name,path)

def verification_file(root):
    return (DATA if root==ROOT else root/'data')/'verified-models.json'

def verification_records(root):
    try:
        entries=json.loads(verification_file(root).read_bytes())
        if isinstance(entries,dict):return entries
    except (OSError,ValueError):pass
    return {}

def model_stamps(root,item,prefs):
    return {f['name']:signature(location(root,item,f,prefs)) for f in item['files']}

def verified_stamps(root,item,prefs):
    if not ready(root,item,prefs):return None
    saved=verification_records(root).get(item['id'])
    if saved and saved==model_stamps(root,item,prefs):return saved
    return None

def record_verified(root,item,prefs):
    records=verification_records(root)
    records[item['id']]=model_stamps(root,item,prefs)
    write_json(verification_file(root),records)

def discover(path,notify=lambda name:None):
    """Only inspect the selected file or directory. Never import executables or load unknown weights."""
    path=Path(path).absolute()
    if not path.exists():raise ValueError(ui('找不到所选路径。','Selected path not found.'))
    singles=path.is_file()
    choices={}
    def candidates():
        if singles:
            yield path
            return
        for folder,dirs,names in os.walk(path):
            parent=Path(folder)
            if len(parent.relative_to(path).parts)>=10:dirs.clear()
            dirs[:]=sorted(d for d in dirs if d not in ('.git','node_modules','__pycache__','site-packages')
                           and not (parent/d).is_junction() and not (parent/d).is_symlink())
            for name in sorted(names):
                if name.lower().endswith('.gguf') or name.lower()=='model.bin':yield parent/name
    for candidate in candidates():
        try:
            size=candidate.stat().st_size
            for key,item in catalog().items():
                if key in choices:continue
                speech=item['kind']=='speech'
                primary=next(f for f in item['files'] if not speech or f['name']=='model.bin')
                if primary['size']!=size or speech!=(candidate.name.lower()=='model.bin'):continue
                link=candidate.parent if speech else candidate
                refs={'external':{key:str(link)}}
                if not ready(ROOT,item,refs):continue
                notify(item['title'])
                if all(linked_stamp(location(ROOT,item,f,refs),f) for f in item['files']):
                    choices[key]=str(link)
        except OSError:continue
    return choices

def import_choices(prefs,found,hw):
    if not found:
        raise ValueError(ui('未找到兼容的完整模型。请选择受支持的 GGUF 文件或含 model.bin 的完整 Whisper 目录。',
                            'No compatible models found. Choose a supported GGUF or a complete Whisper folder with model.bin.'))
    prefs.setdefault('external',{}).update(found)
    for key in found:prefs.get('external_checks',{}).pop(key,None)
    for kind,order in policy()['link_order'].items():
        keys=[k for k in order if k in found]
        if keys:
            # Linking a library must leave automatic and per-language choices active.
            if (kind=='translation' and prefs.get(kind,AUTO)==AUTO
                and (len(keys)>1 or prefs.get('languages') or catalog()[keys[0]].get('optional'))):continue
            desired=hw[kind]
            safe=[k for k in keys if catalog()[k].get('min_vram',0)<=hw['mb']]
            prefs[kind]=desired if desired in keys else (safe or keys)[0]
    return prefs

@contextmanager
def transfer_lock(target):
    # A kernel lock is released even when cancelling a transfer by terminating the worker.
    import msvcrt
    lockfile=target.with_name(target.name+'.lock')
    with lockfile.open('a+b') as stream:
        stream.seek(0)
        try:msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as e:raise ValueError('另一个窗口正在下载该模型，请稍后重试。') from e
        try:yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)

def fetch(f,target,addresses,notify=lambda *args:None,local=None,on_transfer=None):
    target.parent.mkdir(parents=True,exist_ok=True)
    size=f['size']
    errors=[]
    part=target.with_name(target.name+'.part')
    with transfer_lock(target):
        def finish():
            notify('校验文件',size)
            if not valid(part,f):
                part.unlink(missing_ok=True)
                raise ValueError('校验失败')
            os.replace(part,target)
        if valid(target,f):return
        if part.exists() and part.stat().st_size==size:
            try:finish();return
            except ValueError:pass
        if local is not None and local.is_file() and local!=target:
            notify('读取离线缓存',0)
            if valid(local,f):
                shutil.copyfile(local,part);finish();return
        if not addresses:raise ValueError(ui('离线缓存缺少文件或校验不符  ','Cache incomplete or corrupted · ')+f['name'])
        for address in addresses:
            host=urlsplit(address).hostname or ''
            for attempt in range(2):
                offset=part.stat().st_size if part.exists() else 0
                if offset>=size:offset=0
                if shutil.disk_usage(target.parent).free<size-offset+8*1024*1024:raise ValueError('模型目录可用空间不足')
                notify(ui('连接 ','Connecting to ')+host,offset)
                headers={'Accept-Encoding':'identity'}
                if offset:headers['Range']=f'bytes={offset}-'
                try:
                    with urlopen(Request(address,headers=headers),timeout=25) as response:
                        if address.startswith('https:') and not response.url.startswith('https:'):
                            raise ValueError('下载被重定向到非 HTTPS 地址')
                        if response.status==200:offset=0
                        elif (response.status!=206 or
                              response.headers.get('Content-Range','')!=f'bytes {offset}-{size-1}/{size}'):
                            raise ValueError('断点位置不匹配')
                        if int(response.headers.get('Content-Length',size-offset))!=size-offset:
                            raise ValueError('文件长度不匹配')
                        tick=0
                        with part.open('ab' if offset else 'wb') as stream:
                            while block:=response.read(1024*1024):
                                offset+=len(block)
                                if offset>size:raise ValueError('文件长度异常')
                                stream.write(block)
                                if time.monotonic()-tick>.35:
                                    tick=time.monotonic()
                                    (on_transfer or notify)(host,offset)
                    if offset<size:raise OSError('连接中断')
                    finish();return
                except (OSError,HTTPException,ValueError) as e:
                    if isinstance(e,HTTPError):e.close()
                    errors.append(host+' '+(localized(str(e))[:60] if isinstance(e,ValueError) else type(e).__name__))
                    if isinstance(e,ValueError):
                        # A partial from a different server may be invalid. Give this source a clean retry.
                        if offset and attempt==0 and not part.exists():continue
                        break
                    if getattr(e,'code',0) in (401,403,404,416,503) or len(addresses)>1:break
        raise ValueError(ui('下载失败 ','Download failed · ')+target.name+ui('，可重试或切换下载源。',' · Retry or switch sites. ')+' / '.join(errors[-3:]))

def ensure(root,key,prefs,cache=None,online=True,prepare=False,notify=lambda *args:None,source_root=ROOT,on_transfer=None):
    item=inventory(prefs)[key]
    total=sum(f['size'] for f in item['files'])
    done=0
    linked=not prepare and key in prefs.get('external',{})
    if item.get('external_only') and not linked:
        raise ValueError(ui('请重新选择已有模型。','Please link the local model again.'))
    for f in item['files']:
        dest=cache_file(cache,item,f) if prepare else location(root,item,f,prefs)
        local=cache_file(cache,item,f) if cache and not prepare else None
        def progress(label,n):
            notify(item['title']+' · '+localized(label),done+n,total)
        progress(ui('检查 ','Checking ')+f['name'],0)
        if not (linked_stamp(dest,f) if linked else valid(dest,f)):
            if linked:raise ValueError(item['title']+ui(' 外部文件已移动或校验失败，请重新选择或取消关联。',' is missing or changed. Link it again or disconnect it.'))
            if not prepare and dest.exists() and (prefs.get('model_root') or dest.is_relative_to(root/'models')):
                raise ValueError(ui('同名模型的内容不符，已保留原文件。请更换存放位置。','Existing model differs. Choose another folder to keep both files.'))
            addresses=[]
            if online and not (local and valid(local,f)):
                addresses=urls(item,f,prefs,sources(source_root))
            def transfer(host,n):
                (on_transfer or notify)(item['title']+' · '+host,done+n,total)
            fetch(f,dest,addresses,progress,local,on_transfer=transfer)
        done+=f['size']
        notify(item['title']+ui(' · 已校验',' · Verified'),done,total)
    if not prepare:record_verified(root,item,prefs)

def hardware(line=None):
    if line is None:
        try:
            out=subprocess.check_output(['nvidia-smi','--query-gpu=name,compute_cap,memory.total','--format=csv,noheader,nounits'],
                   creationflags=subprocess.CREATE_NO_WINDOW,timeout=5,stderr=subprocess.DEVNULL)
            line=out.decode(errors='replace').splitlines()[0]
        except (IndexError,OSError,subprocess.SubprocessError):line=''
    try:
        name,cc,mb=[x.strip() for x in line.rsplit(',',2)]
        cc=float(cc);mb=int(mb)
    except (ValueError,TypeError):
        name,cc,mb='未检测到可用的 NVIDIA 显卡',0,0
    profile=tier(mb)
    spec=policy()['profiles'][profile]
    return dict(name=name,mb=mb,cc=cc,speech=spec['speech'],translation=spec['translation'][0],
                cuda=mb>=4600 and cc>=7.5,profile=profile)

def detect_language(source,rows,forced='auto',audio=None):
    if forced!='auto':return forced
    if audio and audio!='und':return audio
    code=source.stem.rsplit('.',1)[-1].lower().split('-',1)[0]
    code={'eng':'en','jpn':'ja','kor':'ko','chi':'zh','chs':'zh','cht':'zh','zho':'zh','fra':'fr','spa':'es','deu':'de','rus':'ru'}.get(code,code)
    from accuracy import dominant
    family,weight,total=dominant(rows)
    # Overrides from an audio probe or the user win. A conflicting suffix is only a hint.
    certain=weight>=3 and weight>=.68*total
    hinted=code in LANGUAGES and (not certain or family==code or family=='latin' and code in ('en','fr','es','de','it','pt','nl','pl','sv','vi','id','tr'))
    if hinted and family!='latin':return code
    if family and family!='latin' and (certain or weight>.5*total):return family
    text=' '.join(line for _,_,line in rows[::max(1,len(rows)//200)][:200])[:12000]
    for pattern,lang in [(r'[\u3040-\u30ff]','ja'),(r'[가-힣]','ko'),(r'[\u4e00-\u9fff]','zh'),
                         (r'[ก-๙]','th'),(r'[\u0600-\u06ff]','ar'),(r'[А-Яа-яЁё]','ru'),(r'[\u0900-\u097F]','hi')]:
        if not family and len(re.findall(pattern,text))>=2:return lang
    tokens=set(re.findall(r"[^\W\d_]+",text.lower()))
    bank={'en':'the to what my that an and or today how they you we is it are your this in where hello i',
          'de':'die das und ein nicht ich ist wie du wir sie der','fr':'le les est une vous et dans nous je tu pour pas',
          'es':'los las una para que cómo con yo dónde los está por el gracias','it':'il sono che non per gli mio come',
          'pt':'uma para você não está com que eu por esse'}
    scores=sorted(((len(tokens.intersection(words.split())),lang) for lang,words in bank.items()),reverse=True)
    if hinted and (scores[0][0]<4 or scores[0][0]-scores[1][0]<2):return code
    return scores[0][1] if scores[0][0]>=2 and scores[0][0]>scores[1][0] else 'und'

TARGET_LANGUAGES=('zh','zh-Hant','en','ja','ko')

def valid_direction(key):
    source,sep,target=key.partition('>')
    return bool(sep) and source in LANGUAGES and target in TARGET_LANGUAGES

def read_policy(path):
    try:
        config=json.loads(path.read_bytes())
        models=catalog()
        def check(keys,kind,field):
            if not isinstance(keys,list) or not keys or any(models.get(k,{}).get('kind')!=kind for k in keys):
                raise ValueError(field)
        profiles=config['profiles']
        if set(profiles)!={'light','balanced','quality'}:raise ValueError('profiles')
        for name,spec in profiles.items():
            if not isinstance(spec['min_vram'],int) or spec['min_vram']<0:raise ValueError(name)
            check([spec['speech']],'speech',name)
            check(spec['translation'],'translation',name)
            if not any(not models[k].get('external_only') for k in spec['translation']):raise ValueError(name)
            for pair,order in spec['directions'].items():
                if not valid_direction(pair):raise ValueError(pair)
                check(order,'translation',pair)
        for spec in [config['auto'],*profiles.values()]:
            for field in ('label','description'):
                if len(spec[field])!=2 or not all(isinstance(x,str) and x for x in spec[field]):raise ValueError(field)
        if min(p['min_vram'] for p in profiles.values())!=0:raise ValueError('min_vram')
        check(config['speech_fallback'],'speech','speech_fallback')
        check([config['quick_pick']],'translation','quick_pick')
        for kind in ('speech','translation'):check(config['link_order'][kind],kind,kind)
        return config
    except (ValueError,KeyError,TypeError,AttributeError) as e:
        raise ValueError(f'{path.name} · {e}') from e

@lru_cache(None)
def policy():
    path=DATA/'recommendations.json'
    return read_policy(path if path.is_file() else APP/path.name)

def tier(mb):
    profiles=policy()['profiles']
    return max((k for k,p in profiles.items() if p['min_vram']<=mb),key=lambda k:profiles[k]['min_vram'])

def installed(root,prefs):
    return {key for key,item in inventory(prefs).items() if ready(root,item,prefs)}

def scheme(hw,prefs,available):
    """Compute the same set of choices for the UI, preparation and actual tracks."""
    mb=0 if prefs.get('device')=='cpu' else hw['mb']
    profile=prefs.get('profile',AUTO)
    automatic=profile==AUTO
    name=tier(mb) if automatic else profile
    rules=policy()['profiles']
    if name not in rules:raise ValueError('recommendations.json · '+str(name))
    spec=rules[name]
    models=catalog()
    speech=spec['speech']
    if automatic and speech not in available:
        speech=next((k for k in policy()['speech_fallback'] if k in available),speech)
    def pick(order):
        # Local-only weights are opt-in. Never fetch a second model merely to try a direction.
        candidates=[k for k in dict.fromkeys(order+spec['translation']) if k in models
                    and (not (models[k].get('optional') or models[k].get('external_only'))
                         or k in available and models[k]['min_vram']<=mb)]
        if automatic:
            local=[k for k in candidates if k in available]
            fitting=[k for k in local if models[k]['min_vram']<=mb]
            if local:return (fitting or sorted(local,key=lambda k:models[k]['min_vram']))[0]
        return candidates[0] if candidates else spec['translation'][0]
    default=pick([])
    choices={pair:pick(order) for pair,order in spec['directions'].items()}
    preferred={pair:order[0] for pair,order in spec['directions'].items()
               if order[0] in models and not models[order[0]].get('external_only')}
    return dict(tier=name,speech=speech,translation=default,directions=choices,preferred=preferred)

def selection(prefs,profile,source,target):
    manual=prefs.get('translation',AUTO)
    if manual!=AUTO:return manual
    pair=source+'>'+target
    rules=prefs.get('languages',{})
    for code in (pair,source):
        if rules.get(code,AUTO)!=AUTO:return rules[code]
    return profile['directions'].get(pair,profile['translation'])

def route(hw,prefs,lang,available,target='zh'):
    key=selection(prefs,scheme(hw,prefs,available),lang,target)
    if key in available:return key
    if key in prefs.get('external',{}):
        raise ValueError(ui('外部翻译模型已移动或变更，请在模型管理中重新关联。','Linked translation model moved or changed. Relink it in Models.'))
    raise ValueError(ui('所选翻译模型尚未就绪，请在「模型管理」中下载。','Download the selected translation model in Models.'))

def companion(source,language,target='zh'):
    stem=re.sub(r'\.(?:中文|zh(?:-[a-z]+)?|chi|chs|cht|zho|en|eng|ja|ko)$','',source.stem,flags=re.I)
    choices=[language] if language!='auto' else [l for l in LANGUAGES if l!=target]
    if 'zh' in choices:choices+=['zh-CN','zh-Hans','zh-Hant','zh-TW','chi','chs','cht','zho','中文']
    if 'en' in choices:choices+=['eng','en-US','en-GB']
    stems={stem+'.'+code for code in choices}
    if target!='zh' and language in ('zh','auto'):stems.add(stem)
    # One directory pass rather than hundreds of network probes per episode.
    names={name.casefold() for name in stems}
    try:
        found=[p for p in source.parent.iterdir() if p!=source and p.suffix.lower() in ('.srt','.vtt','.ass')
               and p.stem.casefold() in names and p.is_file()]
    except OSError:return None
    return found[0] if len(found)==1 else None

def save_preferences(root,data,prefs):
    out=dict(prefs)
    out['relative_models']={}
    for key,value in prefs.get('external',{}).items():
        if data==root/'data' and Path(value).is_relative_to(root):out['relative_models'][key]=str(Path(value).relative_to(root))
    if data==root/'data' and prefs.get('model_root') and Path(prefs['model_root']).is_relative_to(root):
        out['relative_root']=str(Path(prefs['model_root']).relative_to(root))
    else:out.pop('relative_root',None)
    write_json(data/'models.json',out,indent=2)

def settings(data=DATA):
    path=data/'models.json'
    default={'profile':AUTO,'translation':AUTO,'speech':AUTO,'language':AUTO,'languages':{},'source':AUTO,'custom':'','device':AUTO,'external':{},'local_models':{}}
    if path.exists():
        raw=json.loads(path.read_bytes())
        if not isinstance(raw,dict):raise ValueError('模型设置格式错误')
        default.update(raw)
    root=ROOT if data==DATA else data.parent
    def local(name):
        relative=Path(name)
        if relative.anchor or '..' in relative.parts:raise ValueError('Invalid relative model path')
        return str(root/relative)
    if default.get('relative_root'):default['model_root']=local(default.pop('relative_root'))
    for key,name in default.pop('relative_models',{}).items():
        if key not in default['external']:continue
        current=local(name)
        if current!=default['external'][key]:
            default['external'][key]=current
            item=inventory(default)[key]
            default.setdefault('external_checks',{})[key]={f['name']:linked_stamp(location(root,item,f,default),f) for f in item['files']}
    return default

def plan(prefs,hw,targets=None,available=()):
    if not isinstance(prefs.get('external',{}),dict):raise ValueError(ui('外部模型关联无效。','Invalid local model reference.'))
    models=inventory(prefs)
    if any(k not in models or not isinstance(v,str) or not Path(v).is_absolute() for k,v in prefs.get('external',{}).items()):
        raise ValueError(ui('外部模型关联无效。','Invalid local model reference.'))
    speech=prefs.get('speech',AUTO)
    if prefs.get('language',AUTO) not in (*LANGUAGES,AUTO):raise ValueError('未知原始语言')
    if prefs.get('device',AUTO) not in ('cpu',AUTO):raise ValueError('未知运行设备')
    for code,key in prefs.get('languages',{}).items():
        if code not in LANGUAGES and not valid_direction(code):raise ValueError('未知语言设置')
        if key!=AUTO and models.get(key,{}).get('kind')!='translation':raise ValueError('模型名称或类型不正确')
    profile=scheme(hw,prefs,available)
    result=[profile['speech'] if speech==AUTO else speech]
    source=prefs.get('language',AUTO)
    # An unknown source may change between files. Prepare one general model plus
    # linked alternatives and explicit rules for the requested output tracks.
    for target in targets or TARGET_LANGUAGES:
        if target not in TARGET_LANGUAGES:raise ValueError('Unknown translation target')
        for lang in ([source] if source!=AUTO else ['und',*LANGUAGES]):
            key=selection(prefs,profile,lang,target)
            if key not in result:result.append(key)
    if models.get(result[0],{}).get('kind')!='speech' or len(result)<2 or any(models.get(k,{}).get('kind')!='translation' for k in result[1:]):
        raise ValueError('模型名称或类型不正确')
    return result

def activate(root,data,prefs,hw=None,targets=None):
    selected=plan(prefs,hw or hardware(),targets,installed(root,prefs))
    prefs=dict(prefs)
    checks={}
    models=inventory(prefs)
    for key in prefs.get('external',{}):
        item=models[key]
        if key not in selected:
            # An unused external model must not prevent switching away from a missing file.
            checks[key]=prefs.get('external_checks',{}).get(key,{})
            if not checks[key] and ready(root,item,prefs):
                try:checks[key]={f['name']:linked_stamp(location(root,item,f,prefs),f) for f in item['files']}
                except OSError:pass
            continue
        checks[key]=verified_stamps(root,item,prefs) or {
            f['name']:linked_stamp(location(root,item,f,prefs),f) for f in item['files']}
    prefs['external_checks']=checks
    for key in selected:
        if not ready(root,models[key],prefs):raise ValueError('模型文件不完整，保留旧设置。')
    save_preferences(root,data,prefs)

def speech_model(root,hw,prefs):
    wanted=prefs.get('speech',AUTO)
    key=wanted if wanted!=AUTO else scheme(hw,prefs,installed(root,prefs))['speech']
    item=inventory(prefs)[key]
    if ready(root,item,prefs):return location(root,item,item['files'][0],prefs).parent,key
    if wanted in prefs.get('external',{}):
        raise ValueError(ui('外部听写模型已移动或变更，请在模型管理中重新关联。','Linked speech model moved or changed. Relink it in Models.'))
    raise ValueError('未找到所选识别模型，请先进入「模型管理」下载。')

def status(config=None):
    config=config or settings()
    hw=hardware()
    if not hw['mb']:hw['name']=ui(hw['name'],'No supported NVIDIA GPU detected')
    rows=[]
    for item in inventory(config).values():
        external=config.get('external',{}).get(item['id'])
        hint=ui(*item['description']) if item.get('description') else ''
        if item.get('external_only') and not external:continue
        size=sum(f['size'] for f in item['files'])
        try:missing=sum(f['size'] for f in item['files'] if not valid(location(ROOT,item,f,config),f,False))
        except OSError:missing=size
        if external and not ready(ROOT,item,config):missing=size
        rows.append(dict(id=item['id'],name=item['title'],kind=item['kind'],hint=hint,size=size,missing=missing,installed=(missing==0),
                         external=external,path=str(location(ROOT,item,item['files'][0],config) if item['kind']=='translation' else location(ROOT,item,item['files'][0],config).parent),
                         minimum=item.get('min_vram',0),recommended=item['id']==hw[item['kind']]))
    opts=[dict(id='auto',name=ui('自动选择可用站点','Automatic · try global sources first')),
          dict(id='global',name=ui('仅全球站点','Global sites only')),dict(id='cn',name=ui('仅中国大陆站点','Mainland China sites only'))]
    names={'hf':'Hugging Face','ms':'ModelScope','mirror':ui('HF Mirror（第三方）','HF Mirror (third party)')}
    opts+=[dict(id=r['id'],name=names.get(r['id'],r['name'])) for r in sources()]+[dict(id='custom',name=ui('自定义 HTTPS 地址','Custom HTTPS server'))]
    available={r['id'] for r in rows if r['installed']}
    profiles=policy()['profiles']
    def choices(device):
        result={}
        for name,spec in {AUTO:policy()['auto'],**profiles}.items():
            choice=scheme(hw,dict(config,profile=name,device=device),available)
            result[name]=dict(choice,label=ui(*spec['label']),description=ui(*spec['description']))
        return result
    emit(library=str(library(ROOT,config)),hw=hw,config=config,models=rows,sources=opts,
         schemes=choices(AUTO),cpuSchemes=choices('cpu'),quickPick=policy()['quick_pick'],
         languages=[dict(id=k,name=ui(v,i18n.LANGS[k])) for k,v in LANGUAGES.items()])

def apply(prefs,download_only,targets=None,*,local_only=False):
    hw=hardware()
    items=plan(prefs,hw,targets,installed(ROOT,prefs))
    if prefs.get('source')=='custom':
        item=catalog()['base']
        urls(item,item['files'][0],prefs,sources())
    models=inventory(prefs)
    for n,key in enumerate(items,1):
        # The explicit Verify button always reads the files. Saving an unchanged
        # selection uses the same verification records as task preparation.
        if not (local_only and download_only) and verified_stamps(ROOT,models[key],prefs):continue
        if local_only:
            verify_one(ROOT,key,prefs)
            continue
        def notify(label,done,total):
            emit(message=f'{n}/{len(items)}  '+label,done=done,total=total)
        ensure(ROOT,key,prefs,ROOT/'cache',notify=notify,on_transfer=emit_transfer)
    if not download_only:activate(ROOT,DATA,prefs,hw,targets)
    emit(complete=ui('已校验所选模型，当前设置未改变。','Models verified. Settings unchanged.') if download_only else ui('模型已就绪，新的选择将在下一批生效。','Saved. These models will be used for the next batch.'))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['status','save','apply','download','link','detach','folder','verify-one','download-one'])
    p.add_argument('request',nargs='?',type=Path)
    args=p.parse_args()
    if args.action=='status':return status(json.loads(args.request.read_bytes()) if args.request else None)
    prefs=json.loads(args.request.read_bytes())
    key=prefs.pop('path',None)
    targets=prefs.pop('targets',None)
    local_only=prefs.pop('local_only',False)
    if args.action=='save':
        plan(prefs,hardware(),targets,installed(ROOT,prefs))
        save_preferences(ROOT,DATA,prefs)
        emit(complete=ui('选择已保存。处理时只准备需要的文件。','Saved. Only files needed by the task will be prepared.'))
        return
    if args.action=='folder':
        if key and (not Path(key).is_absolute() or not Path(key).is_dir()):
            raise ValueError(ui('找不到所选路径。','Selected path not found.'))
        saved=settings()
        saved['model_root']=key or ''
        save_preferences(ROOT,DATA,saved)
        prefs['model_root']=key or ''
        return status(prefs)
    if args.action=='link':return status(link(prefs,key,hardware()))
    if args.action=='detach':return status(detach(prefs,key))
    if args.action in ('verify-one','download-one'):
        if args.action=='verify-one':verify_one(ROOT,key,prefs)
        else:ensure(ROOT,key,prefs,ROOT/'cache',notify=lambda label,n,t:emit(message=label,done=n,total=t),on_transfer=emit_transfer)
        emit(complete=inventory(prefs)[key]['title']+ui(' · 已校验',' · Verified'))
        return status(prefs)
    apply(prefs,args.action=='download',targets,local_only=local_only)

if __name__=='__main__':
    try:main()
    except Exception as e:
        emit(error=localized(str(e)[:450]) or type(e).__name__)
        sys.exit(1)
