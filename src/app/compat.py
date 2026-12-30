"""Optional reuse of the locally installed, tested XXL engine. No executable is downloaded."""
import hashlib
import json
import os
from pathlib import Path
import wave

import modelhub as hub
import subtitles

XXL_SHA256='cce4c27d0d7039c93b06c6f962374ea3e8b605dbb9bf564ad23db4c46f1a15c1'
CHECK_OPENING_MS=6000

def compatible_engine(model_key, prefs, gpu):
    if (not gpu or model_key!='large-v2' or model_key in prefs.get('external',{})
        or os.environ.get('SUBTALE_ASR')=='internal' or os.name!='nt'):
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\PotPlayerMini64.exe') as entry:
            player=Path(winreg.QueryValueEx(entry,None)[0].strip().strip('"'))
        if not player.drive.endswith(':') or not player.is_absolute() or not player.is_file():return None
        folder=player.resolve().parent
        binary=folder/'Engine/Faster-Whisper-XXL/faster-whisper-xxl.exe'
        if not binary.resolve().is_relative_to(folder):return None
        with binary.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=XXL_SHA256:return None
        models=folder/'Model'
        local=models/'faster-whisper-large-v2'
        # An absent or different local model must never trigger a download.
        for rec in hub.catalog()[model_key]['files']:
            if not hub.valid(local/rec['name'],rec):return None
        return binary,models
    except (OSError,ValueError,AttributeError):return None

def english_inputs(paths,language):
    if language=='en':return list(paths)
    result=[]
    if language!='auto':return result
    for path in paths:
        try:
            code,confidence=json.loads(path.with_suffix('.probe').read_bytes())
            if code=='en' and confidence>=.8:result.append(path)
        except (ValueError,TypeError,OSError):continue
    return result

def command(binary,models,files,work,smart=False):
    manifest=work/'english.txt'
    manifest.write_text(''.join(str(wav)+'\n' for wav in files),encoding='utf8')
    return [binary,manifest,'--model','large-v2','--model_dir',models,'--language','en',
            '--standard','--word_timestamps','True','--vad_filter','True','--vad_threshold','0.55',
            '--beep_off','--print_progress','--output_dir',work,'--output_format','srt']+(['json'] if smart else [])

def opening_clip(wav,first,clip):
    """XXL can skip a whole decoding window. Check the original audio before its first cue."""
    from recognize import speech_intervals
    # Limit the scan even for a long opening without dialogue. Ignore the first cue's own onset.
    spans=[(round(a*1000),min(first-250,round(b*1000)))
           for a,b in speech_intervals(wav,max(0,first/1000-90),first/1000) if a*1000<first-250]
    if len(spans)<2 or sum(b-a for a,b in spans)<2000:return None
    offset=max(0,spans[0][0]-1000)
    with wave.open(str(wav),'rb') as src, wave.open(str(clip),'wb') as dst:
        src.setpos(offset*16)
        dst.setparams(src.getparams())
        dst.writeframes(src.readframes((first-offset)*16))
    return offset,spans

def prepend_opening(rows,opening,offset,spans):
    first=subtitles.times(rows[0])[0]
    extra=[]
    previous=0
    for row in opening:
        a,b=subtitles.times(row)
        a+=offset
        b+=offset
        if a<previous or b>first or not any(c.isalnum() for c in row[2]):continue
        if not any(min(b,y)-max(a,x)>=120 for x,y in spans):continue
        extra.append(('',subtitles.stamp(a)+' --> '+subtitles.stamp(b),row[2]))
        previous=b
    if len({line.casefold() for _,_,line in extra})<2:return rows
    return [(str(i),t,line) for i,(_,t,line) in enumerate(extra+rows,1)]
