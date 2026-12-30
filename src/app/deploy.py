"""User-scoped setup. A cache is optional and is always checked against the lockfile."""
from pathlib import Path
from urllib.request import Request, urlopen
import argparse, hashlib, json, os, shutil, subprocess, sys, time, zipfile, tempfile
from http.client import HTTPException
import modelhub as hub
from i18n import ui, localized

ROOT=Path(__file__).resolve().parent.parent
ASSETS=json.loads((ROOT/'app'/'assets.json').read_bytes())
MARKER='subkit-user-01'
def digest(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def matches(path,record):
    return path.is_file() and path.stat().st_size==record['size'] and digest(path)==record['sha256']

def obtain(rec,cache,online):
    target=cache/rec['name']
    if matches(target,rec):return target
    if not online: raise ValueError(ui('离线缓存缺失或校验不符，请重新准备此文件 ','Offline cache missing or corrupt · ')+target.name)
    if target.exists(): raise ValueError(ui('缓存校验失败，请先移走损坏的文件再重试 ','Move the corrupted file out of the cache and retry · ')+str(target))
    cache.mkdir(exist_ok=True,parents=True)
    part=target.with_name(target.name+'.part')
    for attempt in range(4):
        try:
            offset=part.stat().st_size if part.exists() else 0
            if offset==rec['size'] and matches(part,rec):
                part.replace(target)
                return target
            if offset>=rec['size']:offset=0
            request=Request(rec['url'],headers={'Range':f'bytes={offset}-'} if offset else {})
            with urlopen(request,timeout=90) as stream:
                if stream.status!=206:offset=0
                elif not stream.headers.get('Content-Range','').startswith(f'bytes {offset}-'):
                    raise ValueError(ui('不支持断点续传，请重新下载 ','Resume unavailable. Download again · ')+part.name)
                tick=0
                with part.open('ab' if offset else 'wb') as output:
                    while block:=stream.read(1024*1024):
                        offset+=len(block)
                        if offset>rec['size']:raise ValueError(ui('文件大小不符 ','Incorrect length · ')+part.name)
                        output.write(block)
                        if time.time()-tick>1:
                            tick=time.time()
                            print('\r  '+ui('下载 ','Downloading ')+f'{offset/rec["size"]:5.1%}    {offset//1000000} / {rec["size"]//1000000} MB    ',end='',flush=True)
            print()
            if offset<rec['size']:raise OSError('下载中断')
            if not matches(part,rec):raise ValueError(ui('文件未通过完整性校验 ','Checksum failed · ')+part.name)
            part.replace(target)
            return target
        except (OSError,HTTPException) as e:
            if attempt==3:raise RuntimeError(target.name+ui(' 无法下载，可重试或使用离线缓存。',' failed. Retry or use an offline cache. ')+str(e)) from e
            print(ui('连接暂时中断，正在重试…','Connection lost. Retrying…'))
            time.sleep(2**attempt)

def install_detector(file,lib):
    # Extract just the detector from the verified distribution, never replace
    # the transcription implementation or the currently installed package.
    with zipfile.ZipFile(file) as archive:
        for src,out in [('faster_whisper/vad.py','subkit_vad.py'),
                        ('faster_whisper/assets/silero_vad.onnx','faster_whisper/assets/silero_vad.onnx'),
                        ('faster_whisper-0.10.1.dist-info/LICENSE','subkit_vad.LICENSE')]:
            dest=lib/out
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(archive.read(src))

def unpack(file,dest):
    with zipfile.ZipFile(file) as archive:
        for name in archive.namelist():
            if not (dest/name).resolve().is_relative_to(dest.resolve()) or ':' in name:
                raise ValueError('压缩包路径异常')
        archive.extractall(dest)

def launcher(root):
    # In-place upgrades must keep the target of existing desktop and Send To shortcuts.
    current = root/'SubTale.exe'
    legacy = root/'SubKit.exe'
    return legacy if not current.exists() and legacy.is_file() else current

def default_folder(local):
    current = local/'SubTale'
    legacy = local/'SubKit'
    if not current.exists() and (legacy/'SubKit.exe').is_file():
        try:
            if (legacy/'.subkit').read_text(encoding='utf8').strip()==MARKER:
                return legacy
        except (OSError, UnicodeError):
            pass
    return current

def check_root(path):
    if path.exists() and any(path.iterdir()):
        marker=path/'.subkit'
        if not marker.is_file() or marker.read_text(encoding='utf8')!=MARKER:
            raise ValueError('请选择一个空目录或原软件安装目录。')
    if path==ROOT or path in ROOT.parents or ROOT in path.parents:
        raise ValueError('安装源和目标不能重叠。')

def install_plan(args,root,hw):
    prefs=hub.settings(root/'data') if not args.prepare else hub.settings(ROOT/'data')
    if args.profile in hub.policy()['profiles']:
        prefs.update(profile=args.profile,speech='auto',translation='auto')
    if args.source:
        prefs['source']=args.source
    if args.custom:
        prefs.update(source='custom',custom=args.custom)
    if args.cpu:prefs['device']='cpu'
    if args.gpu:prefs['device']='auto'
    if args.local_models:
        if args.prepare:raise ValueError(ui('缓存准备无需关联外部模型。','Link models during installation only.'))
        found={}
        for folder in args.local_models:
            found.update(hub.discover(folder,lambda title:print(ui('校验本机模型 · ','Verifying local model · ')+title,flush=True)))
        hub.import_choices(prefs,found,hw)
    keys=hub.plan(prefs,hw,available=hub.installed(root,prefs))
    if args.prepare and args.profile=='auto':keys=[k for k,m in hub.catalog().items() if not m.get('external_only')]
    return prefs,keys

def links(root,remove=False):
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    code="""
$ErrorActionPreference='Stop'
$w=New-Object -ComObject WScript.Shell
foreach($location in 'Desktop','SendTo') {
 $path=Join-Path $w.SpecialFolders.Item($location) $env:SUBTALE_SHORTCUT
 $lnk=$w.CreateShortcut($path)
 if ($env:SUBTALE_UNLINK -eq '1') {
    if ($lnk.TargetPath -eq $env:SUBTALE_EXE -and (Test-Path -LiteralPath $path)) {Remove-Item -LiteralPath $path}
 } else {
    if ((Test-Path -LiteralPath $path) -and ($lnk.TargetPath -ne $env:SUBTALE_EXE)) {throw 'Shortcut already exists'}
    $lnk.TargetPath=$env:SUBTALE_EXE
    $lnk.WorkingDirectory=Split-Path -Parent $env:SUBTALE_EXE
    $lnk.Description=$env:SUBTALE_TITLE
    $lnk.Save()
 }
}"""
    for name in (['SubTale.lnk','SubKit.lnk','字幕小助手.lnk'] if remove else ['SubTale.lnk']):
        subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',code],env=dict(os.environ,SUBTALE_EXE=str(launcher(root)),SUBTALE_UNLINK='1' if remove else '0',SUBTALE_SHORTCUT=name,SUBTALE_TITLE=ui('本地批量生成与修复字幕','Generate and repair subtitles locally')),check=True)

def install(args):
    root=args.target.resolve()
    cache=args.cache.resolve()
    if args.unlink:
        if not (ROOT/'.subkit').is_file():raise ValueError('请在已经安装的目录运行。')
        links(ROOT,True)
        print(ui('已移除本软件的桌面和发送到快捷方式。关闭此窗口后可手动删除本安装目录。','Shortcuts removed. You can delete the installation folder after closing this window.'))
        return
    hw=hub.hardware()
    if not args.prepare:check_root(root)
    prefs,keys=install_plan(args,root,hw)
    gpu=not args.cpu and (args.prepare or args.gpu or hw['cuda'])
    items=[i for i in ASSETS if gpu or i['group']!='nvidia']
    print(ui('已选模型  ','Selected models  ')+' / '.join(hub.inventory(prefs)[key]['title'] for key in keys))
    if args.local_models:
        for key in keys:
            print('  '+hub.inventory(prefs)[key]['title']+' · '+prefs['external'].get(key,ui('从缓存或网络补齐','From cache or download')))
        if args.choose and input(ui('  回车确认，输入 Q 退出  ','  Press Enter to continue or Q to exit  ')).strip().lower()=='q':return
    if not args.prepare:
        if cache==root or cache.is_relative_to(root) or root.is_relative_to(cache):
            raise ValueError('缓存目录与安装目录应分开。')
        root.mkdir(parents=True,exist_ok=True)
        (root/'.subkit').write_text(MARKER,encoding='utf8')
        print(ui('安装目录  ','Install folder  ')+str(root))
        print(ui('加速方式  ','Device  ')+(ui('优先使用 NVIDIA 显卡','Prefer NVIDIA GPU') if gpu else ui('CPU 识别','CPU speech recognition')))
        if not (Path(os.environ['SystemRoot'])/'System32/msvcp140.dll').is_file():
            raise RuntimeError('缺少 Microsoft VC++ x64 运行库，请安装 https://aka.ms/vs/17/release/vc_redist.x64.exe 后重试。')
    print(ui('缓存目录  ','Cache folder  ')+str(cache))
    download=cache if args.prepare else root/'downloads'
    if not args.prepare:
        need=sum(f['size'] for k in keys for f in hub.inventory(prefs)[k]['files']
                 if not hub.valid(hub.location(root,hub.inventory(prefs)[k],f,prefs),f,False))
        print(ui('本机还缺少的模型文件  ','Model files to prepare  ')+f'{need/1e9:.2f} GB')
        need+=(5 if gpu else 1.5)*10**9
        if shutil.disk_usage(root).free < need:
            raise ValueError(ui(f'可用空间不足，请至少预留 {need/1e9:.1f} GB。',f'Free at least {need/1e9:.1f} GB to continue.'))
    for n,item in enumerate(items,1):
        group,name=item['group'],item['name']
        print(f'[{n}/{len(items)}] {name}',flush=True)
        if (cache/name).is_file():
            src=obtain(item,cache,False)
        else:
            src=obtain(item,download,not args.offline)
        if args.prepare:continue
        if group=='vad':install_detector(src,root/'lib')
        else:unpack(src,root/('lib' if group in ('lib','nvidia') else group))
        if src.parent==download:src.unlink()
    def show(label,n,total):
        print(f'\r  {label}   {n/total:5.1%}    ',end='\n' if n==total else '',flush=True)
    for key in keys:
        hub.ensure(root,key,prefs,cache,not args.offline,args.prepare,show,ROOT if args.prepare else root)
    if args.prepare:
        print(ui('本地缓存已完整校验，离线安装时保留 cache 目录。','Cache verified. Keep the cache folder for offline setup.'))
        return
    for directory in ('python','app'):
        shutil.copytree(ROOT/directory,root/directory,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copyfile(ROOT/'SubTale.exe',launcher(root))
    for name in ('LICENSE','THIRD_PARTY.md','使用说明.txt','移除快捷方式.cmd','Guide.txt','Remove shortcuts.cmd'):
        shutil.copyfile(ROOT/name,root/name)
    if not (root/'model-sources.json').exists():
        shutil.copyfile(ROOT/'model-sources.json',root/'model-sources.json')
    (root/'gpu.enabled').write_text('1' if gpu else '0',encoding='ascii')
    print(ui('正在验证 FFmpeg、识别引擎和翻译引擎…','Checking FFmpeg and both engines…'),flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp)/'models.json').write_text(json.dumps(prefs),encoding='utf8')
        subprocess.run([root/'python/python.exe','-X','utf8',root/'app/engine.py','--check'],cwd=root,check=True,env=dict(os.environ,SUBTALE_CHECK_DATA=tmp))
    hub.activate(root,root/'data',prefs,hw)
    if not (root/'data/ui.txt').exists():
        (root/'data/ui.txt').write_text(args.ui or 'auto',encoding='ascii')
    if not args.no_links:
        try: links(root)
        except (OSError,subprocess.CalledProcessError):
            print(ui('快捷方式创建失败。可直接打开下方的程序，已安装的模型无需重下。','Shortcuts unavailable. Use the path below.'))
    print(ui('安装成功。可启动 ','Installed. Open ')+str(launcher(root)))

def main():
    profiles=hub.policy()['profiles']
    p=argparse.ArgumentParser()
    for switch in ('prepare','offline','no-links','cpu','gpu','unlink','choose'):
        p.add_argument('--'+switch,action='store_true')
    p.add_argument('--target',type=Path,default=default_folder(Path(os.environ.get('LOCALAPPDATA',str(ROOT.parent)))))
    p.add_argument('--cache',type=Path,default=ROOT/'cache')
    p.add_argument('--profile',choices=['auto',*profiles],default='auto')
    p.add_argument('--source')
    p.add_argument('--custom')
    p.add_argument('--ui',choices=['auto','zh','zh-Hant','en','ja','ko'])
    p.add_argument('--local-models',type=Path,action='append')
    args=p.parse_args()
    if args.ui:os.environ['SUBTALE_UI']=args.ui
    if args.choose:
        print(ui('\n  SubTale  ·  本机安装\n','\n  SubTale  ·  Windows setup\n'))
        hw=hub.hardware()
        rec=' + '.join(hub.catalog()[hw[k]]['title'] for k in ('speech','translation'))
        print(ui('  当前设备  ','  Hardware  ')+(hw['name']+f" · {hw['mb']/1024:.1f} GB" if hw['mb'] else 'CPU'))
        print(ui('  新装推荐  ','  Recommended for new installs  ')+rec)
        print(ui('  安装时会下载缺少的组件和模型，添加桌面和发送到快捷方式。详见使用说明.txt。',
                 '  Setup downloads missing components and models and adds Desktop and Send To shortcuts. See Guide.txt.'))
        print(ui('\n  默认目录  ','\n  Default folder  ')+str(args.target))
        choice=input(ui('\n  回车使用默认目录，输入其他路径可换盘，输入 Q 退出  ','\n  Enter for default, type another folder, or Q to exit  ')).strip().strip('"')
        if choice.casefold()=='q':return
        if choice:args.target=Path(choice)
        offers=[]
        for n,spec in enumerate(profiles.values(),1):
            size=sum(f['size'] for key in (spec['speech'],spec['translation'][0]) for f in hub.catalog()[key]['files'])
            offers.append(f"{n} {ui(*spec['label'])} {size/1e9:.2f} GB")
        print('   '.join(offers)+ui('   4 使用已有模型','   4 Link existing models'))
        profile=input(ui('  回车使用推荐或现有选择，也可输入 1/2/3/4  ','  Enter to use recommended or previous settings, or choose 1/2/3/4  ')).strip()
        if profile not in ('','1','2','3','4'):raise ValueError('组合编号不正确')
        if profile=='4':
            folder=input(ui('  输入或拖入已有模型目录，将检查子文件夹  ','  Enter or drop a model folder. Subfolders will be searched  ')).strip().strip('"')
            if not folder:raise ValueError(ui('未选择模型目录。','No folder selected.'))
            args.local_models=[Path(folder)]
        elif profile:args.profile=list(profiles)[int(profile)-1]
        src=input(ui('  模型站点  回车默认，1 仅中国大陆，2 仅全球站点，3 自定义 HTTPS 地址  ',
                     '  Model sites  Enter for default, 1 Mainland China only, 2 Global only, 3 Custom HTTPS  ')).strip()
        if src not in ('','1','2','3'):raise ValueError('来源编号不正确')
        if src=='3':
            args.custom=input(ui('  镜像根地址或模板  ','  Base URL or template  ')).strip()
            if not args.custom:raise ValueError('请提供地址')
        elif src:args.source='cn' if src=='1' else 'global'
    install(args)

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print(ui('\n已取消，重新运行可继续下载。','\nCancelled. Run setup again to resume.'));sys.exit(2)
    except Exception as exc:
        print(ui('\n未完成安装   ','\nSetup incomplete   ')+localized(str(exc)))
        print(ui('请检查网络、剩余磁盘空间和目录写入权限，关闭运行中的 SubTale 后重试。','Check connectivity, disk space and write permissions. Close SubTale and retry.'))
        sys.exit(1)
