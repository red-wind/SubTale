"""Build the Windows x64 installer from the repository root or any working directory."""
import argparse
import hashlib
import shutil
import subprocess
import zipfile
from pathlib import Path
from urllib.request import urlopen

source = Path(__file__).resolve().parent
base = source.parent / 'work/build'
runtime = base.parent / 'python.zip'
out = source.parent / 'dist'
release = out / 'SubTale-win-x64.zip'
runtime_url = 'https://www.python.org/ftp/python/3.14.5/python-3.14.5-embed-amd64.zip'
runtime_hash = 'ba6bd811c4eedb19195cf275770ef127e893d63701e24152606e2cb76f6d876a'

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fetch-runtime', action='store_true',
                    help='Download the pinned Python runtime from python.org if missing')
args = parser.parse_args()
base.mkdir(parents=True, exist_ok=True)
out.mkdir(exist_ok=True)
if not runtime.is_file() and args.fetch_runtime:
    with urlopen(runtime_url, timeout=90) as response:
        payload = response.read(16 * 1024 * 1024)
    if hashlib.sha256(payload).hexdigest() != runtime_hash:
        raise SystemExit('Unexpected Python archive. Nothing was installed.')
    with runtime.open('xb') as f:
        f.write(payload)
if not runtime.is_file():
    raise SystemExit('Run with --fetch-runtime or save this file as work/python.zip: ' + runtime_url)
if hashlib.sha256(runtime.read_bytes()).hexdigest() != runtime_hash:
    raise SystemExit('work/python.zip failed SHA-256 verification.')

subprocess.run([shutil.which('pwsh') or 'powershell.exe','-NoProfile','-File',source/'compile.ps1','-OutputFolder',base,'-Verify'],check=True)
with zipfile.ZipFile(release,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as bundle:
    files = (
        'app/accuracy.py','app/subtitles.py','app/sources.py','app/voices.py','app/checkpoint.py',
        'app/compat.py', 'app/deploy.py', 'app/engine.py', 'app/i18n.py', 'app/modelhub.py', 'app/recommendations.json',
        'app/recognize.py', 'app/story.py', 'app/breaks.py', 'app/proof.py', 'app/assets.json', 'app/catalog.json', 'app/languages.json',
        'model-sources.json', 'app/portable.py',
        '使用说明.txt', 'Guide.txt',
    )
    for folder in ('runtime','models/whisper','models/translation','data','logs','cache'):
        bundle.mkdir('SubTale/'+folder+'/')
    for filename in files:
        file = source / filename
        raw=file.read_bytes()
        if file.suffix in ('.txt','.cmd'):
            raw=file.read_text(encoding='utf8').replace('\n','\r\n').encode('utf-8-sig' if file.suffix=='.txt' else 'utf8')
        bundle.writestr('SubTale/'+file.relative_to(source).as_posix(),raw)
    for notice in ('LICENSE','THIRD_PARTY.md'):
        bundle.write(source.parent/notice,'SubTale/'+notice)
    bundle.write(base/'SubTale.exe','SubTale/SubTale.exe')
    bundle.write(base/'UpdateHost.exe','SubTale/app/UpdateHost.exe')
    with zipfile.ZipFile(runtime) as packed:
        for name in packed.namelist():
            data=packed.read(name)
            if name=='python314._pth':data=b'python314.zip\r\n.\r\n../app\r\n../runtime/lib\r\n../lib\r\n'
            bundle.writestr('SubTale/python/'+name,data)
for image in ('home','queue','english'):
    (out/('SubTale-'+image+'.png')).write_bytes((base/(image+'.png')).read_bytes())
h=hashlib.sha256(release.read_bytes()).hexdigest()
release.with_suffix('.zip.sha256').write_text(h+'  '+release.name+'\n',encoding='ascii')
print(release.name,release.stat().st_size,h)
