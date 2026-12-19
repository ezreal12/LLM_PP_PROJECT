"""이미지 청크 누적 버퍼 (RemoteAudioBuffer 패턴 참조)

Android → RPi 이미지 업로드 스트리밍의 서버 측 누적 버퍼와
조립 완료된 이미지를 오케스트레이터로 전달하기 위한 페이로드 dataclass를
정의한다. 메시지 타입은 protocol.MessageType.IMAGE_STREAM_START / IMAGE_CHUNK /
IMAGE_STREAM_STOP 와 짝을 이룬다.
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class ImageBuffer:
    """단일 이미지의 청크 누적 버퍼

    Attributes:
        image_id: 안드로이드가 부여한 이미지 식별자 (START/CHUNK/STOP 일치)
        total_chunks: 전체 청크 수 (예: 4)
        total_bytes: 조립 후 기대되는 원본 이미지 바이트 수
        mime_type: 이미지 MIME 타입 (예: "image/jpeg")
        text: 사용자가 함께 보낸 텍스트 (없으면 빈 문자열)
        width: 이미지 가로 픽셀 수
        height: 이미지 세로 픽셀 수
        chunks: seq -> 디코딩된 바이트 매핑
    """

    image_id: str
    total_chunks: int
    total_bytes: int
    mime_type: str
    text: str
    width: int
    height: int
    chunks: dict[int, bytes] = field(default_factory=dict)

    def add_chunk(self, seq: int, b64: str) -> None:
        """base64 인코딩된 청크를 디코딩하여 누적

        같은 seq가 두 번 들어오면 두 번째는 경고 후 무시한다.
        잘못된 base64는 base64.binascii.Error를 호출자로 전파.
        """
        if seq in self.chunks:
            logger.warning("이미지 청크 중복 seq=%d image_id=%s", seq, self.image_id)
            return
        self.chunks[seq] = base64.b64decode(b64)

    def is_complete(self) -> bool:
        """모든 청크가 도착했는지 여부 (seq 인덱스 무관, 개수 기준)"""
        return len(self.chunks) == self.total_chunks

    def assemble(self) -> Optional[bytes]:
        """청크를 seq 순서대로 이어 붙여 단일 바이트 시퀀스로 반환

        - 청크가 부족하면 None
        - 합산 바이트 수가 total_bytes와 다르면 에러 로그 후 None
        """
        if not self.is_complete():
            return None
        ordered = b"".join(self.chunks[i] for i in range(self.total_chunks))
        if len(ordered) != self.total_bytes:
            logger.error(
                "이미지 크기 불일치 expected=%d got=%d image_id=%s",
                self.total_bytes,
                len(ordered),
                self.image_id,
            )
            return None
        return ordered


@dataclass
class ImagePayload:
    """오케스트레이터로 전달되는 조립 완료된 이미지 페이로드

    Wave 3 C2 (오케스트레이터) 에이전트가 import할 단일 위치.

    Attributes:
        bytes_: 디코딩된 이미지 원본 바이트
        mime: MIME 타입 (예: "image/jpeg")
        text: 사용자가 함께 보낸 텍스트 (빈 문자열 가능)
        width: 가로 픽셀
        height: 세로 픽셀
    """

    bytes_: bytes
    mime: str
    text: str
    width: int
    height: int
