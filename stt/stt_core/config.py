"""공통 상수와 설정 dataclass (다른 모듈이 모두 이 파일을 import 한다)"""

from dataclasses import dataclass

SR = 16000  # Whisper / Silero / sherpa 공통 샘플레이트
FRAME = 512  # Silero VAD 16kHz 고정 프레임 (32ms). 파이프라인 입력 단위
FRAME_MS = FRAME * 1000 / SR
PREROLL_FRAMES = 25  # 발화 시작 앞부분이 잘리지 않게 보관할 프레임 수 (~0.8초)
FEED_SAMPLES = 512  # sherpa 공급 단위 기본값(32ms). 항상 이 단위로 정확히 잘라 넣어 입력 크기에 따라 결과가 달라지는 것을 방지


@dataclass
class WhisperConfig:
    model_path: str
    device: str = "auto"
    compute_type: str = "int8"
    beam: int = 2  # 확정용이라 정확도 우선 (1=가장 빠름)
    vad_threshold: float = 0.5
    min_silence_ms: int = 600  # 이 이상 침묵이 이어지면 발화 종료
    speech_pad_ms: int = 200
    max_utterance_s: float = 15.0  # 이보다 길면 강제로 끊어 확정 지연 상한을 둠
    glossary: str = ""  # 용어집 (initial_prompt)
    allow_download: bool = False  # 폐쇄망: 기본 금지
    no_speech_thr: float = 0.6
    logprob_thr: float = -1.0
    cpu_threads: int = 0  # 0 = 라이브러리 기본값
    word_conf: bool = True  # False면 속도를 우선하여 단어 타임스탬프 계산을 생략한다
    replacements: tuple = ()  # 치환 사전 ((틀린 표기, 올바른 표기), ...): 확정 문장에만 적용


@dataclass
class SherpaConfig:
    model_dir: str
    use_int8: bool = True
    num_threads: int = 4
    provider: str = "cpu"  # cpu (cuda/coreml은 해당 빌드일 때만)
    decoding_method: str = (
        "greedy_search"  # 또는 modified_beam_search (느리지만 정확할 수 있음)
    )
    max_active_paths: int = 4
    min_silence_s: float = 0.6  # 말이 끝난 뒤 이만큼 조용하면 초안 확정
    max_utterance_s: float = 15.0
    partial_interval_s: float = 0.1  # partial 이벤트 최소 간격 (이전 0.3)
    feed_samples: int = (
        FEED_SAMPLES  # 모델에 한 번에 넣는 샘플 수 (512=32ms, 1600=100ms)
    )
    encoder: str = ""
    decoder: str = ""
    joiner: str = ""
    tokens: str = ""
    debug: bool = (
        False  # 소리는 있는데 텍스트가 안 나온 구간(누락 의심)을 stderr에 표시
    )
