"""Working Qwen wrapper demonstrating the standard external TTS entry point.

For another model, replace this delegation with that model's synthesis API and
write the report documented in adapters/README.md. No dependencies auto-install.
"""
from pathlib import Path
import runpy
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
runpy.run_path(str(root/'tts_runner.py'),run_name='__main__')
