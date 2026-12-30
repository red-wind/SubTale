"""Durable, per-input work. No path from a checkpoint is executed or used for output."""
from pathlib import Path
import time,hashlib,json,os,tempfile,re

def digest(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,default=str,separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()

def identity(path):
    p=Path(path)
    st=p.stat()
    with p.open('rb') as f:
        data=f.read(65536)
        if st.st_size>65536:
            f.seek(max(65536,st.st_size-65536))
            data+=f.read()
    return [str(p.resolve()),st.st_size,st.st_mtime_ns,hashlib.sha256(data).hexdigest()]

def prune(data):
    base=data/'resume'
    if not base.is_dir():return
    for p in base.iterdir():
        try:
            if re.fullmatch(r'[0-9a-f]{64}-[a-zA-Z-]+(?:\.json|\.[\w-]+\.tmp)',p.name) and time.time()-p.stat().st_mtime>7*86400:p.unlink()
        except OSError:pass

class Resume:
    def __init__(self,data,source,settings):
        self.folder=Path(data)/'resume'
        self.key=digest(['subtale-3',identity(source),settings])
    def path(self,part):
        if not re.fullmatch('[a-zA-Z-]+',part):raise ValueError('Invalid phase')
        return self.folder/(self.key+'-'+part+'.json')
    def read(self,part,context):
        try:
            record=json.loads(self.path(part).read_bytes())
            if record['context']==digest(context) and record['hash']==digest(record['content']):
                return record['content']
        except (ValueError,TypeError,KeyError,OSError):pass
        return None
    def write(self,part,context,content):
        self.folder.mkdir(exist_ok=True,parents=True)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=self.folder,prefix=self.path(part).stem+'.',suffix='.tmp',delete=False,mode='w',encoding='utf8') as f:
                tmp=Path(f.name)
                json.dump(dict(context=digest(context),hash=digest(content),content=content),f,ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,self.path(part))
        finally:
            if tmp:tmp.unlink(missing_ok=True)
    def clear(self):
        for p in self.folder.glob(self.key+'-*.json'):
            try:p.unlink()
            except OSError:pass
