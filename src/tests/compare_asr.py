"""Compare the unmodified batch engine, the app, or a saved transcription on the same audio.
Use --batch with the trusted local subtitle_batch.py. --media runs both audio
alignment paths. All intermediate files stay in an isolated temporary folder.
The report contains only counts and timing metrics. This is a consistency test, not a human quality score.
"""
from pathlib import Path
import argparse, hashlib, wave, difflib, importlib.util, json, os, re, shutil, subprocess, sys, tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import engine

def millis(t):
    h,m,s,ms=map(int,re.split('[:,]',t))
    return ((h*60+m)*60+s)*1000+ms

def metrics(ref, result):
    def spans(rows):
        return [(millis(t.split()[0]),millis(t.split()[2])) for _,t,_ in rows]
    def tokens(rows):
        return re.findall(r"[\u3400-\u9fff]|[a-z0-9']+|[^\W\d_a-z\u3400-\u9fff]",' '.join(r[2] for r in rows).casefold())
    a,b=spans(ref),spans(result)
    w1,w2=tokens(ref),tokens(result)
    if not a or not b:raise ValueError('Cannot compare empty subtitle files')
    seq=difflib.SequenceMatcher(None,w1,w2,autojunk=False)
    # A 100 s caption covering a whole minute is not evidence for every one of its cues.
    covered=sum(any(x-350 <= (left+right)/2 <= y+350 and y-x<=max(8000,(right-left)*2) for x,y in b) for left,right in a)
    return dict(reference=len(a),actual=len(b),matched_midpoints=covered,
                exact_times=a==b,exact_text=[x[2] for x in ref]==[x[2] for x in result],
                first_delta_ms=b[0][0]-a[0][0],last_delta_ms=b[-1][1]-a[-1][1],
                words=[len(w1),len(w2)],token_similarity=round(seq.ratio(),4))

def acceptable(s,strict=False):
    if strict:return s['exact_times'] and s['exact_text']
    # Same-engine consistency. A portable fallback can be benchmarked here but
    # should not be presented as equivalent unless it meets the same bar.
    return (s['matched_midpoints']>=.95*s['reference'] and s['token_similarity']>=.93
            and .90*s['reference']<=s['actual']<=1.10*s['reference']
            and abs(s['first_delta_ms'])<=2000 and abs(s['last_delta_ms'])<=2000)

def pcm_hash(wav):
    digest=hashlib.sha256()
    with wave.open(str(wav),'rb') as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(16000,1,2):
            raise ValueError('Expected 16 kHz mono PCM')
        while chunk:=f.readframes(65536):digest.update(chunk)
    return digest.digest()

def check(args):
    home=args.app.resolve()
    with tempfile.TemporaryDirectory(prefix='subkit-compare-') as tmp:
        folder=Path(tmp)
        audio_match=None
        if args.media:
            engine.ROOT=home
            engine.RUNTIME=engine.portable.runtime(home)
            aligned=folder/'aligned.wav'
            engine.align_audio(args.media.resolve(),aligned)
        else:aligned=args.wav
        if args.batch:
            spec=importlib.util.spec_from_file_location('batch_reference',args.batch.resolve())
            old=importlib.util.module_from_spec(spec)
            sys.modules[spec.name]=old
            spec.loader.exec_module(old)
            wav=folder/'audio-000001.wav'
            if args.media:
                if not shutil.which('ffmpeg') and not old.FFMPEG_FALLBACK.exists():
                    old.FFMPEG_FALLBACK=engine.ffmpeg()
                old.align_audio(args.media.resolve(),wav)
                audio_match=pcm_hash(wav)==pcm_hash(aligned)
            else:shutil.copyfile(aligned,wav)
            old.recognize_batch([wav],folder,args.language,lambda _:None)
            ref=engine.read_srt(wav.with_suffix('.srt'))
        else:
            ref=engine.read_srt(args.baseline)
        if args.result:
            candidate=args.result
        else:
            if args.desktop and not args.media:raise ValueError('--desktop requires --media')
            # Never create output beside the user's video. An isolated source copy also
            # prevents unrelated sidecars or previously generated subtitles affecting the run.
            media=folder/('sample'+(args.media.suffix if args.desktop else '.wav'))
            shutil.copyfile(args.media if args.desktop else aligned,media)
            data=folder/'data'
            data.mkdir()
            (data/'models.json').write_text(json.dumps(dict(speech='large-v2',language=args.input_language)),encoding='utf8')
            cli=['--mode','en','--naming','language',media]
            if args.desktop:
                request=folder/'input.json'
                request.write_text(json.dumps(dict(files=[str(media)],mode='en',naming='title',batch_size=5,
                    original='none',extra='',captions='smart',audio_track=1,
                    options=dict(sample=False,resync=False,auto_audio=True,use_tracks=True,resume=True,
                                 relisten=False,speakers=False,format='srt'))),encoding='utf8')
                cli=['--job',request]
            p=subprocess.run([home/'python/python.exe','-B','-X','utf8',home/'app/engine.py',*cli],
                 env=dict(os.environ,SUBTALE_DATA=str(data),SUBTALE_UI='en'),capture_output=True,encoding='utf8',timeout=600)
            if p.returncode:raise RuntimeError(p.stderr[-350:] or p.stdout[-450:])
            candidate=media.with_suffix('.srt' if args.desktop else '.'+args.language+'.srt')
        stats=metrics(ref,engine.read_srt(candidate))
        if audio_match is not None:stats['identical_pcm']=audio_match
        stats['passed']=audio_match is not False and acceptable(stats,args.exact)
        print(json.dumps(stats))
        return 0 if stats['passed'] else 1

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--app',type=Path,default=Path(__file__).resolve().parents[2]/'outputs/SubTale')
    src=ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--batch',type=Path)
    src.add_argument('--baseline',type=Path)
    ap.add_argument('--result',type=Path)
    audio=ap.add_mutually_exclusive_group()
    audio.add_argument('--wav',type=Path)
    audio.add_argument('--media',type=Path,help='Read original video or audio without writing beside it')
    ap.add_argument('--language',default='en')
    ap.add_argument('--input-language',default='auto')
    ap.add_argument('--desktop',action='store_true',help='Copy the original media to a temp folder and exercise the default desktop transcription job')
    ap.add_argument('--exact',action='store_true')
    args=ap.parse_args()
    if (args.batch or not args.result) and not (args.wav or args.media):ap.error('--media or --wav required for audio comparison')
    sys.exit(check(args))
