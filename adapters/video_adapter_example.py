"""Working Python adapter example. Replace render_ffmpeg with another library."""
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine_runtime import render_ffmpeg

request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
def run(args,cwd):subprocess.run(args,cwd=cwd,check=True)
def progress(message):print(json.dumps(dict(stage='rendering',message=message)),flush=True)
render_ffmpeg(request['project'],request['timeline'],request['output_dir'],request['data_dir'],request['tools']['ffmpeg'],run,progress)
Path(request['report']).write_text(json.dumps(dict(video=request['output_video'],narration=request['output_narration'])),encoding='utf-8')
