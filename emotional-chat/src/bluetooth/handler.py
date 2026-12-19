"""블루투스 메시지 핸들러

수신된 메시지를 타입별로 라우팅하여 적절한 콜백을 호출한다.
공유 인터페이스 계약서의 Android -> RPi 메시지를 처리한다.
"""
import logging
from typing import Awaitable, Callable, Coroutine, Optional

from .image_buffer import ImageBuffer, ImagePayload

logger = logging.getLogger(__name__)

AsyncCallback = Callable[..., Coroutine]
ImageUploadCallback = Callable[[ImagePayload], Awaitable[None]]


class MessageHandler:
    """메시지 타입별 라우팅 핸들러

    Args:
        on_setting: setting 메시지 콜백 (key, value)
        on_mic_control: mic_control 메시지 콜백 (enabled)
        on_chat: chat 메시지 콜백 (text)
        on_wifi_config: wifi_config 메시지 콜백 (ssid, password)
        on_status_request: status_request 메시지 콜백 ()
        on_settings_request: settings_request 메시지 콜백 ()
        on_pong: pong 메시지 콜백 ()
        on_wifi_scan_request: wifi_scan_request 메시지 콜백 ()
        on_wifi_connect_request: wifi_connect_request 메시지 콜백 (ssid, password)
        on_conversation_history_request: conversation_history_request 메시지 콜백 (before_id, limit)
    """

    def __init__(
        self,
        on_setting: AsyncCallback,
        on_mic_control: AsyncCallback,
        on_chat: AsyncCallback,
        on_wifi_config: AsyncCallback,
        on_status_request: AsyncCallback,
        on_settings_request: AsyncCallback,
        on_pong: Optional[AsyncCallback] = None,
        on_wifi_scan_request: Optional[AsyncCallback] = None,
        on_wifi_connect_request: Optional[AsyncCallback] = None,
        on_conversation_history_request: Optional[AsyncCallback] = None,
        on_memory_list_request: Optional[AsyncCallback] = None,
        on_memory_delete_request: Optional[AsyncCallback] = None,
        on_memory_clear_request: Optional[AsyncCallback] = None,
        on_memory_stats_request: Optional[AsyncCallback] = None,
        on_conversation_clear_request: Optional[AsyncCallback] = None,
        on_profile_request: Optional[AsyncCallback] = None,
        on_profile_fact_delete_request: Optional[AsyncCallback] = None,
        on_audio_stream_start: Optional[AsyncCallback] = None,
        on_audio_chunk: Optional[AsyncCallback] = None,
        on_audio_stream_stop: Optional[AsyncCallback] = None,
        on_cost_summary_request: Optional[AsyncCallback] = None,
        on_cost_history_request: Optional[AsyncCallback] = None,
        on_cost_clear_request: Optional[AsyncCallback] = None,
        on_reset_pairing_request: Optional[AsyncCallback] = None,
    ) -> None:
        self._handlers = {
            "setting": self._handle_setting,
            "mic_control": self._handle_mic_control,
            "chat": self._handle_chat,
            "wifi_config": self._handle_wifi_config,
            "status_request": self._handle_status_request,
            "settings_request": self._handle_settings_request,
            "pong": self._handle_pong,
            "wifi_scan_request": self._handle_wifi_scan_request,
            "wifi_connect_request": self._handle_wifi_connect_request,
            "conversation_history_request": self._handle_conversation_history_request,
            "memory_list_request": self._handle_memory_list_request,
            "memory_delete_request": self._handle_memory_delete_request,
            "memory_clear_request": self._handle_memory_clear_request,
            "memory_stats_request": self._handle_memory_stats_request,
            "conversation_clear_request": self._handle_conversation_clear_request,
            "profile_request": self._handle_profile_request,
            "profile_fact_delete_request": self._handle_profile_fact_delete_request,
            "audio_stream_start": self._handle_audio_stream_start,
            "audio_chunk": self._handle_audio_chunk,
            "audio_stream_stop": self._handle_audio_stream_stop,
            "image_stream_start": self._handle_image_stream_start,
            "image_chunk": self._handle_image_chunk,
            "image_stream_stop": self._handle_image_stream_stop,
            "cost_summary_request": self._handle_cost_summary_request,
            "cost_history_request": self._handle_cost_history_request,
            "cost_clear_request": self._handle_cost_clear_request,
            "reset_pairing_request": self._handle_reset_pairing_request,
        }
        self._on_setting = on_setting
        self._on_mic_control = on_mic_control
        self._on_chat = on_chat
        self._on_wifi_config = on_wifi_config
        self._on_status_request = on_status_request
        self._on_settings_request = on_settings_request
        self._on_pong = on_pong
        self._on_wifi_scan_request = on_wifi_scan_request
        self._on_wifi_connect_request = on_wifi_connect_request
        self._on_conversation_history_request = on_conversation_history_request
        self._on_memory_list_request = on_memory_list_request
        self._on_memory_delete_request = on_memory_delete_request
        self._on_memory_clear_request = on_memory_clear_request
        self._on_memory_stats_request = on_memory_stats_request
        self._on_conversation_clear_request = on_conversation_clear_request
        self._on_profile_request = on_profile_request
        self._on_profile_fact_delete_request = on_profile_fact_delete_request
        self._on_audio_stream_start = on_audio_stream_start
        self._on_audio_chunk = on_audio_chunk
        self._on_audio_stream_stop = on_audio_stream_stop
        self._on_cost_summary_request = on_cost_summary_request
        self._on_cost_history_request = on_cost_history_request
        self._on_cost_clear_request = on_cost_clear_request
        self._on_reset_pairing_request = on_reset_pairing_request

        # 이미지 업로드 스트리밍 (Android → RPi)
        # 콜백은 set_image_upload_callback()으로 후 등록한다.
        # _image_buffer는 START에서 생성되고 STOP에서 None으로 비워진다.
        self._on_image_upload: Optional[ImageUploadCallback] = None
        self._image_buffer: Optional[ImageBuffer] = None

    def set_image_upload_callback(self, cb: ImageUploadCallback) -> None:
        """이미지 업로드 완료 콜백 등록

        Wave 3 오케스트레이터가 자신의 _on_image 핸들러를 등록할 때 사용.
        """
        self._on_image_upload = cb

    async def handle(self, msg: dict) -> None:
        """메시지를 타입별로 라우팅"""
        msg_type = msg.get("type")
        # 메시지 크기는 dict 키 수로 근사 (raw 바이트는 server 레이어에서 측정)
        size_approx = len(msg) if isinstance(msg, dict) else 0
        logger.debug(
            "[bt-handler] msg recv type=%s size=%d", msg_type, size_approx
        )
        if not msg_type:
            logger.warning("[bt-handler] msg recv 실패: type 없음 msg=%s", msg)
            return

        handler = self._handlers.get(msg_type)
        if handler:
            try:
                await handler(msg)
            except Exception as e:
                logger.error(
                    "[bt-handler] msg dispatch 실패 type=%s: %s",
                    msg_type,
                    e,
                    exc_info=True,
                )
        else:
            logger.warning(
                "[bt-handler] msg dispatch 실패: 미지원 타입 type=%s", msg_type
            )

    async def _handle_setting(self, msg: dict) -> None:
        key = msg.get("key")
        value = msg.get("value")
        if key is None or value is None:
            logger.warning(
                "[bt-handler] setting 처리 실패: key/value 없음 msg=%s", msg
            )
            return
        await self._on_setting(key, value)

    async def _handle_mic_control(self, msg: dict) -> None:
        enabled = msg.get("enabled")
        if enabled is None:
            logger.warning("[bt-handler] mic_control 처리 실패: enabled 없음")
            return
        await self._on_mic_control(enabled)

    async def _handle_chat(self, msg: dict) -> None:
        text = msg.get("text")
        if not text:
            logger.warning("[bt-handler] chat 처리 실패: text 없음")
            return
        # client_msg_id (optional) — 클라이언트의 dedupe/매칭 용도로 쓰이며,
        # echo conversation_entry에 echo_of_client_msg_id로 reflect된다.
        # 빈 문자열/None은 그대로 None으로 전달 (legacy 호환).
        client_msg_id = msg.get("client_msg_id") or None
        logger.debug(
            "[bt-handler] chat route len=%d client_msg_id=%s",
            len(text),
            client_msg_id,
        )
        try:
            await self._on_chat(text, client_msg_id=client_msg_id)
        except TypeError:
            # 호환성: 콜백이 client_msg_id 인자를 받지 않는 옛 시그니처일 경우
            await self._on_chat(text)

    async def _handle_wifi_config(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        password = msg.get("password")
        if not ssid:
            logger.warning("[bt-handler] wifi_config 처리 실패: ssid 없음")
            return
        await self._on_wifi_config(ssid, password or "")

    async def _handle_status_request(self, msg: dict) -> None:
        await self._on_status_request()

    async def _handle_settings_request(self, msg: dict) -> None:
        await self._on_settings_request()

    async def _handle_pong(self, msg: dict) -> None:
        if self._on_pong:
            await self._on_pong()

    async def _handle_wifi_scan_request(self, msg: dict) -> None:
        if self._on_wifi_scan_request:
            await self._on_wifi_scan_request()

    async def _handle_wifi_connect_request(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        if not ssid:
            logger.warning(
                "[bt-handler] wifi_connect_request 처리 실패: ssid 없음"
            )
            return
        password = msg.get("password", "")
        if self._on_wifi_connect_request:
            await self._on_wifi_connect_request(ssid, password)

    async def _handle_conversation_history_request(self, msg: dict) -> None:
        if self._on_conversation_history_request:
            before_id = msg.get("before_id")
            limit = msg.get("limit", 50)
            await self._on_conversation_history_request(before_id, limit)

    async def _handle_memory_list_request(self, msg: dict) -> None:
        category = msg.get("category")
        limit = msg.get("limit", 50)
        if self._on_memory_list_request:
            await self._on_memory_list_request(category, limit)
        else:
            logger.warning("[bt-handler] memory_list_request 핸들러 미등록")

    async def _handle_memory_delete_request(self, msg: dict) -> None:
        memory_id = msg.get("memory_id")
        if memory_id is None:
            logger.warning(
                "[bt-handler] memory_delete_request 처리 실패: memory_id 없음 msg=%s",
                msg,
            )
            return
        if self._on_memory_delete_request:
            await self._on_memory_delete_request(memory_id)
        else:
            logger.warning("[bt-handler] memory_delete_request 핸들러 미등록")

    async def _handle_memory_clear_request(self, msg: dict) -> None:
        if self._on_memory_clear_request:
            await self._on_memory_clear_request()
        else:
            logger.warning("[bt-handler] memory_clear_request 핸들러 미등록")

    async def _handle_memory_stats_request(self, msg: dict) -> None:
        if self._on_memory_stats_request:
            await self._on_memory_stats_request()
        else:
            logger.warning("[bt-handler] memory_stats_request 핸들러 미등록")

    async def _handle_conversation_clear_request(self, msg: dict) -> None:
        if self._on_conversation_clear_request:
            await self._on_conversation_clear_request()
        else:
            logger.warning(
                "[bt-handler] conversation_clear_request 핸들러 미등록"
            )

    async def _handle_profile_request(self, msg: dict) -> None:
        if self._on_profile_request:
            await self._on_profile_request()
        else:
            logger.warning("[bt-handler] profile_request 핸들러 미등록")

    async def _handle_profile_fact_delete_request(self, msg: dict) -> None:
        fact = msg.get("fact")
        category = msg.get("category", "identity")
        if not fact:
            logger.warning(
                "[bt-handler] profile_fact_delete_request 처리 실패: fact 없음 msg=%s",
                msg,
            )
            return
        if self._on_profile_fact_delete_request:
            await self._on_profile_fact_delete_request(fact, category)
        else:
            logger.warning(
                "[bt-handler] profile_fact_delete_request 핸들러 미등록"
            )

    async def _handle_audio_stream_start(self, msg: dict) -> None:
        sample_rate = msg.get("sample_rate", 16000)
        channels = msg.get("channels", 1)
        encoding = msg.get("encoding", "pcm_16bit")
        if self._on_audio_stream_start:
            logger.info(
                "[bt-handler] audio_stream 시작 sample_rate=%s channels=%s encoding=%s",
                sample_rate,
                channels,
                encoding,
            )
            await self._on_audio_stream_start(sample_rate, channels, encoding)
        else:
            logger.warning("[bt-handler] audio_stream_start 핸들러 미등록")

    async def _handle_audio_chunk(self, msg: dict) -> None:
        data = msg.get("data")
        seq = msg.get("seq", 0)
        if not data:
            logger.warning("[bt-handler] audio_chunk 처리 실패: data 없음")
            return
        if self._on_audio_chunk:
            # audio_chunk는 폭발성 이벤트 — DEBUG로 누적 노출
            logger.debug(
                "[bt-handler] audio_chunk recv seq=%s size=%d",
                seq,
                len(data) if isinstance(data, (str, bytes)) else 0,
            )
            await self._on_audio_chunk(data, seq)
        else:
            logger.warning("[bt-handler] audio_chunk 핸들러 미등록")

    async def _handle_audio_stream_stop(self, msg: dict) -> None:
        if self._on_audio_stream_stop:
            logger.info("[bt-handler] audio_stream 완료 reason=stop")
            await self._on_audio_stream_stop()
        else:
            logger.warning("[bt-handler] audio_stream_stop 핸들러 미등록")

    # --- 이미지 업로드 스트리밍 (Android → RPi) ---
    # camelCase JSON 키로 들어옴: imageId / totalChunks / totalBytes / mimeType
    # (안드로이드 직렬화와 정확히 일치해야 함)

    async def _handle_image_stream_start(self, msg: dict) -> None:
        image_id = msg.get("imageId")
        total_chunks = msg.get("totalChunks")
        total_bytes = msg.get("totalBytes")
        if image_id is None or total_chunks is None or total_bytes is None:
            logger.warning(
                "[bt-handler] image_stream_start 처리 실패: 필드 누락 imageId=%s totalChunks=%s totalBytes=%s",
                image_id,
                total_chunks,
                total_bytes,
            )
            return
        try:
            total_chunks_int = int(total_chunks)
            total_bytes_int = int(total_bytes)
        except (TypeError, ValueError):
            logger.warning(
                "[bt-handler] image_stream_start 처리 실패: totalChunks/totalBytes 정수 변환 실패 %s / %s",
                total_chunks,
                total_bytes,
            )
            return

        # 이전 미완료 버퍼가 있으면 폐기 (안드 재시도 등)
        if self._image_buffer is not None:
            logger.warning(
                "[bt-handler] 이전 이미지 버퍼 폐기 image_id=%s progress=%d/%d",
                self._image_buffer.image_id,
                len(self._image_buffer.chunks),
                self._image_buffer.total_chunks,
            )

        self._image_buffer = ImageBuffer(
            image_id=str(image_id),
            total_chunks=total_chunks_int,
            total_bytes=total_bytes_int,
            mime_type=msg.get("mimeType", "image/jpeg"),
            text=msg.get("text", "") or "",
            width=int(msg.get("width", 0) or 0),
            height=int(msg.get("height", 0) or 0),
        )
        logger.info(
            "[bt-handler] image_upload 시작 image_id=%s total_chunks=%d total_bytes=%d size=%dx%d mime=%s",
            self._image_buffer.image_id,
            self._image_buffer.total_chunks,
            self._image_buffer.total_bytes,
            self._image_buffer.width,
            self._image_buffer.height,
            self._image_buffer.mime_type,
        )

    async def _handle_image_chunk(self, msg: dict) -> None:
        if self._image_buffer is None:
            logger.warning(
                "[bt-handler] image_chunk 처리 실패: 진행 중인 버퍼 없음"
            )
            return
        image_id = msg.get("imageId")
        if image_id is None:
            logger.warning("[bt-handler] image_chunk 처리 실패: imageId 없음")
            return
        if image_id != self._image_buffer.image_id:
            logger.warning(
                "[bt-handler] image_chunk 처리 실패: image_id 불일치 수신=%s 진행=%s (무시)",
                image_id,
                self._image_buffer.image_id,
            )
            return
        seq = msg.get("seq")
        data = msg.get("data")
        if seq is None or data is None:
            logger.warning(
                "[bt-handler] image_chunk 처리 실패: 필드 누락 seq=%s data=%s",
                seq,
                bool(data),
            )
            return
        try:
            self._image_buffer.add_chunk(int(seq), str(data))
            # 이미지 청크 진행 상태 (폭발성 이벤트 → DEBUG)
            received = len(self._image_buffer.chunks)
            logger.debug(
                "[bt-handler] image_upload 진행 image_id=%s chunk_idx=%s/%d bytes_received=%d/%d",
                self._image_buffer.image_id,
                received,
                self._image_buffer.total_chunks,
                self._image_buffer.received_bytes()
                if hasattr(self._image_buffer, "received_bytes")
                else 0,
                self._image_buffer.total_bytes,
            )
        except Exception as e:
            logger.error(
                "[bt-handler] image_chunk 디코딩 실패 seq=%s: %s",
                seq,
                e,
                exc_info=True,
            )

    async def _handle_image_stream_stop(self, msg: dict) -> None:
        buf = self._image_buffer
        self._image_buffer = None
        if buf is None:
            logger.warning(
                "[bt-handler] image_stream_stop 처리 실패: 진행 중인 버퍼 없음"
            )
            return
        if not buf.is_complete():
            logger.error(
                "[bt-handler] image_upload 실패: 청크 누락 received=%d/%d image_id=%s",
                len(buf.chunks),
                buf.total_chunks,
                buf.image_id,
            )
            return
        data = buf.assemble()
        if data is None:
            logger.error(
                "[bt-handler] image_upload 실패: 조립 실패 image_id=%s",
                buf.image_id,
            )
            return
        if not self._on_image_upload:
            logger.warning(
                "[bt-handler] image_upload 콜백 미등록 — 이미지 폐기 image_id=%s",
                buf.image_id,
            )
            return
        logger.info(
            "[bt-handler] image_upload 완료 image_id=%s bytes=%d",
            buf.image_id,
            len(data),
        )
        await self._on_image_upload(
            ImagePayload(
                bytes_=data,
                mime=buf.mime_type,
                text=buf.text,
                width=buf.width,
                height=buf.height,
            )
        )

    async def _handle_cost_summary_request(self, msg: dict) -> None:
        if self._on_cost_summary_request:
            await self._on_cost_summary_request()
        else:
            logger.warning("[bt-handler] cost_summary_request 핸들러 미등록")

    async def _handle_cost_history_request(self, msg: dict) -> None:
        if not self._on_cost_history_request:
            logger.warning("[bt-handler] cost_history_request 핸들러 미등록")
            return
        page_raw = msg.get("page", 1)
        page_size_raw = msg.get("page_size", 50)
        try:
            page = int(page_raw) if page_raw is not None else 1
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(page_size_raw) if page_size_raw is not None else 50
        except (TypeError, ValueError):
            page_size = 50
        if page < 1:
            page = 1
        if page_size < 1:
            page_size = 50
        await self._on_cost_history_request(page, page_size)

    async def _handle_reset_pairing_request(self, msg: dict) -> None:
        """페어링 리셋 요청 — 서버가 자기 BD_ADDR 페어링 정보 삭제 (BlueZ RemoveDevice)"""
        if self._on_reset_pairing_request:
            await self._on_reset_pairing_request()
        else:
            logger.warning("[bt-handler] reset_pairing_request 핸들러 미등록")

    async def _handle_cost_clear_request(self, msg: dict) -> None:
        if self._on_cost_clear_request:
            await self._on_cost_clear_request()
        else:
            logger.warning("[bt-handler] cost_clear_request 핸들러 미등록")
