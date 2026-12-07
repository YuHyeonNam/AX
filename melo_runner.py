"""Korean-only adapter for the pinned upstream MeloTTS inference code.

Lazy-load the Korean frontend instead of importing all language dictionaries.
The upstream Korean phonemizer, BERT features, weights and synthesizer are used.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import types

ROOT=Path(__file__).resolve().parent
os.environ.setdefault('HF_HOME',str(ROOT/'data/hf-cache'))
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING','1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY','1')
os.environ.setdefault('NLTK_DATA',str(ROOT/'data/nltk_data'))


def emit(**event):
    print(json.dumps(event,ensure_ascii=False),flush=True)


def main():
    request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    started=time.perf_counter()
    import numpy as np
    import soundfile as sf
    import torch
    torch.set_num_threads(6)
    torch.manual_seed(42)
    source=ROOT/'data/vendor/MeloTTS'
    if not source.is_dir(): raise RuntimeError('setup-melo.ps1을 먼저 실행하세요.')
    sys.path.insert(0,str(source))
    emit(stage='loading',message='MeloTTS 한국어 모델 준비 중')
    import nltk
    nltk_dir=ROOT/'data/nltk_data';nltk_dir.mkdir(exist_ok=True,parents=True)
    nltk.data.path.insert(0,str(nltk_dir))
    if not (nltk_dir/'corpora/cmudict').is_dir():
        if not nltk.download('cmudict',download_dir=str(nltk_dir),quiet=True):
            raise RuntimeError('한국어 발음 사전을 준비할 수 없습니다.')
    from g2pkk import G2p
    import mecab
    # g2pkk's old Windows branch tries to invoke an unqualified system pip.
    # Use the installed modern MeCab wheel explicitly; keep the same G2P rules.
    G2p.check_mecab=lambda self: None
    G2p.get_mecab=lambda self: mecab.MeCab()
    import melo.text
    from melo.text import korean
    # Same clean_text steps as upstream; avoid unrelated language imports.
    frontend=types.ModuleType('melo.text.cleaner')
    def clean_text(text,language):
        if language!='KR': raise ValueError('한국어만 지원합니다.')
        normalized=korean.text_normalize(text)
        phones,tones,word2ph=korean.g2p(normalized)
        return normalized,phones,tones,word2ph
    frontend.clean_text=clean_text
    sys.modules['melo.text.cleaner']=frontend
    def get_bert(text,word2ph,language,device):
        if language!='KR': raise ValueError('한국어만 지원합니다.')
        return korean.get_bert_feature(text,word2ph,device=device)
    melo.text.get_bert=get_bert
    from melo.api import TTS
    model=TTS(language='KR',device='cpu')
    load_seconds=time.perf_counter()-started
    results=[]
    from tts_runner import chunks
    for item in request['items']:
        speech=item['speech'].strip()
        if not speech: raise ValueError('음성 원고가 비어 있습니다.')
        scene_started=time.perf_counter(); audio=[];timings=[];cursor=0;hits=0
        for index,part in enumerate(chunks(speech,'sentence')):
            emit(stage='generating',message=f'MeloTTS · 구절 {index+1} 합성 중')
            settings=dict(engine='myshell-ai/MeloTTS-Korean',speaker='KR',text=part,version=1,speed=1.0)
            cache=ROOT/'data/tts-cache'/('melo-'+hashlib.sha256(json.dumps(settings,sort_keys=True,ensure_ascii=False).encode()).hexdigest()+'.wav')
            if cache.is_file() and not request.get('benchmark_no_cache'):
                wav,sr=sf.read(str(cache),dtype='float32');hits+=1
            else:
                wav=model.tts_to_file(part,model.hps.data.spk2id['KR'],output_path=None,speed=1.0,quiet=True)
                sr=model.hps.data.sampling_rate
                cache.parent.mkdir(exist_ok=True,parents=True)
                sf.write(str(cache),wav,sr,subtype='PCM_16')
            wav=np.asarray(wav,dtype=np.float32).reshape(-1)
            if not len(wav) or not np.isfinite(wav).all(): raise ValueError('유효하지 않은 생성 음성')
            if index:
                pause=np.zeros(int(sr*.15),dtype=np.float32);audio.append(pause);cursor+=len(pause)/sr
            duration=len(wav)/sr
            timings.append(dict(text=part,start=cursor,end=cursor+duration));cursor+=duration;audio.append(wav)
        output=Path(item['output']);output.parent.mkdir(exist_ok=True,parents=True)
        sf.write(str(output),np.concatenate(audio),sr,subtype='PCM_16')
        elapsed=time.perf_counter()-scene_started
        result=dict(id=item['id'],output=str(output),speech=speech,duration=cursor,generation_seconds=elapsed,
                    real_time_factor=elapsed/cursor,chunks=timings,engine='myshell-ai/MeloTTS-Korean',speaker='KR',
                    device='cpu',dtype='float32',chunking='sentence',instruct='',cache_hits=hits)
        results.append(result)
        Path(request['report']).with_suffix('.partial.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        emit(stage='scene_done',message=f'MeloTTS 완료 · 음성 {cursor:.1f}초 / 합성 {elapsed:.1f}초')
    report=dict(model='myshell-ai/MeloTTS-Korean',device='cpu',load_seconds=load_seconds,
                elapsed_seconds=time.perf_counter()-started,results=results,adapter='Korean-only upstream frontend')
    Path(request['report']).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    emit(stage='done',message='MeloTTS 한국어 합성 완료')


if __name__=='__main__': main()
