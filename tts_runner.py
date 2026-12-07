"""Isolated CPU Qwen3-TTS worker; model download/cache stays inside data/."""
import json
import hashlib
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parent
os.environ.setdefault('HF_HOME', str(ROOT/'data'/'hf-cache'))
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def chunks(text,mode='sentence'):
    # Paragraph mode keeps connected phrasing instead of restarting every sentence.
    sentences = re.split(r'(?<=[.!?。！？])\s+|\n+', text.strip())
    if mode=='paragraph':
        combined=[];current=''
        for sentence in sentences:
            if len(current)+len(sentence)>320 and current:
                combined.append(current);current=''
            current=(current+' '+sentence).strip()
        if current: combined.append(current)
        sentences=combined
    limit=320 if mode=='paragraph' else 180
    result = []
    for sentence in sentences:
        if not sentence.strip():
            continue
        while len(sentence) > limit:
            split = sentence.rfind(' ', 60, limit)
            if split < 0: split = limit
            result.append(sentence[:split].strip()); sentence = sentence[split:].strip()
        if sentence: result.append(sentence)
    return result


def main():
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    request = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    torch.set_num_threads(min(6, os.cpu_count() or 2))
    torch.manual_seed(42)
    started = time.perf_counter()
    checkpoint=request.get('model') or os.environ.get('QWEN_TTS_MODEL','Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice')
    instruction=request.get('instruct','');chunking=request.get('chunking','sentence')
    dtype_name=request.get('dtype','float32');dtype={'float32':torch.float32,'bfloat16':torch.bfloat16}[dtype_name]
    emit(stage='loading', message=f'{checkpoint.rsplit("/",1)[-1]} 모델 로딩 중')
    model = Qwen3TTSModel.from_pretrained(checkpoint, device_map='cpu', dtype=dtype, attn_implementation='sdpa')
    load_seconds = time.perf_counter()-started
    results = []
    for index, item in enumerate(request['items']):
        speech = item['speech'].strip()
        if not speech: raise ValueError('음성 원고가 비어 있습니다.')
        parts = chunks(speech,chunking); audio = []; cursor = 0; timings = []
        scene_started = time.perf_counter()
        for part_index, part in enumerate(parts):
            emit(stage='generating', message=f'음성 {index+1}/{len(request["items"])} · 구절 {part_index+1}/{len(parts)} 생성 중')
            part_started = time.perf_counter()
            cache_dir=ROOT/'data'/'tts-cache'; cache_dir.mkdir(exist_ok=True)
            settings=dict(model=checkpoint,speaker='Sohee',dtype=dtype_name,instruct=instruction,chunking=chunking,version=2,text=part)
            cache_key=hashlib.sha256(json.dumps(settings,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            cache_file=cache_dir/(cache_key+'.wav')
            if cache_file.is_file():
                wav,sr=sf.read(str(cache_file),dtype='float32')
            else:
                with torch.inference_mode():
                    wavs, sr = model.generate_custom_voice(text=part, language='Korean', speaker='Sohee',
                                                           instruct=instruction or None,
                                                           non_streaming_mode=True,
                                                           max_new_tokens=min(1600, max(180, len(part)*6)))
                wav=np.asarray(wavs[0],dtype=np.float32).reshape(-1)
                if len(wav) and np.isfinite(wav).all():
                    sf.write(str(cache_file),wav,sr,subtype='PCM_16')
            wav = np.asarray(wav, dtype=np.float32).reshape(-1)
            if not len(wav) or not np.isfinite(wav).all(): raise ValueError('유효한 음성이 생성되지 않았습니다.')
            duration = len(wav)/sr
            if duration > 120: raise ValueError('생성 음성이 너무 깁니다. 원고를 짧게 나누세요.')
            timings.append(dict(text=part, start=cursor, end=cursor+duration))
            audio.append(wav); cursor += duration
            emit(stage='chunk_done', message=f'구절 {part_index+1}/{len(parts)} 완료 · 음성 {duration:.1f}초 / 처리 {time.perf_counter()-part_started:.1f}초')
            if part_index < len(parts)-1:
                silence = np.zeros(int(sr*.15), dtype=np.float32); audio.append(silence); cursor += len(silence)/sr
        destination = Path(item['output']); destination.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(destination), np.concatenate(audio), sr, subtype='PCM_16')
        elapsed = time.perf_counter()-scene_started
        results.append(dict(id=item['id'], output=str(destination), speech=speech, duration=cursor,
                            generation_seconds=elapsed, real_time_factor=elapsed/cursor,
                            chunks=timings, engine=checkpoint, speaker='Sohee', device='cpu',
                            instruct=instruction,chunking=chunking,dtype=dtype_name))
        emit(stage='scene_done', message=f'음성 {index+1} 저장 완료 · {cursor:.1f}초', result=results[-1])
        Path(request['report']).with_suffix('.partial.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    report = dict(model=checkpoint, device='cpu', load_seconds=load_seconds,
                  elapsed_seconds=time.perf_counter()-started, results=results)
    Path(request['report']).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    emit(stage='done', message='한국어 음성 생성 완료')


if __name__ == '__main__':
    main()
