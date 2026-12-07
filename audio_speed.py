"""Pitch-preserving speech speed conversion using FFmpeg."""
import copy
import subprocess
import wave

DEFAULT_SPEECH_RATE = 1.3


def wav_duration(path):
    with wave.open(str(path)) as audio:
        return audio.getnframes() / audio.getframerate()


def convert_speed(ffmpeg, source, destination, rate, metadata=None):
    if not .5 <= rate <= 2:
        raise ValueError('음성 배속은 0.5~2.0 사이여야 합니다.')
    original_duration = wav_duration(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([str(ffmpeg), '-y', '-hide_banner', '-loglevel', 'error',
                             '-i', str(source), '-af', f'atempo={rate:.6f}',
                             '-c:a', 'pcm_s16le', str(destination)],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:])
    duration = wav_duration(destination)
    updated = copy.deepcopy(metadata) if metadata else None
    if updated:
        updated.update(output=str(destination), duration=duration, speech_rate=rate,
                       original_duration=original_duration)
        for chunk in updated.get('chunks', []):
            chunk['start'] = min(chunk['start']/rate, duration)
            chunk['end'] = min(chunk['end']/rate, duration)
        if updated.get('chunks') and abs(metadata['chunks'][-1]['end']-original_duration) < .1:
            updated['chunks'][-1]['end'] = duration
    return duration, updated
