"""Apply review-derived timing only to matching, unchanged generated scene audio."""
import copy
import json
from pathlib import Path
import sqlite3
import sys
from sentence_timing import align_sentences

ROOT=Path(__file__).resolve().parent


def apply(project_id,job_id):
    report=json.loads((ROOT/'data'/'outputs'/job_id/'speech-review.json').read_text(encoding='utf-8'))
    review={s['id']:s for s in report['scenes']}; changed=0
    with sqlite3.connect(ROOT/'data'/'app.sqlite3') as db:
        db.execute('BEGIN IMMEDIATE')
        p=json.loads(db.execute('SELECT body FROM projects WHERE id=?',(project_id,)).fetchone()[0])
        for scene in p['scenes']:
            item=review.get(scene['id']);source=scene.get('audio_source_metadata');meta=scene.get('tts_metadata')
            if not item or not source or not meta or item['expected']!=scene['speech'].strip(): continue
            if job_id not in scene.get('audio_source',''): continue
            spans=align_sentences(item['expected'],item['segments'],item['duration'])
            if not spans: continue
            source=copy.deepcopy(source);meta=copy.deepcopy(meta)
            source.setdefault('generation_chunks',source['chunks']);meta.setdefault('generation_chunks',meta['chunks'])
            source.update(chunks=spans,timing_method='asr_estimated_sentence')
            adjusted=[];rate=scene['audio_speed']
            for span in spans:
                adjusted.append(dict(text=span['text'],start=min(span['start']/rate,scene['duration']),end=min(span['end']/rate,scene['duration'])))
            adjusted[-1]['end']=scene['duration']
            meta.update(chunks=adjusted,timing_method='asr_estimated_sentence')
            scene.update(audio_source_metadata=source,tts_metadata=meta);changed+=1
        if changed:
            p['version']+=1
            db.execute('UPDATE projects SET body=? WHERE id=?',(json.dumps(p,ensure_ascii=False),p['id']))
    return changed


if __name__=='__main__': print('Aligned scenes:',apply(sys.argv[1],sys.argv[2]))
