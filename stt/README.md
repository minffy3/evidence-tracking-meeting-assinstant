# stt/ - 마이크 입력 → 실시간 한국어 STT

마이크(또는 오디오 파일)로 들어온 소리를 두 엔진이 동시에 받아 음성을 텍스트로 전환한다.

- **sherpa-onnx (화면용)**: 말하는 동안 글자를 실시간으로 보여 준다 (`partial`, `draft`).
- **faster-whisper (확정용)**: 말이 끝난 발화를 다시 받아 적어 **확정 문장(`final`)** 으로 내보낸다.

근거 카드, 충돌 감지, 결정 이력 등 핵심 기능은 `final` 이벤트만 입력으로 쓰는 것을 전제로 한다.

## 폴더 구조

```
stt/
  stt_core/
    config.py               상수(SR, FRAME 등)와 WhisperConfig, SherpaConfig
    audio.py                파일 읽기(load_audio), 파일 공급(feed_audio), 마이크(run_mic)
    vad.py                  Silero VAD 래퍼
    text_guard.py           환각, 용어집 복사, 반복 루프 걸러내기 + 치환 사전
    whisper_transcriber.py  faster-whisper 호출 (발화 하나 → 문장)
    whisper_engine.py       VAD로 발화 자르기 + 전사 스레드 + final 방출
    sherpa_model.py         sherpa-onnx 모델 파일 탐색, 인식기 생성
    sherpa_engine.py        스트리밍 인식 (partial, draft)
    reconciler.py           두 엔진 결과를 하나의 이벤트 흐름으로 병합
    pipeline.py             HybridPipeline (다른 파트와의 경계)
    stats.py                리포트용 분위수 계산
  cli.py                    명령행 실행 진입점
  web_demo.py               브라우저에서 초안→확정을 보는 웹 데모 서버 (화면은 web/index.html)
  web/index.html
  data/                     테스트 음성을 넣는 폴더 (README.md만 저장소에 있음)
  out/                      실행 결과 저장 폴더 (README.md만 저장소에 있음)
  tests/                    모델 없이 도는 단위/흐름 테스트 (가짜 엔진 사용)
  requirements-stt.txt
  replace.example.txt       치환 사전 예시
```

## 설치

최신 버전은 일부 패키지(torch, sherpa-onnx)가 없을 수 있어 Python 3.10~3.12 환경을 권장한다.

```bash
cd stt
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-stt.txt
brew install ffmpeg                # 선택: mp3/m4a 등 wav 이외 파일을 읽을 때 (macOS)
```

- `silero-vad` 가 PyTorch를 함께 설치한다.
- 마이크를 쓰려면 운영체제에서 터미널(또는 IDE)의 마이크 권한을 허용해야 한다. 허용하지 않으면 에러 없이 무음이 들어온다.
- GPU(CUDA)가 없는 환경(예: Mac)에서는 `--device cpu` 로 실행한다. 기본 `compute_type` 은 `int8` 이다.

## 모델 준비

인터넷이 되는 PC에서 모델은 한 번만 다운로드를 받고, 실제 폐쇄망 PC에는 폴더째 복사한다. 실행 중에는 다운로드하지 않는다(`--allow-download` 를 주지 않는 한).

```bash
mkdir -p models
python -c "from huggingface_hub import snapshot_download as d; d('Systran/faster-whisper-small', local_dir='./models/small')"
python -c "from huggingface_hub import snapshot_download as d; d('k2-fsa/sherpa-onnx-streaming-zipformer-korean-2024-06-16', local_dir='./models/sherpa-ko')"
```

`models/` 는 용량이 크므로 git에 올리지 않는다 (`.gitignore` 에 포함).

## 실행

```bash
# 마이크 목록 확인
python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --list-devices

# 마이크 입력 (p+Enter: 일시정지/재개, q+Enter: 종료)
python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu

# 오디오 파일로 테스트 (--realtime: 실제 속도로 재생해 지연 측정)
python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu \
  --wav data/sample.wav --realtime

# 확정(final)만 출력하고 파일에도 저장
python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu \
  --wav data/sample.wav --print final --out out/sample.jsonl
```

`--out` 은 이어 쓰기이므로 같은 이름으로 재실행할 경우에는 기존 파일을 지운다.

### 웹 화면으로 보기

말하는 동안 sherpa 글자가 회색(초안)으로 표시되고, Whisper 확정 문장이 도착하면 파란색 확정 문장으로 바뀐다. 확정 UI가 아닌 테스트용 화면이다.

```bash
# 녹음 파일을 실시간 입력처럼 재생
python web_demo.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu --audio data/sample.wav
# 마이크
python web_demo.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu --mic
```

터미널에 "준비 완료"가 나오면 브라우저에서 http://127.0.0.1:8000 을 열고 **[시작]** 을 누른다. 보기 모드(통합 / 확정만 / 초안만)를 바꿀 수 있고, `/log` 주소에서 partial을 뺀 이벤트를 JSON Lines로 내려받을 수 있다. `--port` 로 포트를, `--verbose` 로 터미널의 partial 출력을 바꾼다.

### 명령행 출력

- 이벤트(JSON Lines)는 **stdout**, 로그와 종료 시 지표 리포트는 **stderr** 로 나온다.
- `--min-silence-ms`(발화 종료 판단), `--max-utterance`(최대 발화 길이), `--glossary-file`(용어집), `--replace-file`(치환 사전, `replace.example.txt` 참고), `--debug`(소리는 있는데 글자가 없는 구간 표시). 전체는 `python cli.py --help` 로 확인한다.

## 출력 이벤트

공통 필드: `type`, `source`, `meeting_id`, `utterance_id`, `speaker`(null), `start_ms`, `end_ms`, `text`, `confidence`

| type          | source  | 의미                                                                                     |
| ------------- | ------- | ---------------------------------------------------------------------------------------- |
| `partial`     | sherpa  | 말하는 중인 임시 문장 (화면용, 갱신, confidence=null)                                    |
| `draft`       | sherpa  | sherpa가 한 발화를 끝낸 초안. Whisper 확정 전까지 화면에만 사용                          |
| `final`       | whisper | **확정 문장**. `supersedes` = 이 확정이 대체한 초안의 id 목록. confidence=단어 확률 평균 |
| `drop`        | sherpa  | 늦게 도착한 초안이 확정된 구간과 겹쳐져 화면에서 지우는 초안                             |
| `unconfirmed` | sherpa  | Whisper가 확정하지 않은 구간 (소음/환각 필터 등). 화면에서 흐리게 표시                   |

- `utterance_id` 는 source별로 따로 센다. 정본 id는 `source="whisper"` 인 `final` 의 id다.
- 핵심 기능 구현 시 `type == "final"` 만 읽는다.

## 지표 (종료 시 stderr 리포트)

| 항목                         | 의미                                                              |
| ---------------------------- | ----------------------------------------------------------------- |
| 말 끝→초안 p50/p95/max       | 말이 끝난 뒤 sherpa 초안이 나오기까지                             |
| 글자 지연                    | 말한 시점부터 화면(partial)에 글자가 나오기까지                   |
| 처리 밀림                    | 실제 시간 − 오디오 시간. 계속 커지면 처리가 입력을 못 따라가는 것 |
| 종료 후 확정까지 p50/p95/max | 발화 종료부터 Whisper `final` 방출까지 (대기열 포함)              |
| 전사 RTF / 디코딩 RTF        | 처리 시간 ÷ 오디오 길이. 1보다 작아야 실시간                      |
| 버린 발화                    | TextGuard가 버린 횟수(사유별)                                     |
| 교체/미확인 건수             | 초안이 확정으로 교체된 수, Whisper가 확정하지 않은 수             |

`--wav` 를 `--realtime` 없이 빠르게 돌리는 경우 지연 수치는 리포트에서 생략된다.

## 테스트

모델 없이 가짜 엔진으로 병합 규칙, 필터, 전체 흐름, CLI 설정, 웹 서버의 HTTP 동작을 점검한다.

```bash
cd stt
python -m unittest discover -s tests -v
```
