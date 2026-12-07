"""Rendering and adapter output validation, independent of HTTP/UI/storage."""
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import wave
import zlib
from presentation import profile,video_filter

def render_ffmpeg(project,timeline,folder,data,ffmpeg,run,message):
    folder=Path(folder);data=Path(data);parts=[]
    width,height,fps=profile(project)
    for i,(scene,timing) in enumerate(zip(project['scenes'],timeline)):
        message(f'장면 {i+1}/{len(timeline)} 영상 합성 중')
        duration=timing['end']-timing['start'];args=[ffmpeg,'-y']
        if scene.get('image'):args+=['-loop','1','-framerate','1','-i',str(data/scene['image'])]
        else:args+=['-f','lavfi','-i',f'color=c=0x101e35:s={width}x{height}:r={fps}']
        name=f'part{i:03}.mp4';parts.append(name)
        args+=['-frames:v',str(max(1,round(duration*fps))),'-vf',video_filter(project,i,duration),'-r',str(fps),
               '-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-an',name]
        run(args,folder)
    (folder/'concat.txt').write_text('\n'.join("file '"+n+"'\nduration "+str(t['end']-t['start']) for n,t in zip(parts,timeline)),encoding='utf-8')
    message('전체 음성 합치기 및 음량 정리 중')
    audio_args=[ffmpeg,'-y'];filters=[]
    for i,(scene,timing) in enumerate(zip(project['scenes'],timeline)):
        duration=timing['end']-timing['start']
        if scene.get('audio'):audio_args+=['-i',str(data/scene['audio'])]
        else:audio_args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
        filters.append(f'[{i}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad=whole_dur={duration},atrim=duration={duration},asetpts=PTS-STARTPTS[a{i}]')
    filters.append(''.join(f'[a{i}]' for i in range(len(timeline)))+f'concat=n={len(timeline)}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]')
    audio_args+=['-filter_complex',';'.join(filters),'-map','[aout]','-c:a','pcm_s16le','narration.wav']
    run(audio_args,folder)
    message('자막을 넣어 최종 영상 인코딩 중')
    run([ffmpeg,'-y','-f','concat','-safe','0','-i','concat.txt','-i','narration.wav','-map','0:v:0','-map','1:a:0',
         '-vf',f'subtitles=captions.ass,fps={fps}','-frames:v',str(round(timeline[-1]['end']*fps)),
         '-c:v','libx264','-preset','veryfast','-crf','20','-c:a','aac','-b:a','160k','-ar','48000',
         '-shortest','-movflags','+faststart','final.mp4'],folder)
    for name in parts:(folder/name).unlink()

def wav_info(path):
    with wave.open(str(path)) as wav:
        duration=wav.getnframes()/wav.getframerate()
        if wav.getcomptype()!='NONE' or wav.getnchannels() not in (1,2) or not .05<=duration<=7200:
            raise ValueError('어댑터가 올바른 PCM WAV를 생성하지 않았습니다.')
        return duration

def validate_tts_report(request,report,entry):
    results=report.get('results',[])
    expected={item['id']:item for item in request['items']}
    if len(results)!=len(expected) or {r.get('id') for r in results}!=set(expected):raise ValueError('TTS 결과의 장면 목록이 요청과 다릅니다.')
    for result in results:
        item=expected[result['id']];target=Path(item['output']).resolve()
        if Path(result.get('output','')).resolve()!=target or not target.is_file():raise ValueError('TTS 결과 파일은 요청한 출력 경로에 저장해야 합니다.')
        duration=wav_info(target)
        if duration>120:raise ValueError('장면 음성은 120초 이하여야 합니다.')
        if result.get('speech','').strip()!=item['speech'].strip():raise ValueError('TTS 결과 원고가 요청 원고와 다릅니다.')
        for chunk in result.get('chunks',[]):
            a,b=float(chunk['start']),float(chunk['end'])
            if not math.isfinite(a+b) or not 0<=a<=b<=duration+.05:raise ValueError('음성 구간 시간이 올바르지 않습니다.')
        result.update(duration=duration,engine=request['model'],adapter_id=entry['id'],
                      adapter_fingerprint=entry['fingerprint'],instruct=request['instruct'])
        result.setdefault('speaker','adapter-default')
    return report

def check_video_outputs(project,timeline,folder,ffmpeg):
    probe=Path(ffmpeg).with_name('ffprobe.exe' if Path(ffmpeg).suffix.lower()=='.exe' else 'ffprobe')
    if not probe.is_file():probe=Path(shutil.which('ffprobe') or str(probe))
    if not probe.is_file():raise ValueError('영상 호환성 검사에 필요한 ffprobe를 공통 FFmpeg 옆에 준비하세요.')
    result=subprocess.run([str(probe),'-v','error','-show_streams','-show_format','-of','json',str(Path(folder)/'final.mp4')],capture_output=True,text=True,encoding='utf-8',timeout=20,check=True)
    info=json.loads(result.stdout)
    video=next((s for s in info['streams'] if s['codec_type']=='video'),None)
    audio=next((s for s in info['streams'] if s['codec_type']=='audio'),None)
    width,height,fps=profile(project);duration=timeline[-1]['end']
    if not video or not audio:raise ValueError('출력 영상에 영상·음성 트랙이 모두 있어야 합니다.')
    numerator,denominator=map(int,video['r_frame_rate'].split('/'))
    if (video['width'],video['height'])!=(width,height) or not denominator or abs(numerator/denominator-fps)>.01:
        raise ValueError('영상 어댑터의 해상도 또는 fps가 프로젝트 설정과 다릅니다.')
    if video['codec_name']!='h264' or video.get('pix_fmt')!='yuv420p' or audio['codec_name']!='aac':
        raise ValueError('웹 재생용 H.264 yuv420p / AAC MP4로 출력하세요.')
    if abs(float(info['format']['duration'])-duration)>1/fps+.1 or abs(wav_info(Path(folder)/'narration.wav')-duration)>.1:
        raise ValueError('영상 또는 전체 내레이션 길이가 타임라인과 다릅니다.')

def video_request(project,timeline,folder,data,entry):
    return dict(schema=1,kind='video',project=project,timeline=timeline,
        data_dir=str(Path(data).resolve()),output_dir=str(Path(folder).resolve()),
        captions=str(Path(folder).resolve()/'captions.ass'),
        output_video=str(Path(folder).resolve()/'final.mp4'),
        output_narration=str(Path(folder).resolve()/'narration.wav'),
        report=str(Path(folder).resolve()/'video-report.json'),
        tools=dict(ffmpeg=entry['ffmpeg']),engine=entry)

def validate_video_report(request):
    report=json.loads(Path(request['report']).read_text(encoding='utf-8'))
    for key,target in [('video',request['output_video']),('narration',request['output_narration'])]:
        if Path(report.get(key,'')).resolve()!=Path(target).resolve() or not Path(target).is_file():
            raise ValueError('영상 어댑터는 지정한 final.mp4와 narration.wav를 생성해야 합니다.')
    wav_info(request['output_narration'])

def make_test_image(file):
    width,height=360,640
    raw=b''.join(b'\0'+bytes((25,43,53))*width for _ in range(height))
    def chunk(kind,data):return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)
    Path(file).write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))
