"""Download/verify the official Korean model before enabling it in the UI."""
import json
import os
from pathlib import Path
import subprocess

root=Path(__file__).resolve().parent
folder=root/'data/melo-setup';folder.mkdir(exist_ok=True,parents=True)
request=dict(report=str(folder/'report.json'),items=[dict(id='setup',speech='안녕하세요. 오늘의 보안 소식을 전해 드립니다.',output=str(folder/'sample.wav'))])
file=folder/'request.json';file.write_text(json.dumps(request,ensure_ascii=False),encoding='utf-8')
subprocess.run([str(root/'.venv-melo/Scripts/python.exe'),'-u',str(root/'melo_runner.py'),str(file)],cwd=root,check=True,
               env=dict(os.environ,PYTHONIOENCODING='utf-8'))
(root/'data/melo-ready.json').write_text(json.dumps(dict(engine='myshell-ai/MeloTTS-Korean',verified=True)),encoding='utf-8')
