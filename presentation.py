"""Shared news presentation: ASS typography and portrait video composition."""
from urllib.parse import urlparse


def profile(project):
    return (1080,1920,30) if project.get('presentation')=='news' else (720,1280,24)


def ass_header(project):
    w,h,_=profile(project)
    prefix=f'[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n[V4+ Styles]\n'
    prefix+='Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
    if project.get('presentation')=='news':
        prefix+='Style: Default,Malgun Gothic,52,&H00FFFFFF,&H00FFFFFF,&H00201610,&H80000000,-1,0,0,0,100,100,0,0,1,2.5,1,2,76,110,255,1\n'
        prefix+='Style: Brand,Malgun Gothic,28,&H00B5DF64,&H00B5DF64,&H00201610,&H00000000,-1,0,0,0,100,100,2,0,1,0,0,8,64,64,68,1\n'
        prefix+='Style: Headline,Malgun Gothic,68,&H00FFFFFF,&H00FFFFFF,&H00201610,&H00000000,-1,0,0,0,100,100,0,0,1,1,1,8,64,64,130,1\n'
        prefix+='Style: Chapter,Malgun Gothic,32,&H00B5DF64,&H00B5DF64,&H00201610,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,8,64,64,320,1\n'
        prefix+='Style: Disclosure,Malgun Gothic,23,&H00CBD0D7,&H00CBD0D7,&H00201610,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,64,64,120,1\n'
    else:
        prefix+='Style: Default,Malgun Gothic,36,&H00FFFFFF,&H00FFFFFF,&H00101827,&H80000000,0,0,0,0,100,100,0,0,1,3,0,2,50,50,170,1\n'
    return prefix+'[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'


def decorations(project,timeline,timecode,escape):
    if project.get('presentation')!='news': return []
    events=[]
    host=urlparse(project.get('source','')).hostname or '원문 기사'
    source_label='The Hacker News' if host=='thehackernews.com' else host.removeprefix('www.')
    for i,(s,t) in enumerate(zip(project['scenes'],timeline)):
        a,b=timecode(t['start']),timecode(t['end'])
        heading=project.get('display_title') or project['title']
        if i==0: heading='AI허브\n오늘의 보안 브리핑'
        elif i==len(timeline)-1: heading='업데이트는 최신으로\n의심 링크는 확인부터'
        chapter=s['title'] if i in (0,len(timeline)-1) else f'{i:02d}  /  '+s['title']
        brand='AI허브   /   SECURITY BRIEF'+('   /   '+project['video_date'] if project.get('video_date') else '')
        for style,text in [('Brand',brand),
                           ('Headline',heading),('Chapter',chapter),
                           ('Disclosure','출처: '+source_label+'  ·  설명용 AI 재구성 이미지')]:
            events.append(f'Dialogue: 1,{a},{b},{style},,0,0,0,,{escape(text)}')
    return events


def video_filter(project,index,duration):
    w,h,fps=profile(project)
    base=f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}'
    if project.get('presentation')=='news':
        if project.get('image_motion',False):
            step=.06/max(1,duration*fps)
            zoom=f'min(1.06,1+on*{step:.10f})' if index%2==0 else f'max(1,1.06-on*{step:.10f})'
            base+=f",zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={fps}:s={w}x{h}:fps={fps}"
        base+=f',drawbox=x=0:y=0:w=iw:h=420:color=0x08101e@0.38:t=fill'
        base+=f',drawbox=x=0:y=ih-430:w=iw:h=430:color=0x08101e@0.60:t=fill'
    return base+f',fps={fps},setsar=1'
