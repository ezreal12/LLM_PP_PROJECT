"""ImageBuffer 단위 테스트 (Wave 2 B2)

플랜: docs/plans/llm-default-and-image-upload-plan-2026-04.md §B-7
검증: docs/plans/llm-default-and-image-upload-e2e-verification-plan-2026-04-27.md §5-2
"""
from __future__ import annotations

import base64
import logging

import pytest

from src.bluetooth.image_buffer import ImageBuffer, ImagePayload


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _make_buffer(total_chunks: int, total_bytes: int) -> ImageBuffer:
    return ImageBuffer(
        image_id="img-test-1",
        total_chunks=total_chunks,
        total_bytes=total_bytes,
        mime_type="image/jpeg",
        text="hi",
        width=100,
        height=100,
    )


class TestImageBufferAccumulation:
    """케이스 1: chunk 정상 누적 + assemble 결과 일치"""

    def test_three_chunks_complete_and_assemble_matches(self) -> None:
        chunk0 = b"AAAA"
        chunk1 = b"BBBB"
        chunk2 = b"CCCC"
        total = chunk0 + chunk1 + chunk2

        buf = _make_buffer(total_chunks=3, total_bytes=len(total))
        assert not buf.is_complete()
        buf.add_chunk(0, _b64(chunk0))
        assert not buf.is_complete()
        buf.add_chunk(1, _b64(chunk1))
        assert not buf.is_complete()
        buf.add_chunk(2, _b64(chunk2))
        assert buf.is_complete()

        assembled = buf.assemble()
        assert assembled is not None
        assert assembled == total
        assert len(assembled) == len(total)

    def test_assemble_respects_seq_order_not_arrival_order(self) -> None:
        # seq 역순으로 도착해도 assemble은 seq 순서로 연결
        chunk0 = b"\x00\x01"
        chunk1 = b"\x02\x03"
        total = chunk0 + chunk1
        buf = _make_buffer(total_chunks=2, total_bytes=len(total))
        buf.add_chunk(1, _b64(chunk1))
        buf.add_chunk(0, _b64(chunk0))
        assert buf.assemble() == total


class TestImageBufferDuplicateSeq:
    """케이스 2: 같은 seq 중복 add_chunk → 두 번째 무시 (경고 로그만)"""

    def test_duplicate_seq_is_ignored_with_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        chunk0 = b"AAAA"
        chunk1 = b"BBBB"
        total = chunk0 + chunk1
        buf = _make_buffer(total_chunks=2, total_bytes=len(total))

        buf.add_chunk(0, _b64(chunk0))
        # 같은 seq=0으로 다른 데이터 추가 시도
        with caplog.at_level(logging.WARNING, logger="src.bluetooth.image_buffer"):
            buf.add_chunk(0, _b64(b"ZZZZ"))

        # 첫 번째 데이터가 보존되어야 함
        assert buf.chunks[0] == chunk0
        # is_complete는 아직 False (seq=1이 없으므로)
        assert not buf.is_complete()

        # 경고 로그 확인
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert any("중복" in r.getMessage() for r in warnings), \
            f"중복 경고 로그 없음. records={[r.getMessage() for r in warnings]}"

        # 정상적으로 seq=1을 추가하면 완료되어야 함
        buf.add_chunk(1, _b64(chunk1))
        assert buf.is_complete()
        assert buf.assemble() == total


class TestImageBufferMissingChunk:
    """케이스 3: 청크 누락 → is_complete=False, assemble=None"""

    def test_missing_chunk_returns_none_on_assemble(self) -> None:
        chunk0 = b"AAAA"
        chunk1 = b"BBBB"
        chunk2 = b"CCCC"
        total = chunk0 + chunk1 + chunk2

        buf = _make_buffer(total_chunks=3, total_bytes=len(total))
        buf.add_chunk(0, _b64(chunk0))
        # seq=1 누락
        buf.add_chunk(2, _b64(chunk2))

        assert not buf.is_complete()
        assert buf.assemble() is None


class TestImageBufferTotalBytesMismatch:
    """케이스 4: 청크 합 != total_bytes → assemble=None + 에러 로그"""

    def test_total_bytes_mismatch_logs_error_and_returns_none(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        chunk0 = b"AAAA"
        chunk1 = b"BBBB"
        actual_total = chunk0 + chunk1  # 8 bytes

        # total_bytes를 잘못 신고 (16)
        buf = _make_buffer(total_chunks=2, total_bytes=16)
        buf.add_chunk(0, _b64(chunk0))
        buf.add_chunk(1, _b64(chunk1))
        assert buf.is_complete()

        with caplog.at_level(logging.ERROR, logger="src.bluetooth.image_buffer"):
            result = buf.assemble()

        assert result is None, f"크기 불일치 시 None을 반환해야 함. got={result!r}"

        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert any("크기 불일치" in r.getMessage() for r in errors), \
            f"크기 불일치 에러 로그 없음. records={[r.getMessage() for r in errors]}"


class TestImagePayloadDataclass:
    """ImagePayload는 Wave 3 C2 에이전트가 import할 단일 진입점이므로 인스턴스화 검증"""

    def test_image_payload_constructs_with_expected_fields(self) -> None:
        payload = ImagePayload(
            bytes_=b"\xff\xd8\xff",
            mime="image/jpeg",
            text="hello",
            width=640,
            height=480,
        )
        assert payload.bytes_ == b"\xff\xd8\xff"
        assert payload.mime == "image/jpeg"
        assert payload.text == "hello"
        assert payload.width == 640
        assert payload.height == 480
