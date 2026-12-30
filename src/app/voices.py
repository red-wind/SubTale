"""Optional, per-file voice clusters. No cross-title profiles or audio uploads.
WeSpeaker VoxCeleb ResNet34-LM, CC BY 4.0, ONNX export Alkd.
https://huggingface.co/Alkd/speaker-embedding-onnx
"""
import wave
from pathlib import Path
from functools import lru_cache
import modelhub as hub
import subtitles as sub
from i18n import ui

INFO=dict(id='speaker',repo='Alkd/speaker-embedding-onnx',ms='',title='WeSpeaker',
          revision='edf8e8c67f02ad879326f49af2bd17d56612e88c')
FILE=dict(name='model.onnx',size=26542869,sha256='fe9ad5d8200b998ab627916b27e792f03f72b514867f8f60c79fff98fda6e395')

def location(root):
    return root/'models/speaker/wespeaker.onnx'

def prepare(root,prefs,notify):
    path=location(root)
    if not hub.valid(path,FILE):
        if path.exists():raise ValueError(ui('说话人模型校验失败，请检查文件。','Check the speaker model file.'))
        hub.fetch(FILE,path,hub.urls(INFO,FILE,prefs,hub.sources(root)),lambda msg,n:notify('WeSpeaker · '+msg,n,FILE['size']))

@lru_cache(1)
def banks():
    import numpy as np
    mel=lambda freq:1127*np.log1p(freq/700)
    points=np.linspace(mel(20),mel(8000),82)
    bins=mel(np.arange(257)*16000/512)
    return np.maximum(0,np.minimum(bins[:,None]-points[:-2],points[2:]-bins[:,None])/(points[1]-points[0])).astype('float32')

def features(wav):
    import numpy as np
    frames=np.lib.stride_tricks.sliding_window_view(wav,400)[::160].copy()
    frames-=frames.mean(axis=1,keepdims=True)
    frames[:,1:]-=.97*frames[:,:-1].copy()
    frames[:,0]*=.03
    power=np.abs(np.fft.rfft(frames*np.hamming(400),512))**2
    f=np.log(np.maximum(power@banks(),1.1921e-7))
    return (f-f.mean(axis=0))[None].astype('float32')

def cluster(centers,vector):
    import numpy as np
    def unit(v):return v/max(np.linalg.norm(v),1e-8)
    v=unit(vector)
    scores=[float(unit(c)@v) for c in centers]
    if not scores or max(scores)<.39:
        if len(centers)>=30:return 0
        centers.append(v)
        return len(centers)
    i=int(np.argmax(scores))
    if scores[i]>=.50:centers[i]+=v
    return i+1

def identify(root,wav,rows):
    import numpy as np,onnxruntime as ort
    path=location(root)
    if not hub.valid(path,FILE):raise ValueError(ui('请先准备说话人模型。','Prepare the speaker model first.'))
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    session=ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider'])
    centers=[];labels={}
    with wave.open(str(wav),'rb') as stream:
        for row in rows:
            a,b=sub.times(row)
            if b-a<800 or a*16>=stream.getnframes():continue
            stream.setpos(a*16)
            audio=np.frombuffer(stream.readframes(min(b-a,5500)*16),dtype='<i2').astype('float32')
            if len(audio)<12800 or np.max(np.abs(audio))<250:continue
            vector=session.run(None,{'input_features':features(audio)})[0][0]
            if not np.isfinite(vector).all():continue
            n=cluster(centers,vector)
            if n:labels[row[0]]=n
    return labels
