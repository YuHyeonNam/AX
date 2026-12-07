"""Versioned local engine configuration. Saving never installs or executes code."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid
from workflow import QWEN_NEWS, QWEN_FAST, NEWS_INSTRUCTION

LOCK=threading.RLock()

class ConfigConflict(ValueError):pass

def fingerprint(entry):
    return hashlib.sha256(json.dumps(entry,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def detect_ffmpeg():
    candidates=[os.environ.get('FFMPEG_PATH'),shutil.which('ffmpeg'),
        str(Path(os.environ.get('LOCALAPPDATA',''))/'Microsoft/WinGet/Links/ffmpeg.exe')]
    return next((str(Path(p).resolve()) for p in candidates if p and Path(p).is_file()),'')

class EngineRegistry:
    def __init__(self,root,data):
        self.root=Path(root).resolve();self.folder=Path(data)/'maintenance'
        self.file=self.folder/'engines.json';self.history=self.folder/'history'

    def initial(self):
        python=str(self.root/'.venv-tts/Scripts/python.exe')
        entries=[]
        for id,name,model,chunking,instruction in [
            ('qwen-news','Qwen 1.7B 뉴스 음성',QWEN_NEWS,'paragraph',NEWS_INSTRUCTION),
            ('qwen-fast','Qwen 0.6B 시험용',QWEN_FAST,'sentence','')]:
            entries.append(dict(id=id,kind='tts',name=name,driver='python',enabled=True,
                python=python,script=str(self.root/'tts_runner.py'),model=model,
                instruct=instruction,chunking=chunking,dtype='float32',version='',
                source_url='https://github.com/QwenLM/Qwen3-TTS',license_note=''))
        entries.append(dict(id='melo-korean',kind='tts',name='MeloTTS 한국어',driver='python',enabled=False,
            python=str(self.root/'.venv-melo/Scripts/python.exe'),script=str(self.root/'melo_runner.py'),
            model='myshell-ai/MeloTTS-Korean',instruct='',chunking='sentence',dtype='float32',
            version='',source_url='https://github.com/myshell-ai/MeloTTS',license_note='기존 비교 환경'))
        entries.append(dict(id='ffmpeg',kind='video',name='FFmpeg',driver='ffmpeg',enabled=True,
            python='',script='',model='',instruct='',chunking='sentence',dtype='float32',
            version='',source_url='https://ffmpeg.org/',license_note='배포한 빌드의 라이선스 확인'))
        return dict(schema=1,revision=0,updated=time.time(),defaults=dict(tts='qwen-news',video='ffmpeg'),
                    tools=dict(ffmpeg=detect_ffmpeg()),engines=entries)

    def _write(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(path)

    def load(self):
        with LOCK:
            if not self.file.exists():
                initial=self.initial();self._write(self.file,initial);self._write(self.history/'0.json',initial)
            return json.loads(self.file.read_text(encoding='utf-8'))

    def validate(self,config,previous=None):
        if not isinstance(config,dict):raise ValueError('엔진 설정은 JSON 객체여야 합니다.')
        if config.get('schema',1)!=1:raise ValueError('지원하지 않는 엔진 설정 형식입니다.')
        items=config.get('engines')
        if not isinstance(items,list) or not 1<=len(items)<=40:raise ValueError('엔진은 1~40개까지 등록할 수 있습니다.')
        known={}
        for entry in items:
            if not isinstance(entry,dict):raise ValueError('엔진 항목이 올바르지 않습니다.')
            if not re.fullmatch(r'[a-z][a-z0-9-]{1,63}',entry.get('id','')):raise ValueError('엔진 ID는 영문 소문자·숫자·하이픈으로 2~64자입니다.')
            if entry['id'] in known:raise ValueError('중복된 엔진 ID입니다.')
            known[entry['id']]=entry
            if entry.get('kind') not in ('tts','video'):raise ValueError('엔진 종류가 올바르지 않습니다.')
            if entry.get('driver') not in (('python',) if entry['kind']=='tts' else ('ffmpeg','python')):raise ValueError('지원하지 않는 연결 방식입니다.')
            if not isinstance(entry.get('enabled'),bool):raise ValueError('사용 여부를 선택하세요.')
            for key,maximum in [('name',100),('python',2000),('script',2000),('executable',2000),('model',240),('instruct',1000),('version',100),('source_url',2000),('license_note',1000)]:
                if not isinstance(entry.get(key,''),str) or len(entry.get(key,''))>maximum:raise ValueError(f'{key} 값이 너무 길거나 올바르지 않습니다.')
            if not entry.get('name','').strip():raise ValueError('엔진 이름을 입력하세요.')
            if entry.get('dtype','float32') not in ('float32','bfloat16'):raise ValueError('실행 형식이 올바르지 않습니다.')
            if entry.get('chunking','sentence') not in ('sentence','paragraph'):raise ValueError('원고 분절 방식이 올바르지 않습니다.')
            if entry.get('source_url') and not entry['source_url'].startswith(('https://','http://')):raise ValueError('저장소 주소는 http 또는 https 주소여야 합니다.')
            if entry['driver']=='python':
                for key in ('python','script'):
                    path=Path(entry.get(key,''))
                    if not path.is_absolute():raise ValueError('Python과 어댑터는 로컬 절대 경로를 입력하세요.')
                if Path(entry['script']).suffix.lower()!='.py':raise ValueError('어댑터 파일은 .py 형식입니다.')
            if entry.get('executable') and not Path(entry['executable']).is_absolute():raise ValueError('영상 FFmpeg는 절대 경로를 입력하세요.')
        defaults=config.get('defaults',{})
        for kind in ('tts','video'):
            entry=known.get(defaults.get(kind))
            if not entry or entry['kind']!=kind or not entry['enabled']:raise ValueError('기본 엔진은 사용 중인 해당 종류의 엔진이어야 합니다.')
        if previous:
            for old in previous['engines']:
                entry=known.get(old['id'])
                if not entry:raise ValueError('등록 엔진은 삭제 대신 사용 중지하세요. 기존 프로젝트 연결을 보존합니다.')
                if entry['kind']!=old['kind']:raise ValueError('기존 엔진 종류는 바꿀 수 없습니다.')
        ffmpeg=config.get('tools',{}).get('ffmpeg','')
        if not isinstance(ffmpeg,str) or len(ffmpeg)>2000 or (ffmpeg and not Path(ffmpeg).is_absolute()):raise ValueError('공통 FFmpeg 도구는 절대 경로를 입력하세요.')

    def save(self,config,expected_revision,action='설정 저장'):
        with LOCK:
            current=self.load()
            if current['revision']!=expected_revision:raise ConfigConflict('다른 창에서 설정이 변경되었습니다. 다시 불러온 뒤 저장하세요.')
            self.validate(config,current)
            saved=dict(schema=1,revision=current['revision']+1,updated=time.time(),action=action,
                defaults=copy.deepcopy(config['defaults']),tools=copy.deepcopy(config['tools']),engines=copy.deepcopy(config['engines']))
            self._write(self.history/f"{saved['revision']}.json",saved);self._write(self.file,saved)
            return saved

    def restore(self,revision,expected_revision):
        with LOCK:
            if not isinstance(revision,int) or revision<0:raise ValueError('설정 버전이 올바르지 않습니다.')
            file=self.history/f'{revision}.json'
            if not file.is_file():raise ValueError('설정 이력이 없습니다.')
            target=json.loads(file.read_text(encoding='utf-8'));current=self.load()
            # Keep newer registered IDs disabled when restoring an older configuration.
            old_ids={e['id'] for e in target['engines']}
            target['engines'] += [dict(e,enabled=False) for e in current['engines'] if e['id'] not in old_ids]
            return self.save(target,expected_revision,f'설정 v{revision} 복원')

    def get(self,id,kind=None,enabled=False,config=None):
        config=config or self.load()
        entry=next((e for e in config['engines'] if e['id']==id),None)
        if not entry or (kind and entry['kind']!=kind):raise ValueError('등록된 엔진을 찾을 수 없습니다.')
        if enabled and not entry['enabled']:raise ValueError('사용 중지된 엔진입니다. 유지보수에서 활성화하세요.')
        return copy.deepcopy(entry)

    def resolve_tts(self,project,enabled=False,config=None):
        config=config or self.load();id=project.get('tts_engine')
        if not id:
            model=project.get('tts_model',QWEN_FAST)
            id=next((e['id'] for e in config['engines'] if e['kind']=='tts' and e.get('model')==model),None)
        return self.get(id,'tts',enabled,config)

    def probe(self,entry,config=None):
        config=config or self.load();missing=[]
        if entry['driver']=='python':
            for key,label in [('python','Python 실행 파일'),('script','어댑터 파일')]:
                if not Path(entry.get(key,'')).is_file():missing.append(label)
        if entry['driver']=='ffmpeg' and not Path(entry.get('executable') or config['tools'].get('ffmpeg','')).is_file():missing.append('FFmpeg 실행 파일')
        return dict(available=not missing,message='실행 경로 확인됨 · 생성 테스트로 동작을 확인하세요.' if not missing else '찾을 수 없음: '+', '.join(missing),fingerprint=fingerprint(entry))

    def snapshot(self,entry,config=None):
        config=config or self.load();result=copy.deepcopy(entry)
        result['configuration_revision']=config['revision'];result['fingerprint']=fingerprint(entry)
        result['ffmpeg']=config['tools'].get('ffmpeg','')
        if entry['driver']=='python' and Path(entry['script']).is_file():result['script_sha256']=hashlib.sha256(Path(entry['script']).read_bytes()).hexdigest()
        return result

    def view(self):
        config=self.load()
        history=[]
        for path in sorted(self.history.glob('*.json'),key=lambda p:int(p.stem),reverse=True)[:30]:
            old=json.loads(path.read_text(encoding='utf-8'))
            history.append(dict(revision=old['revision'],updated=old['updated'],action=old.get('action','최초 설정')))
        return dict(config=config,history=history,diagnostics={e['id']:self.probe(e,config) for e in config['engines']},
                    tests=self.tests(),guide='adapters/README.md')

    def tests(self):
        file=self.folder/'tests.json'
        with LOCK:return json.loads(file.read_text(encoding='utf-8')) if file.exists() else {}

    def record_test(self,entry,job):
        with LOCK:
            tests=self.tests();tests[entry['id']]=dict(job_id=job['id'],status=job['status'],
                message=job['message'],finished=job.get('finished',time.time()),
                fingerprint=entry['fingerprint'],elapsed_seconds=job.get('elapsed_seconds'))
            self._write(self.folder/'tests.json',tests)

def verify_snapshot(entry):
    if entry.get('script_sha256'):
        script=Path(entry['script'])
        if not script.is_file() or hashlib.sha256(script.read_bytes()).hexdigest()!=entry['script_sha256']:
            raise ValueError('등록 후 어댑터 파일이 변경되었습니다. 새 설정으로 작업을 다시 등록하세요.')
