$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv-tts\Scripts\python.exe')) {
    python -m venv .venv-tts
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the TTS environment.' }
}
& .\.venv-tts\Scripts\python.exe -m pip install --cache-dir data/pip-cache torch==2.9.1 torchaudio==2.9.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'PyTorch installation failed.' }
& .\.venv-tts\Scripts\python.exe -m pip install --cache-dir data/pip-cache -c tts-constraints.txt qwen-tts==0.1.1
if ($LASTEXITCODE -ne 0) { throw 'Qwen TTS installation failed.' }
Write-Host 'CPU TTS environment is ready. Model weights download on the first generation.'
