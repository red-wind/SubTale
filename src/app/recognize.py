"""Whisper worker. One load per batch, and a process boundary before translation."""
from pathlib import Path
import json, os, sys, time, wave
from breaks import speech_groups
from portable import runtime
ROOT=runtime(Path(__file__).resolve().parents[1])
os.environ.update(HF_HUB_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",OMP_NUM_THREADS="4")
DLL_HANDLES=[]
def setup():
    if (ROOT/'gpu.enabled').is_file() and (ROOT/'gpu.enabled').read_text().strip()=='1':
        dirs=list((ROOT/'lib/nvidia').glob('*/bin'))
        os.environ['PATH']=os.pathsep.join([str(d) for d in dirs]+[os.environ['PATH']])
        for d in dirs: DLL_HANDLES.append(os.add_dll_directory(str(d)))
    from faster_whisper import WhisperModel
    return WhisperModel

def stamp(t):
    seconds,ms=divmod(max(0,round(t*1000)),1000)
    mins,seconds=divmod(seconds,60)
    hours,mins=divmod(mins,60)
    return f'{hours:02}:{mins:02}:{seconds:02},{ms:03}'

def speech_audio(path):
    """Retain the legacy 96 ms detection window and the original timeline."""
    import numpy as np
    import subkit_vad
    with wave.open(str(path),'rb') as wav:
        if (wav.getframerate(),wav.getnchannels(),wav.getsampwidth())!=(16000,1,2):
            raise ValueError('Expected 16 kHz mono PCM')
        pcm=np.frombuffer(wav.readframes(wav.getnframes()),dtype='<i2').astype('float32')
    pcm*=1/32768
    chunks=subkit_vad.get_speech_timestamps(pcm,threshold=.55,min_speech_duration_ms=250,
        min_silence_duration_ms=3000,speech_pad_ms=900,window_size_samples=1536)
    if not chunks:
        # Very short or isolated utterances can fall below the minimum duration.
        from faster_whisper.vad import get_speech_timestamps
        chunks=get_speech_timestamps(pcm,threshold=.45,min_silence_duration_ms=2000,speech_pad_ms=900)
    return subkit_vad.collect_chunks(pcm,chunks),chunks,len(pcm)/16000

def transcribe(model,path,language,probe):
    from faster_whisper.transcribe import restore_speech_timestamps
    audio,chunks,duration=speech_audio(path)
    retained=len(audio)/16000
    print(f'VAD {path.stem} · {retained:.1f} / {duration:.1f} s',flush=True)
    if not chunks:return [],'und',duration
    confidence=1.
    if language=='auto':
        language,confidence,_=model.detect_language(audio=audio[:480000])
    if probe:
        path.with_suffix('.probe').write_text(json.dumps([language,confidence]),encoding='ascii')
        return [],language,duration
    # Whisper can echo a sentence from the prompt during a quiet opening.
    prompt='... , . ? !' if language=='en' else None
    items,info=model.transcribe(audio,language=language,word_timestamps=True,beam_size=5,
        patience=2,condition_on_previous_text=True,initial_prompt=prompt,vad_filter=False)
    return restore_speech_timestamps(items,chunks,16000),info.language,duration

def speech_intervals(path,start,end):
    """Measure local pauses on the original clock, before any silence removal."""
    import numpy as np
    from faster_whisper.vad import get_speech_timestamps
    offset=max(0,int((start-1)*16000))
    with wave.open(str(path),'rb') as stream:
        stream.setpos(offset)
        data=stream.readframes(int((end+1)*16000)-offset)
    pcm=np.frombuffer(data,dtype='<i2').astype('float32')/32768
    spans=get_speech_timestamps(pcm,threshold=.45,min_speech_duration_ms=120,
                                min_silence_duration_ms=300,speech_pad_ms=0)
    return [((offset+span['start'])/16000,(offset+span['end'])/16000) for span in spans]

def smart_groups(path,words):
    """Whisper may assign a pause to the first word of the next turn."""
    original=speech_groups(words)
    adjusted=False
    for group in original:
        if not any(w.end-w.start>=.8 for w in group[1:]):continue
        spans=speech_intervals(path,group[0].start,group[-1].end)
        for i,w in enumerate(group):
            if w.end-w.start<.8:continue
            for j,(onset,_) in enumerate(spans):
                if not (onset-w.start>=.75 and 0<=w.end-onset<=.6):continue
                if i:
                    if not j or group[i-1].end>w.start:continue
                    previous=spans[j-1][1]
                    if onset-previous<.6 or abs(previous-group[i-1].end)>.25:continue
                    # Leave room for both the pause and the original sentence break.
                    start=min(onset-.08,group[-1].end-.66)
                    w.start=max(start,group[i-1].end+.66)
                else:
                    if j and spans[j-1][1]>w.start:continue
                    w.start=min(onset-.08,w.end-.5)
                adjusted=True
                break
    return speech_groups(words) if adjusted else original

def revisit(model,path,a,b,words,language):
    # Never move the primary timestamps. Only adopt a stronger second transcript.
    import numpy as np
    if language=='und' or not words or not .55<=b-a<=10:return None
    score=sum(w.probability for w in words)/len(words)
    if score>=.62:return None
    with wave.open(str(path),'rb') as stream:
        stream.setpos(max(0,int((a-.08)*16000)))
        data=np.frombuffer(stream.readframes(int((b-a+.16)*16000)),dtype='<i2').astype('float32')/32768
    if len(data)<4000 or np.max(abs(data))<.003:return None
    data=np.clip(data*min(5,.87/max(.01,np.max(abs(data)))),-1,1)
    candidates,_=model.transcribe(data,language=language,word_timestamps=True,condition_on_previous_text=False,
                                  beam_size=6,temperature=0,vad_filter=False)
    other=[w for seg in candidates if seg.no_speech_prob<.6 for w in (seg.words or [])]
    if not other or len(other)>2*len(words)+2 or len(other)<.65*len(words):return None
    if (other[-1].end-other[0].start)<.6*(b-a):return None
    if sum(w.probability for w in other)/len(other)<max(.73,score+.12):return None
    text=''.join(w.word for w in other).strip()
    import re,accuracy
    first=''.join(w.word for w in words).strip()
    neg=r"\b(?:no|not|never|without|cannot|non|pas|nie|nicht|nein)\b|n['’]t|没|沒|不|未|别|別|ない|ません|않|안 "
    if accuracy.quantities(first)!=accuracy.quantities(text) or bool(re.search(neg,first,re.I))!=bool(re.search(neg,text,re.I)):
        return None
    return text if text and '-->' not in text else None

def format_srt(cues,duration,smart):
    lines=[]
    for i,(a,b,text) in enumerate(cues,1):
        if smart and b-a<.9:
            # Keep the next onset fixed and never fill a long pause.
            limit=cues[i][0]-.08 if i<len(cues) else duration
            b=max(b,min(a+.9,b+.35,limit))
        lines.append(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}')
    return '\n\n'.join(lines)

def main():
    files=json.loads(Path(sys.argv[1]).read_bytes())
    gpu=sys.argv[2]=='cuda'
    Model=setup()
    # Keep sampling fallback available for repetitive dialogue. Initialize it
    # before the inference workers start, so fresh runs share a starting seed.
    import ctranslate2
    ctranslate2.set_random_seed(42)
    probe='--probe' in sys.argv[5:]
    smart='--smart' in sys.argv[5:]
    model=Model(sys.argv[3],device='cuda' if gpu else 'cpu',
                compute_type='float16' if gpu else 'int8',cpu_threads=max(2,min(8,(os.cpu_count() or 4)//2)),local_files_only=True)
    for filename in files:
        path=Path(filename)
        print('Starting to process: '+path.stem,flush=True)
        start=time.monotonic()
        try:
            lines=[]
            items,language,duration=transcribe(model,path,sys.argv[4],probe)
            if probe:continue
            last=-1
            attempts=0;uncertain=[]
            for s in items:
                words=s.words or []
                groups=smart_groups(path,words) if smart else []
                for word in ([] if smart else words):
                    if groups and (word.start-groups[-1][-1].end>.64 or
                                   groups[-1][-1].word.rstrip().endswith(('.','!','?','。','！','？')) or
                                   word.end-groups[-1][0].start>6 or
                                   len(''.join(w.word for w in groups[-1]))>=68):
                        groups.append([])
                    if not groups:groups.append([])
                    groups[-1].append(word)
                parts=[(g[0].start,g[-1].end,''.join(w.word for w in g)) for g in groups] or [(s.start,s.end,s.text)]
                for ix,(a,b,line) in enumerate(parts):
                    if not line.strip():continue
                    b=max(a+.04,b)
                    if '--retry-speech' in sys.argv and groups:
                        part=groups[ix]
                        if sum(w.probability for w in part)/len(part)<.62:
                            improved=None
                            if attempts<40:
                                attempts+=1
                                try:improved=revisit(model,path,a,b,part,language)
                                except (OSError,ValueError,RuntimeError):pass
                            if improved:line=improved
                            else:uncertain.append(str(len(lines)+1))
                    lines.append((a,b,line.strip()))
                pct=min(99,int(100*s.end/max(.01,duration)))
                if last!=pct:
                    last=pct
                    print(f'{pct}% | {s.end/max(.01,time.monotonic()-start):.1f} audio seconds/s',flush=True)
            if uncertain:path.with_suffix('.uncertain').write_text(json.dumps(uncertain),encoding='ascii')
            path.with_suffix('.lang').write_text(language or 'und',encoding='ascii')
            path.with_suffix('.srt').write_text(format_srt(lines,duration,smart),encoding='utf8')
            print('100% | done',flush=True)
            del items
        except Exception as error:
            if gpu: raise
            print('ERROR '+path.stem+' '+type(error).__name__+' '+str(error)[:160],flush=True)

if __name__=='__main__':main()
