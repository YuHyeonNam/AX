"""Project defaults and plain-text scene preparation for the local studio."""
import copy
import re
import time
import uuid

QWEN_NEWS = 'Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice'
QWEN_FAST = 'Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice'
NEWS_INSTRUCTION = ('Read in fluent, natural Korean as a calm professional news narrator. '
    'Use clear pronunciation, connected phrasing and natural sentence pauses. '
    'Keep a neutral, steady tone. Avoid exaggerated emotion, singsong intonation or reading each word separately.')
REVIEW_KEYS = ('facts', 'voice', 'images', 'timing')


def scene(text='', title='첫 번째 장면'):
    return dict(id=str(uuid.uuid4()), title=title, subtitle=text, speech=text,
                prompt='', duration=8, image=None, audio=None)


def new_project(body):
    stamp=time.time()
    return dict(id=str(uuid.uuid4()), title=(body.get('title') or '제목 없는 프로젝트').strip(),
        team=(body.get('team') or '콘텐츠팀').strip(), source=body.get('source',''),
        article_text=body.get('article_text',''), state='draft', version=0,
        created=stamp, updated=stamp, archived=False, reviewer='', review_notes='',
        review_checks={key:False for key in REVIEW_KEYS}, presentation='news',
        image_motion=False, speech_rate=1.3, scene_pause=0,
        tts_model=QWEN_NEWS, tts_dtype='float32', tts_chunking='paragraph',
        tts_instruct=NEWS_INSTRUCTION, require_complete_assets=True,
        scenes=[scene()])


def prepare_script(text):
    """Split a user-written script. This does not summarize or call an LLM."""
    if not isinstance(text,str) or not text.strip() or len(text)>12000:
        raise ValueError('쇼츠 원고를 1~12,000자로 입력하세요.')
    paragraphs=[p.strip() for p in re.split(r'\n\s*\n|\[\d+:\d{2}\]\s*',text) if p.strip()]
    pieces=[]
    for paragraph in paragraphs:
        # Keep narration chunks manageable without dropping or rewriting words.
        remaining=paragraph
        while len(remaining)>320:
            boundary=remaining.rfind('. ',0,320)
            boundary=boundary+1 if boundary>60 else remaining.rfind(' ',60,320)
            if boundary<0:boundary=320
            pieces.append(remaining[:boundary].strip());remaining=remaining[boundary:].strip()
        if remaining:pieces.append(remaining)
    if len(pieces)>30:raise ValueError('원고를 30개 이하의 장면으로 나누어 입력하세요.')
    return [scene(text,f'장면 {i+1:02d}') for i,text in enumerate(pieces)]


def reset_review(project):
    project['review_checks']={key:False for key in REVIEW_KEYS}
    if project.get('state')=='approved':project['state']='review'


def content_changed(old,new):
    keys=('title','source','article_text','presentation','image_motion','speech_rate',
          'scene_pause','tts_model','tts_engine','video_engine','tts_instruct','tts_chunking','tts_dtype','scenes')
    return any(old.get(key)!=new.get(key) for key in keys)


def duplicate_project(project):
    result=copy.deepcopy(project); stamp=time.time()
    result.update(id=str(uuid.uuid4()),title=project['title']+' 사본',version=0,
                  created=stamp,updated=stamp,archived=False,state='draft')
    # Media files are immutable and may be shared; scene IDs must be independent.
    for item in result['scenes']:item['id']=str(uuid.uuid4())
    for key in ('image_plan','image_plan_file'):result.pop(key,None)
    reset_review(result)
    return result
