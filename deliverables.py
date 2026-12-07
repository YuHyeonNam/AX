"""Export finished video assets without including runtime caches or private settings."""
import copy
import json
from pathlib import Path
import re
import zipfile


def srt_time(ass):
    h,m,s=ass.split(':'); ms=round((int(h)*3600+int(m)*60+float(s))*1000)
    return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'


def export_assets(project,folder,data):
    folder=Path(folder); data=Path(data)
    entries=[]
    for line in (folder/'captions.ass').read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('Dialogue:'): continue
        fields=line.split(',',9)
        if len(fields)!=10 or fields[3]!='Default': continue
        text=re.sub(r'\{[^}]*\}','',fields[9]).replace('\\N','\n')
        entries.append(f'{len(entries)+1}\n{srt_time(fields[1])} --> {srt_time(fields[2])}\n{text}\n')
    (folder/'captions.srt').write_text('\n'.join(entries),encoding='utf-8-sig')
    metadata={k:project.get(k) for k in ('title','source','hashtags','speech_rate','video_date')}
    engines=sorted({(s.get('tts_metadata') or {}).get('engine','uploaded audio') for s in project['scenes'] if s.get('audio')})
    metadata.update(image_generation='Built-in image_gen; generated assets, not documentary evidence',
                    voice_engines=engines,voice_speakers=sorted({(s.get('tts_metadata') or {}).get('speaker','uploaded audio') for s in project['scenes'] if s.get('audio')}),image_motion=bool(project.get('image_motion',False)),
                    subtitle_timing='Known speech segment timings where available; proportional caption pages')
    (folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'script.md').write_text('# '+project['title']+'\n\n'+'\n\n'.join('## '+s['title']+'\n\n'+s['subtitle'] for s in project['scenes'])+'\n\n출처: '+project.get('source',''),encoding='utf-8')
    portable=copy.deepcopy(project)
    archive=folder/'production-bundle.tmp.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as bundle:
        for name in ('final.mp4','narration.wav','captions.ass','captions.srt','timeline.json','script.md','metadata.json','cover.jpg'):
            if (folder/name).is_file(): bundle.write(folder/name,name)
        added=set(); image_map={}
        for i,s in enumerate(portable['scenes'],1):
            for key,dest in [('image',f'images/scene-{i:02}.png'),('audio',f'audio/scene-{i:02}-speed.wav'),('audio_source',f'audio/originals/scene-{i:02}.wav')]:
                if not s.get(key): continue
                source=(data/s[key]).resolve()
                if not source.is_relative_to(data.resolve()): raise ValueError('Asset outside project data')
                if key=='image':
                    if str(source) in image_map: dest=image_map[str(source)]
                    else:
                        dest='images/'+source.name
                        if dest in added: dest=f'images/{source.stem}-{i:02}{source.suffix}'
                        image_map[str(source)]=dest
                if dest not in added: bundle.write(source,dest); added.add(dest)
                s[key]=dest
            if s.get('tts_metadata'): s['tts_metadata']['output']=s.get('audio')
            if s.get('audio_source_metadata'): s['audio_source_metadata']['output']=s.get('audio_source')
        if project.get('image_prompt_manifest'):
            promptset=(data/project['image_prompt_manifest']).resolve()
            if not promptset.is_relative_to(data.resolve()): raise ValueError('Prompt manifest outside project data')
            if promptset.is_file():
                prompt_entries=json.loads(promptset.read_text(encoding='utf-8'))
                for entry in prompt_entries:
                    if entry.get('file'): entry['file']='images/'+Path(entry['file']).name
                bundle.writestr('image-prompts.json',json.dumps(prompt_entries,ensure_ascii=False,indent=2))
                portable['image_prompt_manifest']='image-prompts.json'
        bundle.writestr('project.json',json.dumps(portable,ensure_ascii=False,indent=2))
        if project.get('image_plan'):
            bundle.writestr('image-plan.json',json.dumps(project['image_plan'],ensure_ascii=False,indent=2))
        bundle.writestr('README.txt','완성 영상: final.mp4\n자막: captions.srt / captions.ass\n이미지: images/\n음성: audio/ (배속) / audio/originals/ (원본)\nproject.json의 미디어 경로는 이 ZIP 루트 기준입니다.\n설명용 AI 이미지와 AI 음성으로 제작했습니다.\n')
    archive.replace(folder/'production-bundle.zip')
