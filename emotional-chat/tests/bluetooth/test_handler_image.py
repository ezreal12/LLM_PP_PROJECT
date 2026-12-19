"""MessageHandler 이미지 업로드 라우팅 단위 테스트 (Wave 4 D1)

검증 범위 (handler.py 레벨):
- IMAGE_STREAM_START → IMAGE_CHUNK*N → IMAGE_STREAM_STOP 흐름에서
  set_image_upload_callback() 으로 등록한 콜백이 정확히 1회 호출되는가
- 콜백 미등록/누락 청크 등 경계 케이스에서 콜백이 호출되지 않는가
- 인터리브된 chat 메시지가 image buffer를 깨뜨리지 않는가
- 같은 imageId 중복 START 시 이전 buffer가 폐기되는가
- camelCase 필드(imageId/totalChunks/totalBytes/mimeType)가 정상 파싱되는가

ImageBuffer 자체 동작은 tests/bluetooth/test_image_buffer.py 가 커버하므로
중복하지 않고, 본 파일은 handler 분기/콜백 호출 검증에 집중한다.

상위 플랜: docs/plans/llm-default-and-image-upload-e2e-verification-plan-2026-04-27.md §7-1
"""
from __future__ import annotations

import base64
import logging

import pytest
from unittest.mock import AsyncMock

from src.bluetooth.handler import MessageHandler
from src.bluetooth.image_buffer import ImagePayload


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _make_handler(**overrides) -> MessageHandler:
    """필수 콜백을 AsyncMock으로 채운 MessageHandler 생성 헬퍼.

    test_handler_unified.py와 동일한 패턴을 사용하여 회귀 위험을 줄인다.
    """
    defaults = dict(
        on_setting=AsyncMock(),
        on_mic_control=AsyncMock(),
        on_chat=AsyncMock(),
        on_wifi_config=AsyncMock(),
        on_status_request=AsyncMock(),
        on_settings_request=AsyncMock(),
    )
    defaults.update(overrides)
    return MessageHandler(**defaults)


def _make_start(image_id: str, total_chunks: int, total_bytes: int,
                *, mime_type: str = "image/jpeg", text: str = "",
                width: int = 0, height: int = 0) -> dict:
    return {
        "type": "image_stream_start",
        "imageId": image_id,
        "totalChunks": total_chunks,
        "totalBytes": total_bytes,
        "mimeType": mime_type,
        "text": text,
        "width": width,
        "height": height,
    }


def _make_chunk(image_id: str, seq: int, payload: bytes) -> dict:
    return {
        "type": "image_chunk",
        "imageId": image_id,
        "seq": seq,
        "data": _b64(payload),
    }


def _make_stop(image_id: str) -> dict:
    return {"type": "image_stream_stop", "imageId": image_id}


# ============================================================================
# 케이스 1: 정상 흐름 — 콜백 1회 호출 + ImagePayload 필드 일치
# ============================================================================

class TestImageStreamHappyPath:
    async def test_start_chunks_stop_invokes_callback_with_payload(self):
        chunk_a = b"\xff\xd8\xff\xe0"  # JPEG SOI prefix
        chunk_b = b"\x00\x10\x4a\x46"
        chunk_c = b"IF\x00\x01\x01"
        body = chunk_a + chunk_b + chunk_c

        captured: list[ImagePayload] = []

        async def on_image(payload: ImagePayload) -> None:
            captured.append(payload)

        handler = _make_handler()
        handler.set_image_upload_callback(on_image)

        image_id = "img-aaa-1"
        await handler.handle(_make_start(
            image_id, total_chunks=3, total_bytes=len(body),
            mime_type="image/jpeg", text="이거 봐줘",
            width=640, height=480,
        ))
        await handler.handle(_make_chunk(image_id, 0, chunk_a))
        await handler.handle(_make_chunk(image_id, 1, chunk_b))
        await handler.handle(_make_chunk(image_id, 2, chunk_c))
        await handler.handle(_make_stop(image_id))

        assert len(captured) == 1, "콜백이 정확히 1회 호출되어야 함"
        payload = captured[0]
        assert isinstance(payload, ImagePayload)
        assert payload.bytes_ == body
        assert payload.mime == "image/jpeg"
        assert payload.text == "이거 봐줘"
        assert payload.width == 640
        assert payload.height == 480


# ============================================================================
# 케이스 2: 콜백 미등록 — assemble은 되지만 호출 없음 + 경고 로그
# ============================================================================

class TestImageStreamWithoutCallback:
    async def test_no_callback_does_not_raise_and_logs_warning(
        self, caplog: pytest.LogCaptureFixture
    ):
        chunk_a = b"AAAA"
        chunk_b = b"BBBB"
        body = chunk_a + chunk_b

        # set_image_upload_callback 호출하지 않음 — _on_image_upload는 None 유지
        handler = _make_handler()

        image_id = "img-no-cb"
        with caplog.at_level(logging.WARNING, logger="src.bluetooth.handler"):
            await handler.handle(_make_start(
                image_id, total_chunks=2, total_bytes=len(body),
            ))
            await handler.handle(_make_chunk(image_id, 0, chunk_a))
            await handler.handle(_make_chunk(image_id, 1, chunk_b))
            await handler.handle(_make_stop(image_id))

        # 콜백 미등록 경고가 한 번 이상 찍혀야 한다
        warns = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert any("콜백 미등록" in r.getMessage() for r in warns), \
            f"콜백 미등록 경고 없음. records={[r.getMessage() for r in warns]}"


# ============================================================================
# 케이스 3: 청크 누락 — 콜백 호출 안 됨, 에러 로그
# ============================================================================

class TestImageStreamMissingChunk:
    async def test_missing_chunk_skips_callback_and_logs_error(
        self, caplog: pytest.LogCaptureFixture
    ):
        chunk_a = b"AAAA"
        chunk_b = b"BBBB"
        chunk_c = b"CCCC"
        body = chunk_a + chunk_b + chunk_c

        cb = AsyncMock()
        handler = _make_handler()
        handler.set_image_upload_callback(cb)

        image_id = "img-missing"
        with caplog.at_level(logging.ERROR, logger="src.bluetooth.handler"):
            await handler.handle(_make_start(
                image_id, total_chunks=3, total_bytes=len(body),
            ))
            await handler.handle(_make_chunk(image_id, 0, chunk_a))
            # seq=1 누락
            await handler.handle(_make_chunk(image_id, 2, chunk_c))
            await handler.handle(_make_stop(image_id))

        cb.assert_not_awaited()
        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert any("누락" in r.getMessage() for r in errors), \
            f"누락 에러 로그 없음. records={[r.getMessage() for r in errors]}"


# ============================================================================
# 케이스 4: 인터리브된 chat 메시지가 이미지 버퍼를 깨뜨리지 않음
# ============================================================================

class TestImageStreamInterleaved:
    async def test_chat_message_between_chunks_preserves_buffer(self):
        chunk_a = b"PART_A__"
        chunk_b = b"PART_B__"
        body = chunk_a + chunk_b

        chat_cb = AsyncMock()
        image_cb = AsyncMock()
        handler = _make_handler(on_chat=chat_cb)
        handler.set_image_upload_callback(image_cb)

        image_id = "img-interleave"
        await handler.handle(_make_start(image_id, 2, len(body)))
        await handler.handle(_make_chunk(image_id, 0, chunk_a))
        # 중간에 chat 메시지가 끼어들어도 image buffer는 보존되어야 함
        await handler.handle({"type": "chat", "text": "잠깐 텍스트"})
        await handler.handle(_make_chunk(image_id, 1, chunk_b))
        await handler.handle(_make_stop(image_id))

        chat_cb.assert_awaited_once_with("잠깐 텍스트", client_msg_id=None)
        image_cb.assert_awaited_once()
        delivered: ImagePayload = image_cb.await_args[0][0]
        assert delivered.bytes_ == body


# ============================================================================
# 케이스 5: 같은 imageId로 두 번 START — 이전 buffer 폐기
# ============================================================================

class TestImageStreamRestartedStream:
    async def test_second_start_discards_previous_buffer(
        self, caplog: pytest.LogCaptureFixture
    ):
        old_chunk = b"OLD_DATA"
        new_a = b"NEW_AAA_"
        new_b = b"NEW_BBB_"
        new_body = new_a + new_b

        cb = AsyncMock()
        handler = _make_handler()
        handler.set_image_upload_callback(cb)

        image_id = "img-retry"
        # 첫 START: 청크 1개만 보냄 (미완료 상태)
        await handler.handle(_make_start(image_id, total_chunks=2, total_bytes=16))
        await handler.handle(_make_chunk(image_id, 0, old_chunk))

        # 두 번째 START — 이전 미완료 buffer 폐기 경고가 찍혀야 함
        with caplog.at_level(logging.WARNING, logger="src.bluetooth.handler"):
            await handler.handle(_make_start(
                image_id, total_chunks=2, total_bytes=len(new_body),
            ))
        warns = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert any("이전 이미지 버퍼 폐기" in r.getMessage() for r in warns), \
            f"이전 버퍼 폐기 경고 없음. records={[r.getMessage() for r in warns]}"

        # 새 buffer로 청크 보내고 STOP
        await handler.handle(_make_chunk(image_id, 0, new_a))
        await handler.handle(_make_chunk(image_id, 1, new_b))
        await handler.handle(_make_stop(image_id))

        # 콜백은 새 데이터로만 정확히 1회
        cb.assert_awaited_once()
        delivered: ImagePayload = cb.await_args[0][0]
        assert delivered.bytes_ == new_body, \
            "이전 청크가 누적된 채 호출되면 안 됨"


# ============================================================================
# 케이스 6: camelCase JSON 키 정상 파싱 (안드 직렬화와 일치)
# ============================================================================

class TestImageStreamCamelCaseKeys:
    async def test_camel_case_fields_parsed_correctly(self):
        """안드는 imageId / totalChunks / totalBytes / mimeType 로 보낸다.

        snake_case로는 들어오지 않으므로 camelCase 우선 파싱 검증.
        """
        chunk = b"\x89PNG\r\n\x1a\n"  # PNG signature
        cb = AsyncMock()
        handler = _make_handler()
        handler.set_image_upload_callback(cb)

        image_id = "img-camel-1"
        # 명시적 camelCase 키만 사용
        start_msg = {
            "type": "image_stream_start",
            "imageId": image_id,
            "totalChunks": 1,
            "totalBytes": len(chunk),
            "mimeType": "image/png",
            "text": "PNG 테스트",
            "width": 100,
            "height": 200,
        }
        chunk_msg = {
            "type": "image_chunk",
            "imageId": image_id,
            "seq": 0,
            "data": _b64(chunk),
        }
        stop_msg = {"type": "image_stream_stop", "imageId": image_id}

        await handler.handle(start_msg)
        await handler.handle(chunk_msg)
        await handler.handle(stop_msg)

        cb.assert_awaited_once()
        payload: ImagePayload = cb.await_args[0][0]
        assert payload.bytes_ == chunk
        assert payload.mime == "image/png"
        assert payload.text == "PNG 테스트"
        assert payload.width == 100
        assert payload.height == 200
