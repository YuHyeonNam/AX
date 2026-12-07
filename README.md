# AX

보안 뉴스 기반 쇼츠를 편집·검수하고 로컬에서 영상으로 출력하는 웹 작업실.
현재 구현된 로컬 프로토타입과 향후 통합 콘텐츠 플랫폼의 확장 방향을 함께 관리합니다.

## 현재 구현된 기능

- 프로젝트 생성·검색·복제·보관·복원 및 저장 버전 충돌 검사
- 기사·원고 입력 → 장면 편집 → 음성 생성 → 검수·출력의 4단계 편집기
- Markdown 원고 가져오기, 장면 추가·삭제·순서 변경, 자막·발음 원고 분리
- 이미지와 PCM WAV 업로드, 장면 미리보기 및 음성 재생
- Qwen3-TTS 한국어 음성 생성, 문장 캐시, 기본 1.3배속 적용
- FFmpeg 기반 세로 1080p 영상 합성, 기본 정지 화면
- MP4·전체 내레이션 WAV·SRT/ASS 자막·커버·편집 자료 ZIP 출력
- 단일 작업 큐, 진행 상태 확인, 작업 취소, 검수 항목·검수자·메모 기록
- 기사 키워드 기반의 브랜드 없는 이미지 장면 계획 생성
- 유지보수 탭의 엔진 등록·연결 진단·실제 생성 테스트·기본값 변경
- 엔진 설정 JSON 가져오기·내보내기 및 변경 이력 복원

이미지 장면 계획은 규칙·템플릿 방식이며 이미지 자체를 생성하지 않습니다.
새 엔진 연결에는 설치된 실행 환경과 표준 입출력을 구현한 Python 어댑터가 필요합니다.

## 확장 예정

아래 기능은 현재 코드에 구현되지 않았습니다.

- 기존 보안 뉴스 수집 시스템 연동, 중복 제거 및 동일 사건 묶기
- LLM API를 통한 기사 분석·요약·키워드 추출·대본 작성
- 심각도·화제성 기준의 주요 사건 선정 지원
- 주간 카드뉴스와 주간·월간 사건 보고서 생성
- 이미지 생성 모델 연동 및 결과물 검수 보조
- Google Drive·Notion 제작 기록·결과물 자동 보관
- 프로젝트 데이터의 정기 백업 및 복원
- 사내 사용자 인증·권한, 담당자 배정 및 공동 작업 운영

목표 흐름: 뉴스 수집 → 중복 제거·사건 분류 → AI 분석 → 담당자 확인 → 제작 형식 선택 → 생성·검수 → 보관·이력 기록.

## 실행 환경

- Windows, Python 3.12
- 웹 서버: Python 표준 라이브러리 `http.server`
- 프런트엔드: HTML·CSS·JavaScript, 별도 Node 빌드 없음
- 저장: SQLite(WAL)와 로컬 파일
- 영상 도구: FFmpeg와 ffprobe, H.264/AAC 및 libass 지원 빌드
- 한국어 자막 글꼴: Windows 맑은 고딕
- 기본 음성: `Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`, Sohee, CPU/float32

## 빠른 시작

저장소 폴더에서 실행합니다. 웹 UI만 실행할 때는 외부 Python 패키지가 필요하지 않습니다.

```powershell
python server.py
```

브라우저에서 <http://127.0.0.1:8765> 접속.
Windows에서는 `start.cmd`로 백그라운드 실행·브라우저 열기, `stop.cmd`로 종료할 수 있습니다.
PowerShell 실행 정책이 스크립트를 차단하면 위의 직접 실행 방법을 사용합니다.

FFmpeg 설치 예시:

```powershell
winget install --id Gyan.FFmpeg --exact
```

설치 후 새 터미널에서 `ffmpeg -version`과 `ffprobe -version`을 확인합니다.
자동 검색이 안 되면 서버 실행 전에 `FFMPEG_PATH`에 실제 실행 파일 경로를 지정합니다.

```powershell
$env:FFMPEG_PATH = 'C:\tools\ffmpeg\bin\ffmpeg.exe'
python server.py
```

`STUDIO_PORT` 환경 변수로 포트를 변경할 수 있습니다. 접속 주소는 localhost로 고정됩니다.

## Qwen 음성 환경 준비

```powershell
.\setup-tts.ps1
```

스크립트가 `.venv-tts`에 CPU PyTorch와 Qwen TTS를 설치합니다.
모델 가중치는 최초 생성 시 다운로드하며 이후 로컬 캐시를 사용합니다.
서버를 재시작하고 유지보수 탭에서 Python·어댑터 경로를 확인한 뒤 짧은 생성 테스트를 실행합니다.
CPU에서는 긴 원고의 생성 시간이 오래 걸릴 수 있습니다.

`tts-constraints.txt`는 설치 호환성 제약, `requirements-tts-windows.lock.txt`는 기존 Windows 환경의 버전 기록입니다.
후자는 플랫폼 종속 패키지를 포함할 수 있으며 모든 환경에서의 재현을 보장하지 않습니다.

MeloTTS 비교 환경은 선택 사항입니다. Qwen 환경 준비 후 `.\setup-melo.ps1`, `python prepare_melo.py` 순서로 준비합니다.
별도 환경이지만 일부 패키지를 `.venv-tts`에서 공유하므로 두 환경을 함께 보관합니다.

## 엔진 교체

1. 새 라이브러리·모델을 별도 가상환경에 설치합니다.
2. [어댑터 연결 규격](adapters/README.md)에 맞춰 Python 스크립트를 준비합니다.
3. 유지보수 탭에 실행 환경·어댑터·모델·버전 정보를 등록합니다.
4. 연결 진단 → 생성 테스트 → 결과 확인 → 기본값 변경 순서로 적용합니다.

저장소 URL만 입력해서 자동 설치하는 기능은 없습니다.
기본값 변경은 새 프로젝트에 적용되며 기존 프로젝트는 편집기에서 직접 변경합니다.
설정 이력 복원은 패키지·모델·어댑터 파일까지 복구하지 않습니다.

## 파일 구성

- `server.py`: HTTP API, 프로젝트 저장, 작업 큐와 실행 관리
- `workflow.py`: 프로젝트 기본값, 원고 분할과 검수 상태
- `engine_registry.py`: 엔진 설정·이력·진단·실행 스냅샷
- `engine_runtime.py`: FFmpeg 합성 및 어댑터 출력 검사
- `tts_runner.py`, `melo_runner.py`: 음성 엔진 실행
- `presentation.py`, `deliverables.py`: 영상 레이아웃과 제작 자료 출력
- `image_planner.py`, `document_import.py`: 이미지 장면 계획과 Markdown 가져오기
- `audio_speed.py`, `sentence_timing.py`: 음성 배속과 시간 정보 처리
- `asr_check.py`, `apply_sentence_timing.py`: 선택적 ASR 검토·문장 시간 보정 도구
- `web/`: 웹 UI
- `adapters/`: 연결 규격과 실행 예제
- `test_*.py`: 단위·API·어댑터 통합 검사

## 검사

FFmpeg·ffprobe 설치 후 실행합니다. 음성 모델 다운로드 없이 테스트용 어댑터로 검사합니다.

```powershell
python -m unittest test_image_planner test_workflow_api test_studio_api test_maintenance -v
```

ASR 도구를 쓰려면 별도 환경에 `faster-whisper==1.2.1`과 해당 도구의 의존 패키지를 준비합니다.
ASR 기반 일치율·자막 시간은 검토 보조용 추정치입니다.

## 데이터와 운영 범위

`data/`는 최초 실행 시 생성되며 프로젝트 DB, 업로드, 출력, 모델 캐시, 엔진 설정을 저장합니다.
실제 프로젝트·기사·미디어·모델·가상환경·로그·인증 정보는 저장소에 포함하지 않습니다.
로컬 데이터는 Git 업로드와 별도로 백업해야 합니다.

현재는 localhost 전용 개발 서버이며 로그인과 권한 관리가 없습니다.
사내 공동 배포 전 인증·파일 접근 제어·공용 작업 큐·백업 정책을 추가해야 합니다.
검수 상태는 기록 기능이며 접근 권한이나 출력 제한을 강제하지 않습니다.

외부 모델·라이브러리·FFmpeg의 이용·배포 조건은 각 배포본의 라이선스를 따릅니다.
