"""4개 외부 API 클라이언트의 CostTracker 통합 단위 테스트.

검증 범위:
- LLMEngine: ainvoke 응답에서 token_usage.cost 추출 후 record_llm 호출
- LLMEngine: cost 누락 → cost_usd=None 폴백
- LLMEngine: cost_tracker=None → 외부 호출 흐름 변함 없음
- EmbeddingClient: usage.cost 추출 후 record_embedding 호출
- EmbeddingClient: cost 누락 → cost_usd=None 폴백
- WhisperSTT: 응답 duration 추출 후 record_stt 호출
- WhisperSTT: 필터로 텍스트 None 반환돼도 비용은 항상 기록
- GeminiTTS: usage_metadata.prompt/candidates_token_count 추출 후 record_tts 호출

설계:
- 실 외부 API는 호출하지 않음 — SDK/HTTP 객체를 모두 모킹
- record_* 호출의 인자만 검증 (CostTracker 자체 동작은 test_cost_tracker.py에서 별도 검증)
- 외부 API 응답 흐름이 cost 기록 추가로 인해 깨지지 않는지 동시 검증
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.billing import CostTracker


# ===========================================================================
# LLMEngine
# ===========================================================================


def _make_lc_response(content: str, *, with_cost: bool, with_meta: bool = True):
    """LangChain ainvoke 응답을 모방한 객체 생성."""
    resp = MagicMock()
    resp.content = content
    if with_meta:
        token_usage: dict[str, Any] = {
            "prompt_tokens": 100,
            "completion_tokens": 50,
        }
        if with_cost:
            token_usage["cost"] = 0.000123
        resp.response_metadata = {
            "finish_reason": "stop",
            "model_name": "google/gemini-2.5-flash-lite",
            "token_usage": token_usage,
            "id": "gen-abc-123",
        }
        resp.usage_metadata = {
            "input_tokens": 100,
            "output_tokens": 50,
            "total_tokens": 150,
        }
    else:
        resp.response_metadata = {}
        resp.usage_metadata = None
    return resp


@pytest.mark.asyncio
async def test_llm_engine_records_cost_with_value() -> None:
    from src.llm.engine import LLMEngine

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_llm = AsyncMock()

    config = {
        "api_keys": {"openrouter": "k"},
        "llm": {"model": "google/gemini-2.5-flash-lite", "temperature": 0.7, "max_tokens": 100},
    }
    engine = LLMEngine(config, cost_tracker=cost_tracker)

    fake_response = _make_lc_response("[neutral] hi", with_cost=True)
    engine._llm = MagicMock()
    engine._llm.ainvoke = AsyncMock(return_value=fake_response)

    result = await engine.chat("hello", "system", [])
    assert result.text  # not None / non-empty after parser

    cost_tracker.record_llm.assert_awaited_once()
    kwargs = cost_tracker.record_llm.await_args.kwargs
    assert kwargs["model"] == "google/gemini-2.5-flash-lite"
    assert kwargs["input_tokens"] == 100
    assert kwargs["output_tokens"] == 50
    assert kwargs["cost_usd"] == pytest.approx(0.000123)
    assert kwargs["request_id"] == "gen-abc-123"


@pytest.mark.asyncio
async def test_llm_engine_records_cost_none_when_missing() -> None:
    from src.llm.engine import LLMEngine

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_llm = AsyncMock()

    config = {
        "api_keys": {"openrouter": "k"},
        "llm": {"model": "test/model"},
    }
    engine = LLMEngine(config, cost_tracker=cost_tracker)

    fake_response = _make_lc_response("[neutral] x", with_cost=False)
    engine._llm = MagicMock()
    engine._llm.ainvoke = AsyncMock(return_value=fake_response)

    await engine.chat("hi", "sys", [])

    cost_tracker.record_llm.assert_awaited_once()
    kwargs = cost_tracker.record_llm.await_args.kwargs
    assert kwargs["cost_usd"] is None  # 폴백
    assert kwargs["input_tokens"] == 100  # token_usage 폴백 경로


@pytest.mark.asyncio
async def test_llm_engine_no_tracker_skips_recording() -> None:
    from src.llm.engine import LLMEngine

    config = {
        "api_keys": {"openrouter": "k"},
        "llm": {"model": "m"},
    }
    engine = LLMEngine(config, cost_tracker=None)

    fake_response = _make_lc_response("[neutral] x", with_cost=True)
    engine._llm = MagicMock()
    engine._llm.ainvoke = AsyncMock(return_value=fake_response)

    # 예외 없이 정상 흐름 완료해야 함 (cost_tracker None)
    result = await engine.chat("hi", "sys", [])
    assert result is not None


# ===========================================================================
# EmbeddingClient
# ===========================================================================


def _patch_embedding_response(
    embeddings_data: list[dict],
    usage: dict | None,
    *,
    request_id: str | None = "emb-abc",
) -> MagicMock:
    """EmbeddingClient._client.post의 가짜 httpx Response를 만든다."""
    payload: dict[str, Any] = {"data": embeddings_data}
    if usage is not None:
        payload["usage"] = usage
    if request_id is not None:
        payload["id"] = request_id
    fake_resp = MagicMock(spec=httpx.Response)
    fake_resp.json.return_value = payload
    fake_resp.raise_for_status.return_value = None
    return fake_resp


@pytest.mark.asyncio
async def test_embedding_client_records_cost_with_value() -> None:
    from src.memory.embedding import EmbeddingClient

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_embedding = AsyncMock()

    config = {
        "api_keys": {"openrouter": "k"},
        "embedding": {
            "model": "openai/text-embedding-3-large",
            "dimensions": 8,
            "batch_size": 20,
        },
    }
    client = EmbeddingClient(config, cost_tracker=cost_tracker)

    fake_resp = _patch_embedding_response(
        embeddings_data=[{"embedding": [0.1] * 8, "index": 0}],
        usage={"prompt_tokens": 7, "total_tokens": 7, "cost": 0.0000091},
        request_id="emb-xyz",
    )
    client._client.post = AsyncMock(return_value=fake_resp)

    vec = await client.embed("hello world")
    assert len(vec) == 8

    cost_tracker.record_embedding.assert_awaited_once()
    kwargs = cost_tracker.record_embedding.await_args.kwargs
    assert kwargs["model"] == "openai/text-embedding-3-large"
    assert kwargs["input_tokens"] == 7
    assert kwargs["cost_usd"] == pytest.approx(0.0000091)
    assert kwargs["request_id"] == "emb-xyz"

    # usage.include 플래그가 페이로드에 포함됐는지 검증
    sent_payload = client._client.post.await_args.kwargs["json"]
    assert sent_payload.get("usage") == {"include": True}

    await client.close()


@pytest.mark.asyncio
async def test_embedding_client_records_cost_none_when_missing() -> None:
    from src.memory.embedding import EmbeddingClient

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_embedding = AsyncMock()

    config = {
        "api_keys": {"openrouter": "k"},
        "embedding": {"model": "m", "dimensions": 4, "batch_size": 20},
    }
    client = EmbeddingClient(config, cost_tracker=cost_tracker)

    # usage 필드 자체가 없는 응답
    fake_resp = _patch_embedding_response(
        embeddings_data=[{"embedding": [0.1] * 4, "index": 0}],
        usage=None,
        request_id=None,
    )
    client._client.post = AsyncMock(return_value=fake_resp)

    await client.embed("x")

    cost_tracker.record_embedding.assert_awaited_once()
    kwargs = cost_tracker.record_embedding.await_args.kwargs
    assert kwargs["cost_usd"] is None
    assert kwargs["input_tokens"] == 0

    await client.close()


# ===========================================================================
# WhisperSTT
# ===========================================================================


def _make_whisper_response(text: str, duration: float, segments: list | None = None):
    resp = MagicMock()
    resp.text = text
    resp.duration = duration
    resp.segments = segments or []
    return resp


@pytest.mark.asyncio
async def test_whisper_stt_records_duration_on_success() -> None:
    from src.speech.stt_whisper import WhisperSTT

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_stt = AsyncMock()

    api_cfg = {"openai": "k"}
    stt_cfg = {
        "language": "ko",
        "model": "whisper-1",
        "min_rms_energy": 0,
        "min_audio_duration_ms": 0,
        "no_speech_prob_threshold": 0.99,
        "hallucination_blacklist": [],
    }
    stt = WhisperSTT(api_cfg, stt_cfg, cost_tracker=cost_tracker)

    # 동기 OpenAI 클라이언트의 호출을 모킹
    fake_api_response = _make_whisper_response("안녕", duration=3.4)
    stt._client = MagicMock()
    stt._client.audio.transcriptions.create = MagicMock(return_value=fake_api_response)

    result = await stt.transcribe(b"\x00\x01\x02\x03" * 100)
    assert result == "안녕"

    cost_tracker.record_stt.assert_awaited_once()
    kwargs = cost_tracker.record_stt.await_args.kwargs
    assert kwargs["model"] == "whisper-1"
    assert kwargs["duration_sec"] == pytest.approx(3.4)


@pytest.mark.asyncio
async def test_whisper_stt_records_even_when_text_filtered() -> None:
    """할루시네이션 필터로 None을 반환하더라도 API 호출이 실제 일어났으면
    Whisper는 듀레이션 만큼 과금되므로 비용은 반드시 기록되어야 한다."""
    from src.speech.stt_whisper import WhisperSTT

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_stt = AsyncMock()

    api_cfg = {"openai": "k"}
    stt_cfg = {
        "language": "ko",
        "model": "whisper-1",
        "min_rms_energy": 0,
        "min_audio_duration_ms": 0,
        "no_speech_prob_threshold": 0.99,
        "hallucination_blacklist": ["광고"],
    }
    stt = WhisperSTT(api_cfg, stt_cfg, cost_tracker=cost_tracker)

    # text가 블랙리스트 패턴 포함 → 필터됨
    fake_api_response = _make_whisper_response("이건 광고입니다", duration=2.0)
    stt._client = MagicMock()
    stt._client.audio.transcriptions.create = MagicMock(return_value=fake_api_response)

    result = await stt.transcribe(b"x" * 100)
    assert result is None  # 필터로 차단

    cost_tracker.record_stt.assert_awaited_once()  # but cost still recorded
    assert cost_tracker.record_stt.await_args.kwargs["duration_sec"] == pytest.approx(2.0)


@pytest.mark.asyncio
async def test_whisper_stt_no_tracker_skips_recording() -> None:
    from src.speech.stt_whisper import WhisperSTT

    api_cfg = {"openai": "k"}
    stt_cfg = {
        "language": "ko",
        "model": "whisper-1",
        "min_rms_energy": 0,
        "min_audio_duration_ms": 0,
        "no_speech_prob_threshold": 0.99,
        "hallucination_blacklist": [],
    }
    stt = WhisperSTT(api_cfg, stt_cfg, cost_tracker=None)

    fake_api_response = _make_whisper_response("hi", duration=1.0)
    stt._client = MagicMock()
    stt._client.audio.transcriptions.create = MagicMock(return_value=fake_api_response)

    # 예외 없이 정상 흐름 완료해야 함
    result = await stt.transcribe(b"x" * 100)
    assert result == "hi"


# ===========================================================================
# GeminiTTS
# ===========================================================================


def _make_gemini_response(prompt_tokens: int, candidates_tokens: int, audio_bytes: bytes = b"\x00" * 1024):
    resp = MagicMock()
    inline = MagicMock()
    inline.data = audio_bytes
    part = MagicMock()
    part.inline_data = inline
    content = MagicMock()
    content.parts = [part]
    candidate = MagicMock()
    candidate.content = content
    resp.candidates = [candidate]
    meta = MagicMock()
    meta.prompt_token_count = prompt_tokens
    meta.candidates_token_count = candidates_tokens
    resp.usage_metadata = meta
    return resp


@pytest.mark.asyncio
async def test_gemini_tts_records_tokens() -> None:
    from src.speech.tts_gemini import GeminiTTS

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_tts = AsyncMock()

    api_cfg = {"gemini": "k"}
    tts_cfg = {"model": "gemini-2.5-flash-preview-tts", "voice_name": "Aoede"}

    # genai.Client 자체를 패치해서 외부 호출 차단
    with patch("src.speech.tts_gemini.genai.Client") as mock_client_cls:
        fake_client = MagicMock()
        mock_client_cls.return_value = fake_client
        tts = GeminiTTS(api_cfg, tts_cfg, "ko", cost_tracker=cost_tracker)

        fake_response = _make_gemini_response(prompt_tokens=42, candidates_tokens=300)
        tts._client = MagicMock()
        tts._client.models.generate_content = MagicMock(return_value=fake_response)

        wav = await tts.synthesize("안녕하세요", emotion="neutral")
        assert wav is not None and len(wav) > 0

    cost_tracker.record_tts.assert_awaited_once()
    kwargs = cost_tracker.record_tts.await_args.kwargs
    assert kwargs["model"] == "gemini-2.5-flash-preview-tts"
    assert kwargs["input_tokens"] == 42
    assert kwargs["output_tokens"] == 300


@pytest.mark.asyncio
async def test_gemini_tts_handles_missing_usage_metadata() -> None:
    from src.speech.tts_gemini import GeminiTTS

    cost_tracker = MagicMock(spec=CostTracker)
    cost_tracker.record_tts = AsyncMock()

    api_cfg = {"gemini": "k"}
    tts_cfg = {"model": "gemini-2.5-flash-preview-tts", "voice_name": "Aoede"}

    with patch("src.speech.tts_gemini.genai.Client") as mock_client_cls:
        fake_client = MagicMock()
        mock_client_cls.return_value = fake_client
        tts = GeminiTTS(api_cfg, tts_cfg, "ko", cost_tracker=cost_tracker)

        # usage_metadata=None인 응답
        resp = _make_gemini_response(0, 0)
        resp.usage_metadata = None
        tts._client = MagicMock()
        tts._client.models.generate_content = MagicMock(return_value=resp)

        wav = await tts.synthesize("hi")
        assert wav is not None

    cost_tracker.record_tts.assert_awaited_once()
    kwargs = cost_tracker.record_tts.await_args.kwargs
    assert kwargs["input_tokens"] == 0
    assert kwargs["output_tokens"] == 0


@pytest.mark.asyncio
async def test_gemini_tts_no_tracker_skips_recording() -> None:
    from src.speech.tts_gemini import GeminiTTS

    api_cfg = {"gemini": "k"}
    tts_cfg = {"model": "gemini-2.5-flash-preview-tts", "voice_name": "Aoede"}

    with patch("src.speech.tts_gemini.genai.Client") as mock_client_cls:
        fake_client = MagicMock()
        mock_client_cls.return_value = fake_client
        tts = GeminiTTS(api_cfg, tts_cfg, "ko", cost_tracker=None)

        resp = _make_gemini_response(10, 20)
        tts._client = MagicMock()
        tts._client.models.generate_content = MagicMock(return_value=resp)

        # 예외 없이 정상 흐름 완료
        wav = await tts.synthesize("hi")
        assert wav is not None
