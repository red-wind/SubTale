"""Prepare only the components and weights needed by this copy of SubTale."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile

import deploy
from deploy import ASSETS
import modelhub as hub
from i18n import ui, localized

ROOT = hub.ROOT


def runtime(root):
    # In-place upgrades may already have a complete 0.8/1.1 engine.
    if (root/'lib').is_dir() and (root/'cpu').is_dir() and (root/'.subkit').is_file():
        return root
    return root/'runtime'


def requirements(prefs, hw, speech, translation,targets=None,available=()):
    keys = hub.plan(prefs,hw,targets,available)
    groups = set()
    selected = []
    if speech:
        groups.update(('lib','vad'))
        selected.append(keys[0])
        if hw['cuda'] and prefs.get('device')!='cpu':
            groups.add('nvidia')
    if translation:
        selected.extend(keys[1:])
        groups.add('cpu')
        models=hub.inventory(prefs)
        if prefs.get('device')!='cpu' and any(hw['mb']>=max(2600,models[k]['min_vram']) for k in keys[1:]):
            groups.add('vulkan')
    return groups, selected


def _receipt(folder,rec):
    return folder/'.verified'/(rec['sha256']+'.json')


def _installed(folder,rec):
    try:
        rows=json.loads(_receipt(folder,rec).read_bytes())
        return bool(rows) and all((folder/name).stat().st_size==size for name,size in rows)
    except (OSError,TypeError,ValueError):return False


def pending(root,groups):
    folder=runtime(root)
    if root==folder:
        # Old installations have no archive receipts. Check the actual engine files.
        available={'cpu':(root/'cpu/llama-server.exe').is_file(),
                   'vulkan':(root/'vulkan/llama-server.exe').is_file(),
                   'vad':(root/'lib/subkit_vad.py').is_file(),
                   'lib':(root/'lib/faster_whisper/__init__.py').is_file() and
                         any((root/'lib/imageio_ffmpeg/binaries').glob('ffmpeg-*.exe')),
                   'nvidia':any((root/'lib/nvidia').glob('*/bin/*.dll'))}
        groups={g for g in groups if not available.get(g)}
    return [r for r in ASSETS if r['group'] in groups and not _installed(folder,r)]


def _unpack(archive,folder,rec):
    group=rec['group']
    base=folder/('lib' if group in ('lib','nvidia','vad') else group)
    if not base.resolve().is_relative_to(folder.resolve()):raise ValueError('Invalid runtime folder')
    if group=='vad':
        deploy.install_detector(archive,base)
        names=['subkit_vad.py','faster_whisper/assets/silero_vad.onnx','subkit_vad.LICENSE']
    else:
        with zipfile.ZipFile(archive) as z:
            names=[e.filename for e in z.infolist() if not e.is_dir()]
        deploy.unpack(archive,base)
    hub.write_json(_receipt(folder,rec),[[str((base/name).relative_to(folder)),(base/name).stat().st_size] for name in names])


def prepare_components(root,groups,online=True,notify=lambda *args:None):
    folder=runtime(root)
    todo=pending(root,groups)
    cache=root/'cache'
    folder.mkdir(parents=True,exist_ok=True)
    total=sum(r['size'] for r in todo)
    done=0
    for rec in todo:
        archive=cache/rec['name']
        label=ui('准备运行组件','Preparing components')+' · '+rec['name'].split('-')[0]
        notify(label,done,total)
        hub.fetch(rec,archive,[rec['url']] if online else [],
                  lambda name,n:notify(label,done+n,total))
        _unpack(archive,folder,rec)
        done+=rec['size']
        notify(label,done,total)
    if 'lib' in groups:
        hub.write_json(folder/'gpu.enabled',1 if 'nvidia' in groups else 0)


def remaining(path, record):
    try:
        size=path.with_name(path.name+'.part').stat().st_size
        if 0<size<record['size']:return record['size']-size
    except OSError:pass
    return record['size']


def inspect(root,prefs,hw,speech,translation,targets=None):
    groups,keys=requirements(prefs,hw,speech,translation,targets,hub.installed(root,prefs))
    models=hub.inventory(prefs)
    todo=pending(root,groups)
    needed=sum(remaining(root/'cache'/r['name'],r) for r in todo if not hub.valid(root/'cache'/r['name'],r,False))
    unchecked=[]
    for key in keys:
        item=models[key]
        if hub.verified_stamps(root,item,prefs):continue
        if key in prefs.get('external',{}) and not hub.ready(root,item,prefs):
            raise ValueError(ui('外部模型已移动，请在模型管理中重新关联。','Relink the missing model in Models.'))
        unchecked.append(key)
        for f in item['files']:
            if not hub.valid(hub.location(root,item,f,prefs),f,False) and not hub.valid(hub.cache_file(root/'cache',item,f),f,False):
                needed+=remaining(hub.location(root,item,f,prefs),f)
    expected='1' if 'nvidia' in groups else '0'
    flag=runtime(root)/'gpu.enabled'
    device_ok=not speech or (flag.is_file() and flag.read_bytes().strip()==expected.encode())
    return dict(groups=sorted(groups),keys=unchecked,needed=needed,
                ready=not todo and not unchecked and device_ok,
                selected=' / '.join(models[k]['title'] for k in keys))


def prepare(root,prefs,hw,info,notify):
    folder=runtime(root)
    folder.mkdir(parents=True,exist_ok=True)
    with hub.transfer_lock(folder/'prepare'):
        prepare_components(root,set(info['groups']),notify=notify)
        data=hub.DATA if root==hub.ROOT else root/'data'
        for key in info['keys']:
            hub.ensure(root,key,prefs,root/'cache',notify=notify)
        if not (data/'models.json').exists():
            hub.save_preferences(root,data,prefs)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=('inspect','prepare','add-links','remove-links'))
    p.add_argument('--speech',action='store_true')
    p.add_argument('--speakers',action='store_true')
    p.add_argument('--translation',action='store_true')
    p.add_argument('--target',action='append',choices=hub.TARGET_LANGUAGES)
    args=p.parse_args()
    if args.command.endswith('-links'):
        deploy.links(ROOT,args.command=='remove-links')
        hub.emit(ready=True)
        return
    for sub in ('data','models/whisper','models/translation','cache','logs','runtime'):
        (ROOT/sub).mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryFile(dir=ROOT/'data'):pass
    prefs=hub.settings()
    hw=hub.hardware()
    def plan():
        info=inspect(ROOT,prefs,hw,args.speech,args.translation,args.target)
        if args.speakers:
            import voices
            if not hub.valid(voices.location(ROOT),voices.FILE):
                info['needed']+=remaining(voices.location(ROOT),voices.FILE)
                info['ready']=False
                info['selected']+=' / WeSpeaker'
        return info
    info=plan()
    if args.command=='prepare':
        def report(message,done,total):
            hub.emit(message=message,done=done,total=total)
        prepare(ROOT,prefs,hw,info,report)
        if args.speakers:
            import voices
            voices.prepare(ROOT,prefs,report)
        info=plan()
    hub.emit(**info)


if __name__=='__main__':
    try:main()
    except Exception as e:
        hub.emit(error=ui('请把整个文件夹移到有写入权限的位置。','Move the entire folder to a writable location.')
                 if isinstance(e,PermissionError) else localized(str(e)[:420]) or type(e).__name__)
        sys.exit(1)
