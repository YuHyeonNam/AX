"""Local, incremental speech coverage review. ASR is a heuristic, not a proof."""
import difflib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

ROOT=Path(__file__).resolve().parent
os.environ.setdefault('HF_HOME',str(ROOT/'data'/'hf-cache'))
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING','1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY','1')


def normal(text):
    return re.sub(r'[^가-힣a-z0-9]','',text.lower())


def main():
    from faster_whisper import WhisperModel
    import math
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    job_id=sys.argv[1]
    folder=ROOT/'data'/'outputs'/job_id
    model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=2,num_workers=1,
                       download_root=str(ROOT/'data'/'asr-cache'))
    checked=[]; seen=set(); deadline=time.monotonic()+7200
    while time.monotonic()<deadline:
        report=folder/'tts-report.partial.json'
        try: results=json.loads(report.read_text(encoding='utf-8'))
        except (FileNotFoundError,ValueError): results=[]
        for result in results:
            if result['id'] in seen: continue
            # Decode our PCM WAV directly; avoids dependency on PyAV API versions.
            audio,sr=sf.read(result['output'],dtype='float32')
            if audio.ndim>1: audio=audio.mean(axis=1)
            if sr!=16000:
                divisor=math.gcd(sr,16000)
                audio=resample_poly(audio,16000//divisor,sr//divisor).astype(np.float32)
            segments,info=model.transcribe(audio,language='ko',beam_size=3,word_timestamps=True,
                                            condition_on_previous_text=False,vad_filter=True)
            segments=[dict(start=s.start,end=s.end,text=s.text,
                           words=[dict(word=w.word,start=w.start,end=w.end) for w in (s.words or [])]) for s in segments]
            text=' '.join(s['text'].strip() for s in segments)
            ratio=difflib.SequenceMatcher(None,normal(result['speech']),normal(text),autojunk=False).ratio()
            checked.append(dict(id=result['id'],expected=result['speech'],recognized=text,
                                similarity=ratio,duration=result['duration'],segments=segments))
            seen.add(result['id'])
            output=dict(method='faster-whisper small / CPU int8',
                        note='ASR에는 인식 오류가 있습니다. 유사도는 읽기 누락·반복 검토용이며 정확성을 보증하지 않습니다.',
                        scenes=checked)
            temp=folder/'speech-review.tmp.json';temp.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(folder/'speech-review.json')
            print(json.dumps(dict(scene=len(checked),similarity=round(ratio,3),recognized=text),ensure_ascii=False),flush=True)
        with sqlite3.connect(ROOT/'data'/'app.sqlite3') as db:
            row=db.execute('SELECT body FROM jobs WHERE id=?',(job_id,)).fetchone()
        if row and json.loads(row[0])['status'] in ('done','failed'):
            if len(seen)>=len(results): break
        time.sleep(15)


if __name__=='__main__': main()
