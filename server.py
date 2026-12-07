"""Security Shorts prototype. Python 3.12+, no Python packages required."""
import base64
import copy
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import uuid
import wave
from document_import import parse_document
from audio_speed import DEFAULT_SPEECH_RATE, convert_speed
from presentation import profile, ass_header, decorations, video_filter
from deliverables import export_assets
from image_planner import plan_images
from engine_registry import EngineRegistry, ConfigConflict, verify_snapshot
from engine_runtime import render_ffmpeg, validate_tts_report, video_request, validate_video_report, make_test_image, check_video_outputs
from workflow import (QWEN_NEWS, QWEN_FAST, NEWS_INSTRUCTION, REVIEW_KEYS,
                      new_project, prepare_script, reset_review, content_changed, duplicate_project)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
DB = DATA / 'app.sqlite3'
JOBS = queue.Queue()
QUEUE_LOCK=threading.RLock()
CANCEL_EVENTS={}
ACTIVE_PROCESSES={}
RUN_CONTEXT=threading.local()
APP_VERSION='1.1.0'
PORT=int(os.environ.get('STUDIO_PORT','8765'))
def find_ffmpeg():
    candidates = [os.environ.get('FFMPEG_PATH'), shutil.which('ffmpeg'),
                  str(Path(os.environ.get('LOCALAPPDATA', ''))/'Microsoft'/'WinGet'/'Links'/'ffmpeg.exe')]
    return next((x for x in candidates if x and Path(x).is_file()), None)

FFMPEG = find_ffmpeg()
TTS_PYTHON = ROOT/'.venv-tts'/'Scripts'/'python.exe'
MELO_PYTHON = ROOT/'.venv-melo'/'Scripts'/'python.exe'
MELO_MODEL='myshell-ai/MeloTTS-Korean'
TTS_MODELS=(QWEN_FAST,QWEN_NEWS,MELO_MODEL)

def engines():
    return EngineRegistry(ROOT,DATA)

def runtime_ffmpeg(job=None):
    if job and job.get('support_ffmpeg') is not None:return job['support_ffmpeg']
    return engines().load()['tools'].get('ffmpeg','')

def tts_ready(model=None):
    try:
        entry=engines().resolve_tts({'tts_model':model or QWEN_FAST})
        return engines().probe(entry)['available']
    except ValueError:return False

def create_project(body):
    p=new_project(body);config=engines().load()
    entry=engines().get(config['defaults']['tts'],'tts',True,config)
    p.update(tts_engine=entry['id'],video_engine=config['defaults']['video'],tts_model=entry.get('model',''),
             tts_instruct=entry.get('instruct',''),tts_chunking=entry.get('chunking','sentence'),tts_dtype=entry.get('dtype','float32'))
    return p

def engine_catalog():
    config=engines().load()
    return [dict({key:entry.get(key) for key in ('id','name','kind','enabled','model','instruct','chunking','dtype','driver')},
                 available=engines().probe(entry,config)['available']) for entry in config['engines']]


@contextmanager
def connect():
    db=sqlite3.connect(DB,timeout=20)
    db.execute('PRAGMA busy_timeout=20000')
    try:
        with db: yield db
    finally:
        db.close()

with connect() as db:
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, body TEXT NOT NULL)')

def recover_jobs():
    with connect() as db:
        for jid, body in db.execute('SELECT id, body FROM jobs').fetchall():
            j = json.loads(body)
            if j['status'] in ('queued', 'running'):
                j.update(status='failed', message='서버가 재시작되어 작업이 중단되었습니다. 다시 출력하세요.')
                db.execute('UPDATE jobs SET body=? WHERE id=?', (json.dumps(j), jid))

def put(table, item):
    with connect() as db:
        db.execute(f'INSERT OR REPLACE INTO {table} VALUES (?, ?)', (item['id'], json.dumps(item, ensure_ascii=False)))

def get(table, key):
    with connect() as db:
        row = db.execute(f'SELECT body FROM {table} WHERE id=?', (key,)).fetchone()
    return json.loads(row[0]) if row else None

def listing(table):
    with connect() as db:
        return [json.loads(r[0]) for r in db.execute(f'SELECT body FROM {table} ORDER BY rowid DESC')]

def sample():
    texts = [
        ('가짜 법률 통지서', '법률 통지서를 받았는데, 알고 보니 컴퓨터를 노리는 악성 이메일이었다면 어떨까요?'),
        ('공식 기관을 사칭한 이메일', '공격자는 공증 사무소를 사칭하고, 사업자 등록번호를 넣어 이메일을 믿을 만한 것처럼 꾸몄습니다.'),
        ('정상 프로그램의 악용', '정상적인 클라우드 서비스와 익숙한 소프트웨어도 공격에 악용될 수 있습니다.'),
        ('의심스러운 첨부파일', '압축파일과 스크립트 파일을 실행하기 전에 발신자와 출처를 확인하세요.'),
        ('클릭 전 확인하세요', '익숙해 보인다는 이유만으로 안전한 것은 아닙니다. 의심스러운 링크와 첨부파일을 주의하세요.')]
    return dict(id=str(uuid.uuid4()), title='법률 통지서인 줄 알았는데?', team='콘텐츠팀', source='', state='draft', version=0, speech_rate=DEFAULT_SPEECH_RATE,
                scenes=[dict(id=str(uuid.uuid4()), title=t, subtitle=s, speech=s, prompt='사이버보안 뉴스용 세로 일러스트, '+t+', 딥 네이비와 블루, 문자와 로고 없음', duration=8, image=None, audio=None) for t,s in texts])

def validate(p):
    for key,limit in [('title',180),('team',80),('source',2000),('reviewer',100),('review_notes',5000)]:
        if not isinstance(p.get(key,''),str) or len(p.get(key,''))>limit:raise ValueError(f'{key} 항목이 너무 길거나 올바르지 않습니다.')
    if not p.get('title','').strip():raise ValueError('프로젝트 제목을 입력하세요.')
    if p.get('state','draft') not in ('draft','review','approved'):raise ValueError('검수 상태가 올바르지 않습니다.')
    checks=p.get('review_checks',{})
    if not isinstance(checks,dict) or any(key not in REVIEW_KEYS or not isinstance(value,bool) for key,value in checks.items()):
        raise ValueError('검수 체크 값이 올바르지 않습니다.')
    if not isinstance(p.get('article_text',''),str) or len(p.get('article_text',''))>100000: raise ValueError('기사 본문은 100,000자 이하여야 합니다.')
    if not isinstance(p.get('script_draft',''),str) or len(p.get('script_draft',''))>12000:raise ValueError('쇼츠 원고는 12,000자 이하여야 합니다.')
    if not isinstance(p.get('image_motion',False),bool): raise ValueError('화면 효과 값이 올바르지 않습니다.')
    p['scene_pause']=float(p.get('scene_pause',0))
    if not 0<=p['scene_pause']<=1.5: raise ValueError('장면 사이 쉼은 0~1.5초여야 합니다.')
    if not isinstance(p.get('tts_model',''),str) or len(p.get('tts_model',''))>240:raise ValueError('모델 ID가 올바르지 않습니다.')
    engines().resolve_tts(p)
    engines().get(p.get('video_engine','ffmpeg'),'video')
    if p.get('tts_dtype','float32') not in ('float32','bfloat16'): raise ValueError('지원하지 않는 TTS 실행 형식입니다.')
    if p.get('tts_chunking','sentence') not in ('sentence','paragraph'): raise ValueError('지원하지 않는 원고 분절 방식입니다.')
    if not isinstance(p.get('tts_instruct',''),str) or len(p.get('tts_instruct',''))>1000: raise ValueError('음성 톤 지시는 1,000자 이하여야 합니다.')
    p['speech_rate'] = float(p.get('speech_rate', DEFAULT_SPEECH_RATE))
    if not .5 <= p['speech_rate'] <= 2:
        raise ValueError('음성 배속은 0.5~2.0 사이여야 합니다.')
    if not isinstance(p.get('scenes'), list) or not 1 <= len(p['scenes']) <= 30:
        raise ValueError('장면은 1~30개여야 합니다.')
    for s in p['scenes']:
        for key,limit in [('id',100),('title',180),('subtitle',12000),('speech',12000),('prompt',12000)]:
            if not isinstance(s.get(key,''),str) or len(s.get(key,''))>limit:raise ValueError('장면 입력값이 올바르지 않습니다.')
        if not s.get('id'):raise ValueError('장면 ID가 없습니다.')
        s['duration'] = float(s.get('duration', 8))
        if not .1 <= s['duration'] <= 120:
            raise ValueError('장면 길이는 0.1~120초여야 합니다.')
        for kind, suffixes in [('image', ('.png', '.jpg', '.jpeg')), ('audio', ('.wav',)), ('audio_source',('.wav',))]:
            if s.get(kind):
                path = (DATA / s[kind]).resolve()
                if not path.is_relative_to(DATA.resolve()) or path.suffix.lower() not in suffixes or not path.is_file():
                    raise ValueError('올바르지 않은 미디어 파일입니다.')
    if len({s['id'] for s in p['scenes']})!=len(p['scenes']):raise ValueError('장면 ID가 중복되었습니다.')

def seconds(s):
    h = int(s // 3600); m = int(s % 3600 // 60)
    return f'{h}:{m:02}:{s%60:05.2f}'

def ass_text(text):
    return text.replace('\\', '／').replace('{', '（').replace('}', '）').replace('\n', '\\N')

def caption_pages(text):
    pages=[]; page=''
    for word in re.findall(r'''\x27[^\x27]+\x27[^\s]*|"[^"]+"[^\s]*|\S+''',text):
        if len(page)+len(word)>24 and page:
            pages.append(page); page=''
        page=(page+' '+word).strip()
    if page: pages.append(page)
    return pages

def caption_spans(scene, duration):
    meta=scene.get('tts_metadata')
    sentences=[x.strip() for x in re.split(r'(?<=[.!?。！？])\s+|\n+', scene['subtitle'].strip()) if x.strip()]
    if meta and meta.get('speech')==scene['speech'].strip() and len(sentences)==len(meta.get('chunks',[])):
        return [(sentence, min(chunk['start'],duration), min(chunk['end'],duration))
                for sentence,chunk in zip(sentences,meta['chunks'])]
    return [(scene['subtitle'],0,duration)]

def captions(p, folder):
    header = ass_header(p)
    events=[]; cursor=0; timeline=[]
    for index,s in enumerate(p['scenes']):
        duration=s['duration']
        if s.get('audio'):
            with wave.open(str(DATA/s['audio'])) as w:
                duration=w.getnframes()/w.getframerate()
        audio_duration=duration
        if index<len(p['scenes'])-1: duration+=p.get('scene_pause',0)
        fps=profile(p)[2]
        duration=math.ceil(duration*fps-1e-7)/fps
        # Sentence boundaries come from generated chunks when correspondence is clear.
        # Within each sentence, short caption pages remain proportional (not word aligned).
        for text, start, finish in caption_spans(s, audio_duration):
            pages=caption_pages(text); weight=sum(len(x) for x in pages) or 1; pos=cursor+start
            for page in pages:
                end=pos+(finish-start)*len(page)/weight
                events.append(f'Dialogue: 0,{seconds(pos)},{seconds(end)},Default,,0,0,0,,{ass_text(page)}')
                pos=end
        timeline.append(dict(id=s['id'], start=cursor, end=cursor+duration, audio=bool(s.get('audio')),audio_duration=audio_duration))
        cursor+=duration
    events+=decorations(p,timeline,seconds,ass_text)
    (folder/'captions.ass').write_text(header+'\n'.join(events), encoding='utf-8-sig')
    (folder/'timeline.json').write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding='utf-8')
    return timeline

class CancelledJob(Exception):pass

def check_cancel(job=None):
    job=job or getattr(RUN_CONTEXT,'job',None)
    if job and CANCEL_EVENTS.get(job['id'],threading.Event()).is_set():raise CancelledJob('사용자가 작업을 취소했습니다.')

def terminate_process(proc):
    if proc.poll() is not None:return
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True,timeout=10)
    if proc.poll() is None:proc.kill()

def run_command(args, cwd):
    job=getattr(RUN_CONTEXT,'job',None);check_cancel(job)
    proc=subprocess.Popen(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          text=True,encoding='utf-8',errors='replace',env=dict(os.environ,PYTHONIOENCODING='utf-8'))
    if job:ACTIVE_PROCESSES[job['id']]=proc
    started=time.monotonic()
    try:
        while True:
            try:
                _,error=proc.communicate(timeout=.5);break
            except subprocess.TimeoutExpired:
                check_cancel(job)
                if time.monotonic()-started>900:raise RuntimeError('영상 처리 제한 시간을 초과했습니다.')
        check_cancel(job)
        if proc.returncode:raise RuntimeError(error[-2000:])
    finally:
        if proc.poll() is None:terminate_process(proc);proc.communicate()
        if job:ACTIVE_PROCESSES.pop(job['id'],None)


def tts_job(j, p, folder):
    entry=j.get('engine_snapshot') or engines().snapshot(engines().resolve_tts(p,True))
    verify_snapshot(entry);model=p.get('tts_model',entry.get('model',''))
    ffmpeg=runtime_ffmpeg(j)
    if not engines().probe(entry)['available']:
        raise ValueError('선택한 음성 엔진의 설치와 샘플 검증이 필요합니다.')
    if not ffmpeg:
        raise ValueError('음성 배속 적용에 FFmpeg가 필요합니다.')
    chosen = [s for s in p['scenes'] if not j.get('scene_id') or s['id'] == j['scene_id']]
    request = dict(schema=1,kind='tts',engine=entry,report=str(folder/'tts-report.json'),model=model,
                   instruct=p.get('tts_instruct',''),chunking=p.get('tts_chunking','sentence'),dtype=p.get('tts_dtype','float32'),
                   items=[dict(id=s['id'], speech=s['speech'], output=str(folder/(s['id']+'.wav'))) for s in chosen])
    (folder/'tts-request.json').write_text(json.dumps(request, ensure_ascii=False), encoding='utf-8')
    env = dict(os.environ, PYTHONIOENCODING='utf-8', HF_HOME=str(DATA/'hf-cache'))
    j.update(message=entry['name']+' 음성 엔진 시작 중'); put('jobs', j)
    with (folder/'tts.log').open('w', encoding='utf-8') as log:
        python,runner=entry['python'],entry['script']
        proc = subprocess.Popen([str(python), '-u', str(runner), str(folder/'tts-request.json')],
                                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=log, text=True, encoding='utf-8')
        ACTIVE_PROCESSES[j['id']]=proc
        # A watchdog also bounds the wait when a model hangs without producing output.
        watchdog = threading.Timer(7200, terminate_process,args=(proc,)); watchdog.start()
        try:
            for line in proc.stdout:
                try: event = json.loads(line)
                except ValueError: continue
                check_cancel(j)
                j['message'] = event.get('message', j['message'])
                if event.get('stage')=='scene_done':j['completed_scenes']=j.get('completed_scenes',0)+1
                j['total_scenes']=len(chosen);put('jobs', j)
            proc.wait()
        finally:
            watchdog.cancel()
            if proc.poll() is None: terminate_process(proc); proc.wait()
            proc.stdout.close()
            ACTIVE_PROCESSES.pop(j['id'],None)
    check_cancel(j)
    if proc.returncode:
        detail = (folder/'tts.log').read_text(encoding='utf-8', errors='replace')[-1800:]
        raise RuntimeError('TTS 생성 실패: '+detail)
    report = validate_tts_report(request,json.loads((folder/'tts-report.json').read_text(encoding='utf-8')),entry)
    rate=p.get('speech_rate',DEFAULT_SPEECH_RATE)
    for result in report['results']:
        check_cancel(j)
        raw=Path(result['output'])
        original=copy.deepcopy(result)
        adjusted=folder/(result['id']+'-speed.wav')
        duration, metadata=convert_speed(ffmpeg,raw,adjusted,rate,original)
        result.update(metadata)
        result.update(audio_source=raw.relative_to(DATA).as_posix(), audio_source_metadata=original,
                      audio_speed=rate)
    report.update(speech_rate=rate)
    (folder/'tts-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    attached = 0
    check_cancel(j)
    # Merge only into unchanged scene audio/text; never overwrite other users' edits.
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT body FROM projects WHERE id=?', (p['id'],)).fetchone()
        current = json.loads(row[0]) if row else None
        for result in report['results']:
            relative = Path(result['output']).relative_to(DATA).as_posix()
            j['artifacts'].append(dict(label='WAV 음성', path=relative))
            if current:
                scene = next((s for s in current['scenes'] if s['id']==result['id']), None)
                before = next(s for s in chosen if s['id']==result['id'])
                same_settings=all(current.get(k,d)==p.get(k,d) for k,d in [('tts_model',TTS_MODELS[0]),('tts_engine',None),('tts_instruct',''),('tts_chunking','sentence'),('tts_dtype','float32')])
                if scene and scene['speech'].strip()==result['speech'] and scene.get('audio')==before.get('audio') and current.get('speech_rate',DEFAULT_SPEECH_RATE)==rate and same_settings:
                    scene.update(audio=relative, duration=result['duration'], tts_metadata={k:v for k,v in result.items() if k not in ('audio_source','audio_source_metadata')},
                                 audio_source=result['audio_source'],audio_source_metadata=result['audio_source_metadata'],audio_speed=rate)
                    attached += 1
        if attached:
            reset_review(current);current['updated']=time.time()
            current['version'] += 1
            db.execute('UPDATE projects SET body=? WHERE id=?', (json.dumps(current,ensure_ascii=False),current['id']))
    j['artifacts'].append(dict(label='생성 시간 보고서', path=(folder/'tts-report.json').relative_to(DATA).as_posix()))
    j.update(status='done', message=f'음성 {len(report["results"])}개 생성 · 프로젝트 {attached}개 장면에 연결'+
             (' · 수정된 장면은 파일을 직접 확인하세요.' if attached!=len(report['results']) else ''))


def speed_job(j,p,folder):
    ffmpeg=runtime_ffmpeg(j)
    if not ffmpeg: raise ValueError('음성 배속 적용에 FFmpeg가 필요합니다.')
    rate=p.get('speech_rate',DEFAULT_SPEECH_RATE); converted=[]
    for s in p['scenes']:
        check_cancel(j)
        if not s.get('audio'): continue
        source=s.get('audio_source') or s['audio']
        source_metadata=s.get('audio_source_metadata') or s.get('tts_metadata')
        dest=folder/(s['id']+'.wav')
        duration,metadata=convert_speed(ffmpeg,DATA/source,dest,rate,source_metadata)
        relative=dest.relative_to(DATA).as_posix()
        converted.append((s,dict(audio=relative,duration=duration,tts_metadata=metadata,
                                 audio_source=source,audio_source_metadata=source_metadata,audio_speed=rate)))
        j['artifacts'].append(dict(label=f'{rate:g}배속 WAV',path=relative))
    attached=0
    check_cancel(j)
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current=json.loads(db.execute('SELECT body FROM projects WHERE id=?',(p['id'],)).fetchone()[0])
        for before,changes in converted:
            scene=next((s for s in current['scenes'] if s['id']==before['id']),None)
            if scene and scene.get('audio')==before.get('audio') and scene['speech']==before['speech'] and current.get('speech_rate',DEFAULT_SPEECH_RATE)==rate:
                scene.update(changes); attached+=1
        if attached:
            reset_review(current);current['updated']=time.time()
            current['version']+=1
            db.execute('UPDATE projects SET body=? WHERE id=?',(json.dumps(current,ensure_ascii=False),current['id']))
    j.update(status='done',message=f'음성 {rate:g}배속 변환 완료 · {attached}개 장면 연결')

def render_job(j,p,folder):
    entry=j.get('engine_snapshot') or engines().snapshot(engines().get(p.get('video_engine','ffmpeg'),'video',True))
    verify_snapshot(entry);ffmpeg=j.get('support_ffmpeg') or entry['ffmpeg']
    if p.get('require_complete_assets') and any(not s.get('audio') or not s.get('image') for s in p['scenes']):
        raise ValueError('전체 제작에는 모든 장면의 음성과 이미지가 필요합니다.')
    timeline=captions(p,folder)
    j['artifacts'] += [dict(label='자막',path=(folder/'captions.ass').relative_to(DATA).as_posix()),
                       dict(label='타임라인',path=(folder/'timeline.json').relative_to(DATA).as_posix())]
    if not ffmpeg:
        raise RuntimeError('FFmpeg를 찾지 못했습니다. 자막·타임라인·프로젝트 파일은 생성했습니다. FFmpeg 설치 후 서버를 재시작하세요.')
    def message(text):
        j['message']=text;put('jobs',j)
    if entry['driver']=='ffmpeg':
        render_ffmpeg(p,timeline,folder,DATA,entry.get('executable') or ffmpeg,run_command,message)
    else:
        request=video_request(p,timeline,folder,DATA,entry)
        request_file=folder/'video-request.json'
        request_file.write_text(json.dumps(request,ensure_ascii=False,indent=2),encoding='utf-8')
        message('외부 영상 어댑터 실행 중')
        run_command([entry['python'],'-u',entry['script'],str(request_file)],folder)
        validate_video_report(request)
    if not (folder/'final.mp4').is_file() or not (folder/'narration.wav').is_file():
        raise ValueError('영상과 전체 내레이션 파일이 생성되지 않았습니다.')
    check_video_outputs(p,timeline,folder,ffmpeg)
    run_command([ffmpeg,'-v','error','-xerror','-i','final.mp4','-t','0.2','-f','null','-'],folder)

    j['artifacts'].append(dict(label='MP4 다운로드', path=(folder/'final.mp4').relative_to(DATA).as_posix()))
    j['artifacts'].append(dict(label='전체 내레이션 WAV',path=(folder/'narration.wav').relative_to(DATA).as_posix()))
    if p.get('presentation')=='news':
        j['message']='커버·자막·편집 자료 패키지 생성 중'; put('jobs',j)
        cover_scene=timeline[min(1,len(timeline)-1)]
        cover_time=cover_scene['start']+min(1,(cover_scene['end']-cover_scene['start'])/2)
        run_command([ffmpeg,'-y','-ss',str(cover_time),'-i','final.mp4','-frames:v','1','-q:v','2','cover.jpg'],folder)
        export_assets(p,folder,DATA)
        j['artifacts'] += [dict(label='SRT 자막',path=(folder/'captions.srt').relative_to(DATA).as_posix()),
                           dict(label='전체 제작 자료 ZIP',path=(folder/'production-bundle.zip').relative_to(DATA).as_posix()),
                           dict(label='커버 이미지',path=(folder/'cover.jpg').relative_to(DATA).as_posix())]
    j.update(status='done', message='영상 출력 완료'+(' · 일부 장면 무음' if any(not s.get('audio') for s in p['scenes']) else ''))


def maintenance_test_job(j,p,folder):
    entry=j['engine_snapshot']
    if entry['kind']=='tts':
        tts_job(j,p,folder)
    else:
        image=folder/'test-scene.png';make_test_image(image)
        audio=folder/'test-source.wav'
        with wave.open(str(audio),'wb') as wav:
            wav.setparams((1,2,48000,0,'NONE','not compressed'))
            import struct
            wav.writeframes(b''.join(struct.pack('<h',int(1800*math.sin(2*math.pi*440*i/48000))) for i in range(72000)))
        p['scenes'][0].update(image=image.relative_to(DATA).as_posix(),audio=audio.relative_to(DATA).as_posix(),duration=1.5)
        render_job(j,p,folder)
    j.update(status='done',message=entry['name']+' 생성 테스트 완료 · 결과 파일을 확인하세요.')


def worker():
    while True:
        j,p=JOBS.get()
        try:
            RUN_CONTEXT.job=j;check_cancel(j)
            j.update(status='running',started=time.time(), message='작업 준비 중'); put('jobs', j)
            folder=DATA/'outputs'/j['id']; folder.mkdir(parents=True)
            (folder/'project.json').write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding='utf-8')
            j['artifacts'] = [dict(label='작업 원본', path=(folder/'project.json').relative_to(DATA).as_posix())]
            if j.get('type')=='maintenance':
                maintenance_test_job(j,p,folder)
                continue
            if j.get('type') == 'tts':
                tts_job(j, p, folder)
                continue
            if j.get('type') == 'speed':
                speed_job(j,p,folder)
                continue
            render_job(j,p,folder)
        except CancelledJob as e:
            j.update(status='cancelled',message=str(e))
        except Exception as e:
            j.update(status='failed',message=str(e))
        finally:
            j['finished']=time.time();j['elapsed_seconds']=j['finished']-j.get('started',j['created'])
            put('jobs',j)
            if j.get('type')=='maintenance':engines().record_test(j['engine_snapshot'],j)
            JOBS.task_done()
            ACTIVE_PROCESSES.pop(j['id'],None);CANCEL_EVENTS.pop(j['id'],None);RUN_CONTEXT.job=None

class Handler(BaseHTTPRequestHandler):
    def respond(self, obj, code=200):
        data=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)

    def send_file(self,file):
        import mimetypes
        size=file.stat().st_size; start=0; end=size-1; status=200
        requested=self.headers.get('Range')
        if requested:
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',requested.strip())
            try:
                if not match or not any(match.groups()): raise ValueError()
                if not match[1]:
                    count=int(match[2])
                    if count<=0: raise ValueError()
                    start=max(0,size-count)
                else:
                    start=int(match[1]); end=min(size-1,int(match[2])) if match[2] else size-1
                if start>end or start>=size: raise ValueError()
            except ValueError:
                self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.send_header('Content-Length','0'); self.end_headers(); return
            status=206
        self.send_response(status)
        self.send_header('Content-Type',mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges','bytes')
        self.send_header('X-Content-Type-Options','nosniff')
        if file.suffix in ('.html','.js','.css'):self.send_header('Cache-Control','no-cache')
        self.send_header('Content-Length',str(max(0,end-start+1)))
        if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if self.command=='HEAD': return
        try:
            with file.open('rb') as f:
                f.seek(start); remaining=end-start+1
                while remaining>0:
                    chunk=f.read(min(1024*1024,remaining))
                    if not chunk: break
                    self.wfile.write(chunk); remaining-=len(chunk)
        except (BrokenPipeError,ConnectionResetError): pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path=unquote(urlparse(self.path).path)
        if path=='/api/maintenance':return self.respond(engines().view())
        if path=='/api/maintenance/export':return self.respond(engines().load())
        if path=='/api/maintenance/guide':return self.send_file(ROOT/'adapters/README.md')
        if path=='/api/state':
            config=engines().load();default_tts=engines().get(config['defaults']['tts'])
            return self.respond(dict(projects=listing('projects'),jobs=listing('jobs'),ffmpeg=Path(runtime_ffmpeg()).is_file(),tts=any(e['available'] and e['enabled'] for e in engine_catalog() if e['kind']=='tts'),
                                     engines=engine_catalog(),default_engines=config['defaults'],config_revision=config['revision'],
                                     tts_engines={model:tts_ready(model) for model in TTS_MODELS},
                                     service='ax-security-studio',version=APP_VERSION,port=PORT,process_id=os.getpid(),
                                     defaults=dict(tts_model=default_tts.get('model',''),tts_instruct=default_tts.get('instruct','')),
                                     runtime=dict(host='127.0.0.1',device='CPU',workers=1,access='local'),
                                     models_cached={model:any((DATA/'hf-cache'/'hub'/('models--'+model.replace('/','--'))/'snapshots').glob('*')) for model in (QWEN_NEWS,QWEN_FAST)}))
        if path.startswith('/data/'):
            file=(DATA/path[6:]).resolve()
            if not file.is_relative_to(DATA.resolve()) or file.suffix not in ('.png','.jpg','.jpeg','.wav','.mp4','.ass','.srt','.json','.zip'):
                return self.respond({'error':'접근할 수 없습니다.'},403)
        else:
            file=ROOT/'web'/'index.html' if path=='/' else ROOT/'web'/path.lstrip('/')
            if not file.resolve().is_relative_to((ROOT/'web').resolve()): return self.respond({'error':'접근할 수 없습니다.'},403)
        if not file.resolve().is_relative_to(ROOT.resolve()) or not file.is_file(): return self.respond({'error':'파일 없음'},404)
        self.send_file(file)

    def maintenance_request(self,path,body):
        registry=engines()
        if path=='/api/maintenance/save':
            reason=body.get('reason','설정 저장')
            if not isinstance(reason,str) or len(reason)>100:raise ValueError('변경 사유는 100자 이하여야 합니다.')
            registry.save(body['config'],body.get('revision'),reason)
            return self.respond(registry.view())
        if path=='/api/maintenance/restore':
            registry.restore(body.get('target_revision'),body.get('revision'))
            return self.respond(registry.view())
        if path=='/api/maintenance/diagnose':
            entry=registry.get(body.get('id'))
            return self.respond(registry.probe(entry))
        if path=='/api/maintenance/test':
            config=registry.load()
            if config['revision']!=body.get('revision'):raise ConfigConflict('엔진 설정이 변경되었습니다. 다시 불러온 뒤 테스트하세요.')
            entry=registry.get(body.get('id'),config=config)
            diagnostic=registry.probe(entry,config)
            if not diagnostic['available']:raise ValueError(diagnostic['message'])
            if not Path(config['tools'].get('ffmpeg','')).is_file():raise ValueError('배속·영상 검사에 사용할 공통 FFmpeg 경로를 확인하세요.')
            with QUEUE_LOCK:
                if any(j.get('engine_id')==entry['id'] and j.get('type')=='maintenance' and j['status'] in ('queued','running') for j in listing('jobs')):
                    raise ValueError('이 엔진의 생성 테스트가 이미 대기 또는 처리 중입니다.')
                p=new_project({'title':'엔진 생성 테스트'})
                p.update(tts_engine=entry['id'] if entry['kind']=='tts' else config['defaults']['tts'],
                    video_engine=entry['id'] if entry['kind']=='video' else config['defaults']['video'],
                    tts_model=entry.get('model',''),tts_instruct=entry.get('instruct',''),
                    tts_chunking=entry.get('chunking','sentence'),tts_dtype=entry.get('dtype','float32'))
                p['scenes'][0].update(title='연결 테스트',speech='오늘의 보안 소식입니다.',subtitle='엔진 연결 테스트',duration=1.5)
                j=dict(id=str(uuid.uuid4()),project_id=None,title=entry['name']+' 연결 테스트',type='maintenance',
                    engine_id=entry['id'],engine_name=entry['name'],engine_snapshot=registry.snapshot(entry,config),
                    support_ffmpeg=config['tools'].get('ffmpeg',''),status='queued',message='생성 테스트 대기 중',created=time.time())
                CANCEL_EVENTS[j['id']]=threading.Event();put('jobs',j);JOBS.put((j,copy.deepcopy(p)))
            return self.respond(j)
        return self.respond({'error':'알 수 없는 유지보수 요청'},404)

    def do_POST(self):
        try:
            origin=self.headers.get('Origin')
            if origin and urlparse(origin).netloc!=self.headers.get('Host'):
                return self.respond({'error':'다른 사이트에서 보낸 요청은 허용하지 않습니다.'},403)
            length=int(self.headers.get('Content-Length',0))
            if length>35_000_000: return self.respond({'error':'파일은 약 25MB 이하로 업로드하세요.'},413)
            body=json.loads(self.rfile.read(length) or b'{}'); path=urlparse(self.path).path
            if path.startswith('/api/maintenance/'):
                return self.maintenance_request(path,body)
            if path=='/api/projects/new':
                p=create_project(body);validate(p);put('projects',p);return self.respond(p)
            if path=='/api/projects/import':
                text = body.get('markdown', '')
                if not isinstance(text,str) or len(text)>200000: raise ValueError('문서가 너무 큽니다.')
                p=parse_document(text)
                defaults=create_project({});defaults.update(p);p=defaults
                validate(p); put('projects',p); return self.respond(p)
            if path in ('/api/projects/duplicate','/api/projects/archive','/api/projects/script'):
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT body FROM projects WHERE id=?',(body['id'],)).fetchone()
                    if not row:raise ValueError('프로젝트가 없습니다.')
                    p=json.loads(row[0])
                    if p['version']!=body.get('version'):return self.respond({'error':'다른 창에서 변경되었습니다. 새로고침 후 다시 시도하세요.'},409)
                    if path.endswith('/duplicate'):p=duplicate_project(p)
                    elif path.endswith('/archive'):p.update(archived=bool(body.get('archived',True)),version=p['version']+1,updated=time.time())
                    else:
                        p['scenes']=prepare_script(body.get('script',''));reset_review(p)
                        p['script_draft']=''
                        p.update(version=p['version']+1,updated=time.time())
                        p.pop('image_plan',None);p.pop('image_plan_file',None)
                    validate(p)
                    db.execute('INSERT OR REPLACE INTO projects VALUES (?,?)',(p['id'],json.dumps(p,ensure_ascii=False)))
                return self.respond(p)
            if path=='/api/projects/save':
                p=body; validate(p)
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT body FROM projects WHERE id=?',(p['id'],)).fetchone()
                    if not row: raise ValueError('프로젝트가 없습니다.')
                    old=json.loads(row[0])
                    if old['version']!=p['version']: return self.respond({'error':'다른 창에서 수정되었습니다. 새로고침 후 다시 시도하세요.'},409)
                    changed=content_changed(old,p)
                    if changed:reset_review(p)
                    if p.get('state')=='approved' and old.get('state')!='approved':
                        if not all(p.get('review_checks',{}).get(key) for key in REVIEW_KEYS) or not p.get('reviewer','').strip():
                            raise ValueError('검수자 이름과 네 가지 검수 항목을 확인하세요.')
                    # Invalidate a plan when its exact input changes.
                    article=p.get('article_text','').strip()
                    old_article=old.get('article_text','').strip()
                    if article!=old_article or (not article and [s.get('subtitle') for s in p['scenes']]!=[s.get('subtitle') for s in old['scenes']]):
                        p.pop('image_plan',None);p.pop('image_plan_file',None)
                    for s in p['scenes']:
                        previous=next((x for x in old['scenes'] if x['id']==s['id']),None)
                        if previous and s.get('audio')!=previous.get('audio'):
                            s.update(audio_source=None,audio_source_metadata=None,audio_speed=None,tts_metadata=None)
                        elif s.get('tts_metadata') and s['speech'].strip()!=s['tts_metadata']['speech']:
                            s.update(audio=None, tts_metadata=None, audio_source=None, audio_source_metadata=None, audio_speed=None)
                    p['version']+=1
                    p['created']=old.get('created',time.time());p['updated']=time.time()
                    db.execute('UPDATE projects SET body=? WHERE id=?',(json.dumps(p,ensure_ascii=False),p['id']))
                return self.respond(p)
            if path=='/api/image-plan':
                with connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    row=db.execute('SELECT body FROM projects WHERE id=?',(body['id'],)).fetchone()
                    if not row: raise ValueError('프로젝트가 없습니다.')
                    p=json.loads(row[0])
                    if p['version']!=body.get('version'): return self.respond({'error':'프로젝트가 변경되었습니다. 새로고침 후 다시 시도하세요.'},409)
                    article=p.get('article_text','').strip()
                    origin='article_text' if article else 'scene_subtitles'
                    if not article: article='\n\n'.join(s['subtitle'] for s in p['scenes'])
                    plan=plan_images(article)
                    plan.update(input_origin=origin,project_id=p['id'])
                    folder=DATA/'plans';folder.mkdir(exist_ok=True)
                    file=folder/(str(uuid.uuid4())+'.json')
                    file.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
                    p.update(image_plan=plan,image_plan_file=file.relative_to(DATA).as_posix(),version=p['version']+1)
                    db.execute('UPDATE projects SET body=? WHERE id=?',(json.dumps(p,ensure_ascii=False),p['id']))
                return self.respond(p)
            if path=='/api/upload':
                ext=Path(body['name']).suffix.lower()
                if ext not in ('.png','.jpg','.jpeg','.wav'): raise ValueError('PNG/JPG 이미지 또는 PCM WAV 음성을 사용하세요.')
                content=base64.b64decode(body['base64'],validate=True)
                if ext=='.png' and not content.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('올바른 PNG 이미지를 선택하세요.')
                if ext in ('.jpg','.jpeg') and not content.startswith(b'\xff\xd8'):raise ValueError('올바른 JPEG 이미지를 선택하세요.')
                folder=DATA/'uploads'; folder.mkdir(exist_ok=True); file=folder/(str(uuid.uuid4())+ext); file.write_bytes(content)
                if ext=='.wav':
                    try:
                        with wave.open(str(file)) as w: duration=w.getnframes()/w.getframerate()
                    except Exception:
                        file.unlink(); raise ValueError('지원되는 PCM WAV 파일이 아닙니다.')
                else: duration=None
                return self.respond(dict(path=file.relative_to(DATA).as_posix(),duration=duration))
            if path=='/api/jobs/cancel':
                with QUEUE_LOCK:
                    j=get('jobs',body['id'])
                    if not j:raise ValueError('작업이 없습니다.')
                    if j['status'] not in ('queued','running'):raise ValueError('대기 또는 실행 중인 작업만 취소할 수 있습니다.')
                    CANCEL_EVENTS.setdefault(j['id'],threading.Event()).set()
                    if j['status']=='queued':
                        j.update(status='cancelled',message='사용자가 대기 작업을 취소했습니다.',finished=time.time(),elapsed_seconds=0)
                        put('jobs',j)
                    proc=ACTIVE_PROCESSES.get(j['id'])
                    if proc and proc.poll() is None:terminate_process(proc)
                    # The worker owns terminal state; avoid racing its final write.
                return self.respond(dict(id=j['id'],cancel_requested=True))
            if path in ('/api/render', '/api/tts', '/api/audio-speed'):
                p=get('projects',body['id'])
                if not p: raise ValueError('프로젝트가 없습니다.')
                if p.get('archived'):raise ValueError('보관함에서 복원한 뒤 작업하세요.')
                validate(p)
                kind={'/api/tts':'tts','/api/audio-speed':'speed','/api/render':'render'}[path]
                if kind=='speed' and not any(s.get('audio') for s in p['scenes']): raise ValueError('변환할 음성이 없습니다.')
                if kind=='tts':
                    entry=engines().resolve_tts(p,True)
                    if not engines().probe(entry)['available']:raise ValueError('선택한 TTS 엔진의 실행 경로를 확인하세요.')
                    chosen=[s for s in p['scenes'] if not body.get('scene_id') or s['id']==body['scene_id']]
                    if not chosen or any(not s['speech'].strip() for s in chosen): raise ValueError('음성 원고를 입력하세요.')
                    if sum(len(s['speech']) for s in chosen)>12000: raise ValueError('한 번에 12,000자 이하로 생성하세요.')
                    if any(j.get('type')=='tts' and j['project_id']==p['id'] and j['status'] in ('queued','running') for j in listing('jobs')):
                        raise ValueError('이 프로젝트의 음성이 이미 생성 대기 또는 처리 중입니다.')
                with QUEUE_LOCK:
                    if any(j.get('type')==kind and j['project_id']==p['id'] and j['status'] in ('queued','running') for j in listing('jobs')):
                        raise ValueError('같은 종류의 작업이 이미 대기 또는 처리 중입니다.')
                    j=dict(id=str(uuid.uuid4()),project_id=p['id'],project_version=p['version'],title=p['title'],type=kind,scene_id=body.get('scene_id'),status='queued',message='작업 대기 중',created=time.time())
                    config=engines().load()
                    if kind!='speed':
                        entry=engines().resolve_tts(p,True,config) if kind=='tts' else engines().get(p.get('video_engine','ffmpeg'),'video',True,config)
                        j['engine_snapshot']=engines().snapshot(entry,config);j['engine_name']=entry['name']
                    j['support_ffmpeg']=config['tools'].get('ffmpeg','')
                    CANCEL_EVENTS[j['id']]=threading.Event();put('jobs',j);JOBS.put((j,copy.deepcopy(p)))
                return self.respond(j)
            return self.respond({'error':'알 수 없는 요청'},404)
        except ConfigConflict as e:self.respond({'error':str(e)},409)
        except (ValueError,KeyError,TypeError) as e: self.respond({'error':str(e)},400)
        except Exception as e: self.respond({'error':str(e)},500)

class StudioHTTPServer(ThreadingHTTPServer):
    allow_reuse_address=False
    def server_bind(self):
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

if __name__=='__main__':
    recover_jobs()
    httpd = StudioHTTPServer(('127.0.0.1',PORT),Handler)
    threading.Thread(target=worker,daemon=True).start()
    print(f'AX Security Studio: http://127.0.0.1:{PORT}',flush=True)
    httpd.serve_forever()
