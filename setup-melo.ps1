$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv-tts\Scripts\python.exe')) { throw 'Run setup-tts.ps1 first. Shared PyTorch stays unchanged.' }
if (-not (Test-Path -LiteralPath '.venv-melo\Scripts\python.exe')) {
    python -m venv .venv-melo
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the MeloTTS environment.' }
}
& .venv-melo/Scripts/python.exe -c "from pathlib import Path; root=Path.cwd(); shared=root/'.venv-tts/Lib/site-packages'; (root/'.venv-melo/Lib/site-packages/shared-tts.pth').write_text('import site; site.addsitedir('+ascii(str(shared))+')'+chr(10),encoding='ascii')"
if ($LASTEXITCODE -ne 0) { throw 'Could not configure the shared CPU runtime.' }
if (-not (Test-Path -LiteralPath 'data\vendor\MeloTTS')) {
    git clone https://github.com/myshell-ai/MeloTTS.git data/vendor/MeloTTS
    if ($LASTEXITCODE -ne 0) { throw 'Official MeloTTS clone failed.' }
}
git -C data/vendor/MeloTTS checkout 209145371cff8fc3bd60d7be902ea69cbdb7965a
if ($LASTEXITCODE -ne 0) { throw 'Pinned MeloTTS revision is unavailable.' }
& .venv-melo/Scripts/python.exe -m pip install --cache-dir data/pip-cache -r requirements-melo.txt
if ($LASTEXITCODE -ne 0) { throw 'MeloTTS dependencies failed.' }
Write-Host 'MeloTTS dependencies ready. Run python prepare_melo.py to download and verify the Korean model.'
