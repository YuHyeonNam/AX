# 엔진 어댑터 연결

유지보수 화면에서 실행 환경과 어댑터 경로를 등록한다. 저장소 주소는 기록용이며 코드를 내려받거나 설치하지 않는다. 새 라이브러리는 별도 가상환경에 설치하고 해당 Python 절대 경로를 등록한다. 모델별 합성 API가 달라 JSON 계약에 맞춘 `.py` 어댑터가 필요하다.

## 운영 순서

1. 별도 가상환경과 모델을 준비한다. 기존 환경을 덮어쓰지 말고 버전별 경로를 유지한다.
2. TTS 또는 영상 엔진을 등록한다. 실행은 항상 `[python, -u, adapter.py, request.json]`이며 셸 명령 문자열을 사용하지 않는다.
3. 연결 진단으로 파일 경로를 확인하고, 생성 테스트로 실제 출력을 확인한다.
4. 새 프로젝트의 기본값을 바꾸거나 기존 프로젝트에서 엔진을 직접 선택한다.
5. 문제가 있으면 설정 이력에서 복원한다. 복원은 설정만 되돌리며 설치된 패키지·가중치·코드를 복구하지 않는다.

현재 Qwen과 FFmpeg는 기본값으로 등록된다. MeloTTS는 기존 비교 환경이며 사용 중지로 등록된다. 새 엔진 저장이나 기본값 변경은 기존 프로젝트의 선택을 바꾸지 않는다. 사용 중지는 새 작업을 막고 기존 프로젝트·결과 파일은 유지한다.

대기 작업에는 엔진 설정과 공통 FFmpeg 경로를 스냅샷으로 저장한다. 실행 전에 어댑터 SHA256을 확인한다. 실행 파일이나 가상환경 내부 라이브러리를 덮어쓰는 것까지 고정하지는 않으므로 별도 환경을 유지해야 한다.

## TTS 계약

입력 `request.json`의 주요 값:

```json
{"schema":1,"kind":"tts","model":"모델 ID","instruct":"말투 지침","chunking":"paragraph","dtype":"float32","report":"절대 경로/tts-report.json","items":[{"id":"장면 ID","speech":"읽을 원고","output":"절대 경로/scene.wav"}]}
```

각 `output`에 PCM WAV를 저장하고 `report`에 다음 JSON을 쓴다. 원고와 장면 ID, 출력 경로는 요청과 같아야 한다. 길이는 WAV에서 다시 확인한다. `chunks`는 선택 사항이며 없으면 자막 시간을 비례 배분한다. 1.3배속 등 속도 변환은 앱이 합성 후 적용하므로 어댑터에서는 원래 속도로 생성한다.

```json
{"results":[{"id":"장면 ID","speech":"읽을 원고","output":"절대 경로/scene.wav","duration":2.4,"chunks":[{"text":"읽을 원고","start":0,"end":2.4}]}]}
```

선택적으로 stdout에 `{"stage":"generating","message":"생성 중"}` 또는 `{"stage":"scene_done","message":"장면 완료"}` 한 줄씩 출력하면 작업 상태에 표시된다. `tts_adapter_example.py`는 설치된 Qwen을 호출하는 실행 가능한 예제다. 다른 모델에는 해당 라이브러리 호출 부분을 새로 연결한다.

## 영상 계약

입력은 `schema`, `kind=video`, `project`, `timeline`, `data_dir`, `output_dir`, `captions`, `output_video`, `output_narration`, `report`, `tools.ffmpeg`, `engine`을 포함한다. 프로젝트 미디어의 상대 경로는 `data_dir` 기준이다. 타임라인과 ASS 자막은 앱에서 생성해 제공한다.

지정한 경로에 영상과 전체 PCM WAV를 만들고 보고서를 쓴다.

```json
{"video":"절대 경로/final.mp4","narration":"절대 경로/narration.wav"}
```

앱이 이후 커버·SRT·편집 ZIP을 생성한다. 현재 플레이어에는 H.264/AAC MP4, yuv420p를 사용한다. 출력 해상도·fps·길이는 제공된 프로젝트/타임라인을 따라야 한다. `video_adapter_example.py`는 현재 FFmpeg 렌더러를 Python 어댑터로 연결한 실행 가능한 예제이며 다른 합성 라이브러리를 쓸 때 해당 함수 호출을 바꾼다.

공통 FFmpeg는 TTS 배속·음성 정리·커버 생성과 영상 검사에도 사용한다. 영상 합성 엔진을 교체해도 이 보조 도구 의존성은 남는다. 연결 진단은 파일 존재 확인이며 라이브러리 호환성이나 음성 품질을 보증하지 않는다. 실제 생성 테스트와 결과 검수를 거쳐 기본값을 바꾼다.

## 설정 파일

`data/maintenance/engines.json`에 현재 설정, `history/`에 설정 변경 이력, `tests.json`에 엔진별 최근 테스트를 보관한다. 프로젝트·작업은 기존 SQLite에 남는다. 사내 배포 시 유지보수 화면은 관리자 권한으로 제한해야 하며 현재는 localhost 전용이다.
