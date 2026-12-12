"""sherpa-onnx 모델 파일 찾기와 인식기 생성"""

from pathlib import Path

from .config import SR, SherpaConfig


def find_model_files(cfg: SherpaConfig) -> dict:
    d = Path(cfg.model_dir)

    def pick(prefix: str, override: str) -> str:
        if override:
            return override
        cands = sorted(d.glob(f"{prefix}*.onnx"))
        ints = [p for p in cands if "int8" in p.name]
        fps = [p for p in cands if "int8" not in p.name]
        pool = (ints if cfg.use_int8 and ints else fps) or ints
        if len(pool) != 1:
            names = ", ".join(p.name for p in cands) or "없음"
            raise SystemExit(
                f"[오류] {prefix} 모델 파일을 하나로 정하지 못했습니다 (후보: {names}). "
                f"--sherpa-{prefix} 로 직접 지정하세요."
            )
        return str(pool[0])

    tokens = cfg.tokens or str(d / "tokens.txt")
    if not Path(tokens).exists():
        raise SystemExit(f"[오류] tokens.txt 가 없습니다: {tokens}")
    return {
        "tokens": tokens,
        "encoder": pick("encoder", cfg.encoder),
        "decoder": pick("decoder", cfg.decoder),
        "joiner": pick("joiner", cfg.joiner),
    }


def build_recognizer(cfg: SherpaConfig):
    import sherpa_onnx

    f = find_model_files(cfg)
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=f["tokens"],
        encoder=f["encoder"],
        decoder=f["decoder"],
        joiner=f["joiner"],
        num_threads=cfg.num_threads,
        sample_rate=SR,
        feature_dim=80,
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=2.4,  # 이 이상으로 침묵이 지속될 경우 리셋
        rule2_min_trailing_silence=cfg.min_silence_s,  # 말한 뒤 이 이상으로 침묵이 지속될 경우 초안 확정
        rule3_min_utterance_length=cfg.max_utterance_s,  # 이보다 길면 강제 확정
        decoding_method=cfg.decoding_method,
        max_active_paths=cfg.max_active_paths,
        provider=cfg.provider,
    )
