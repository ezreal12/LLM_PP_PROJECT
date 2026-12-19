"""블루투스 메시지 프로토콜

JSON + 줄바꿈(\n) 구분자 기반의 메시지 프로토콜.
공유 인터페이스 계약서(shared-interface-contract.md)를 구현한다.
"""
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

MAX_MESSAGE_SIZE = 32768   # 32KB (계약서 v2.0)
MAX_BUFFER_SIZE_BYTES = 2 * 1024 * 1024  # 2MB 바이트 버퍼 오버플로우 가드


class MessageType:
    """메시지 타입 상수"""

    # Android -> RPi
    SETTING = "setting"
    MIC_CONTROL = "mic_control"
    CHAT = "chat"
    WIFI_CONFIG = "wifi_config"
    STATUS_REQUEST = "status_request"
    SETTINGS_REQUEST = "settings_request"

    # RPi -> Android
    STATUS = "status"
    SETTING_ACK = "setting_ack"
    ERROR = "error"
    SETTINGS_RESPONSE = "settings_response"
    CONVERSATION_ENTRY = "conversation_entry"
    CONVERSATION_ENTRY_PARTIAL = "conversation_entry_partial"
    PIPELINE_STATUS = "pipeline_status"
    CONVERSATION_HISTORY = "conversation_history"

    # Android -> RPi (대화 이력 요청)
    CONVERSATION_HISTORY_REQUEST = "conversation_history_request"

    # Heartbeat
    PING = "ping"
    PONG = "pong"

    # 페어링 리셋 (비대칭 페어링 비상 회복)
    # Android → RPi: 안드로이드 앱의 "페어링 초기화" 버튼이 누른다
    # RPi가 자기 BD_ADDR 페어링 정보를 BlueZ에서 RemoveDevice
    RESET_PAIRING_REQUEST = "reset_pairing_request"
    # RPi → Android: ACK 전송 후 ~300ms 뒤 RemoveDevice (RFCOMM 자동 종료)
    RESET_PAIRING_ACK = "reset_pairing_ack"

    # Wi-Fi 기능 (신규 — MASTER-PLAN v1.0)
    # Android -> RPi
    WIFI_SCAN_REQUEST = "wifi_scan_request"
    WIFI_CONNECT_REQUEST = "wifi_connect_request"
    # RPi -> Android
    WIFI_DEVICE_INFO = "wifi_device_info"
    WIFI_SCAN_RESULT = "wifi_scan_result"
    WIFI_CONNECT_ACK = "wifi_connect_ack"
    WIFI_STATUS = "wifi_status"

    # 메모리 관리 — Android → RPi
    MEMORY_LIST_REQUEST = "memory_list_request"
    MEMORY_DELETE_REQUEST = "memory_delete_request"
    MEMORY_CLEAR_REQUEST = "memory_clear_request"
    MEMORY_STATS_REQUEST = "memory_stats_request"
    CONVERSATION_CLEAR_REQUEST = "conversation_clear_request"
    PROFILE_REQUEST = "profile_request"
    PROFILE_FACT_DELETE_REQUEST = "profile_fact_delete_request"

    # 메모리 관리 — RPi → Android
    MEMORY_LIST_RESULT = "memory_list_result"
    MEMORY_DELETE_ACK = "memory_delete_ack"
    MEMORY_CLEAR_ACK = "memory_clear_ack"
    MEMORY_STATS_RESULT = "memory_stats_result"
    CONVERSATION_CLEAR_ACK = "conversation_clear_ack"
    PROFILE_RESULT = "profile_result"
    PROFILE_FACT_DELETE_ACK = "profile_fact_delete_ack"

    # 오디오 스트리밍 — Android → RPi
    AUDIO_STREAM_START = "audio_stream_start"
    AUDIO_CHUNK = "audio_chunk"
    AUDIO_STREAM_STOP = "audio_stream_stop"

    # 오디오 스트리밍 — RPi → Android
    AUDIO_STREAM_ACK = "audio_stream_ack"

    # 이미지 업로드 스트리밍 — Android → RPi
    IMAGE_STREAM_START = "image_stream_start"
    IMAGE_CHUNK = "image_chunk"
    IMAGE_STREAM_STOP = "image_stream_stop"

    # 비용 추적 — Android → RPi
    COST_SUMMARY_REQUEST = "cost_summary_request"
    COST_HISTORY_REQUEST = "cost_history_request"
    COST_CLEAR_REQUEST = "cost_clear_request"

    # 비용 추적 — RPi → Android
    COST_SUMMARY_RESPONSE = "cost_summary_response"
    COST_HISTORY_RESPONSE = "cost_history_response"
    COST_CLEAR_ACK = "cost_clear_ack"


class MessageProtocol:
    """JSON + 줄바꿈 기반 메시지 프로토콜

    메시지 형식: JSON 문자열 + '\n' (줄바꿈)
    인코딩: UTF-8
    최대 크기: 32KB (32768 bytes)
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._byte_buffer = b""  # T-S-01: UTF-8 분할 누적용 바이트 버퍼

    def encode(self, msg: dict) -> bytes:
        """dict를 전송용 바이트로 인코딩

        Args:
            msg: 전송할 메시지 dict (반드시 "type" 필드 포함)

        Returns:
            UTF-8 인코딩된 JSON + 줄바꿈 바이트

        Raises:
            ValueError: 4KB 초과 시
        """
        data = json.dumps(msg, ensure_ascii=False) + "\n"
        encoded = data.encode("utf-8")
        if len(encoded) > MAX_MESSAGE_SIZE:
            logger.error("메시지 크기 초과: type=%s, size=%d", msg.get('type'), len(encoded))
            raise ValueError(
                f"메시지 크기 {len(encoded)} bytes가 32KB 제한을 초과합니다"
            )
        return encoded

    def decode(self, raw: bytes) -> Optional[dict]:
        """바이트를 dict로 디코딩

        Args:
            raw: 수신된 바이트 데이터

        Returns:
            파싱된 dict 또는 None (실패 시)
        """
        try:
            text = raw.decode("utf-8").strip()
            msg = json.loads(text)
            if "type" not in msg:
                logger.warning("type 필드 없는 메시지: %s", text[:50])
                return None
            return msg
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error("메시지 디코딩 오류: %s", e)
            return None

    def feed(self, data: bytes) -> list[dict]:
        """스트림 데이터를 버퍼에 추가하고 완성된 메시지를 반환

        RFCOMM 스트림에서 데이터가 조각으로 도착할 수 있으므로
        줄바꿈 기준으로 버퍼링하여 완전한 메시지만 반환한다.

        Args:
            data: 수신된 바이트 조각

        Returns:
            완성된 메시지 dict 리스트
        """
        try:
            self._buffer += data.decode("utf-8")
        except UnicodeDecodeError as e:
            logger.error("UTF-8 디코딩 오류: %s", e)
            return []
        messages = []

        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if "type" in msg:
                    messages.append(msg)
                else:
                    logger.warning("type 없는 메시지 무시: %s", line[:50])
            except json.JSONDecodeError:
                logger.error("JSON 파싱 실패: %s", line[:50])

        return messages

    def feed_bytes(self, data: bytes) -> list[dict]:
        """바이트 누적 → '\n' 분리 → 줄 단위 UTF-8 decode → JSON 파싱.

        RFCOMM 스트림에서 멀티바이트 UTF-8 문자가 recv 경계에서 잘릴 수 있으므로
        바이트 레벨에서 누적 후 '\n' 기준으로 분리하고, 줄 단위로 decode/파싱한다.

        Args:
            data: 수신된 바이트 조각 (recv 1회 반환값)

        Returns:
            완성된 메시지 dict 리스트 (비어있을 수 있음)
        """
        self._byte_buffer += data

        if len(self._byte_buffer) > MAX_BUFFER_SIZE_BYTES:
            logger.error(
                "바이트 버퍼 오버플로우: %d bytes > %d bytes — 버퍼 초기화",
                len(self._byte_buffer), MAX_BUFFER_SIZE_BYTES,
            )
            self._byte_buffer = b""
            return []

        messages = []

        while b"\n" in self._byte_buffer:
            line_bytes, self._byte_buffer = self._byte_buffer.split(b"\n", 1)
            if not line_bytes.strip():
                continue
            try:
                line = line_bytes.decode("utf-8")
            except UnicodeDecodeError as e:
                logger.error("줄 단위 UTF-8 decode 실패 (해당 라인 폐기): %s", e)
                continue
            try:
                msg = json.loads(line)
                if isinstance(msg, dict) and "type" in msg:
                    messages.append(msg)
                else:
                    logger.warning("type 없는 메시지 무시: %s", line[:50])
            except json.JSONDecodeError as e:
                logger.error("JSON 파싱 실패: %s — %s", e, line[:50])

        return messages

    def reset_buffer(self) -> None:
        """버퍼 초기화"""
        self._buffer = ""
        self._byte_buffer = b""

    # --- 편의 메서드: RPi -> Android 메시지 생성 ---

    @staticmethod
    def make_status(state: str, mic: bool, bt: bool) -> dict:
        return {"type": MessageType.STATUS, "state": state, "mic": mic, "bt": bt}

    @staticmethod
    def make_setting_ack(key: str, success: bool, message: str = "") -> dict:
        return {"type": MessageType.SETTING_ACK, "key": key, "success": success, "message": message}

    @staticmethod
    def make_error(code: str, message: str) -> dict:
        return {"type": MessageType.ERROR, "code": code, "message": message}

    @staticmethod
    def make_settings_response(settings: dict) -> dict:
        return {"type": MessageType.SETTINGS_RESPONSE, "settings": settings}

    @staticmethod
    def make_ping() -> dict:
        return {"type": MessageType.PING}

    @staticmethod
    def make_pong() -> dict:
        return {"type": MessageType.PONG}

    # --- 통합 대화 메시지 생성 ---

    @staticmethod
    def make_conversation_entry(
        entry: dict,
        echo_of_client_msg_id: Optional[str] = None,
    ) -> dict:
        """대화 항목 메시지 생성 (user/assistant 공통)

        Args:
            entry: 대화 항목 dict
                필수 키: id, role, source, text, timestamp
                선택 키: emotion (없으면 None)
            echo_of_client_msg_id: 사용자 echo 송신 시, 클라이언트가
                요청 페이로드에 동봉한 client_msg_id를 그대로 reflect.
                None이면 키 자체를 페이로드에 포함하지 않는다 (legacy 호환).

        Returns:
            conversation_entry 메시지 dict
        """
        msg = {
            "type": MessageType.CONVERSATION_ENTRY,
            "id": entry["id"],
            "role": entry["role"],
            "source": entry["source"],
            "text": entry["text"],
            "emotion": entry.get("emotion"),
            "timestamp": entry["timestamp"],
        }
        if echo_of_client_msg_id:
            msg["echo_of_client_msg_id"] = echo_of_client_msg_id
        return msg

    @staticmethod
    def make_conversation_entry_partial(
        id: str,
        role: str,
        source: str,
        text_chunk: str,
        is_final: bool,
        echo_of_client_msg_id: Optional[str] = None,
        emotion: Optional[str] = None,
        voice_settings: Optional[dict] = None,
        timestamp: Optional[int] = None,
    ) -> dict:
        """대화 항목 부분 메시지 (Phase 3 streaming).

        LLM astream 토큰 chunk를 모아 전송하는 경량 메시지. 동일 ``id``로
        여러 partial이 도착하며, 마지막 partial은 ``is_final=True`` + emotion/
        voice_settings 메타를 포함한다.

        클라이언트는 첫 partial 시 ChatMessage를 생성(serverMessageId=id), 후속
        partial은 같은 id로 텍스트 누적, final에서 isStreaming=false 전환.

        Args:
            id: 어시스턴트 ChatMessage 식별자 (ConversationStore final id를 그대로 사용)
            role: "assistant" 등 (현재는 assistant 만 사용)
            source: "text" | "voice" | "remote_voice" | "image" 등
            text_chunk: 이번 partial에서 새로 추가된 텍스트 조각
            is_final: 마지막 partial이면 True
            echo_of_client_msg_id: legacy 호환용 (현재 partial은 assistant 응답이라 보통 None)
            emotion: is_final=True일 때만 의미 있음
            voice_settings: is_final=True일 때만 의미 있음
            timestamp: 서버 epoch ms — None이면 키 미포함

        Returns:
            conversation_entry_partial 메시지 dict
        """
        msg: dict = {
            "type": MessageType.CONVERSATION_ENTRY_PARTIAL,
            "id": id,
            "role": role,
            "source": source,
            "text_chunk": text_chunk,
            "is_final": bool(is_final),
        }
        if echo_of_client_msg_id:
            msg["echo_of_client_msg_id"] = echo_of_client_msg_id
        if emotion is not None:
            msg["emotion"] = emotion
        if voice_settings is not None:
            msg["voice_settings"] = voice_settings
        if timestamp is not None:
            msg["timestamp"] = timestamp
        return msg

    @staticmethod
    def make_pipeline_status(phase: str, message: str) -> dict:
        """음성 파이프라인 상태 메시지 생성

        Args:
            phase: 파이프라인 단계 (stt_start, stt_done, llm_start,
                   llm_done, tts_start, tts_done, idle, error)
            message: 사람이 읽기 좋은 상태 설명

        Returns:
            pipeline_status 메시지 dict
        """
        return {
            "type": MessageType.PIPELINE_STATUS,
            "phase": phase,
            "message": message,
        }

    @staticmethod
    def make_conversation_history(entries: list[dict], total: int, has_more: bool) -> dict:
        """대화 이력 응답 메시지 생성

        Args:
            entries: 대화 항목 리스트
            total: 전체 대화 항목 수
            has_more: 추가 항목 존재 여부

        Returns:
            conversation_history 메시지 dict
        """
        return {
            "type": MessageType.CONVERSATION_HISTORY,
            "entries": entries,
            "total": total,
            "has_more": has_more,
        }

    # --- Wi-Fi 관련 메시지 생성 (신규 — MASTER-PLAN v1.0) ---

    @staticmethod
    def make_wifi_device_info(info: dict) -> dict:
        """RPi Wi-Fi + 디바이스 정보 메시지 생성

        Args:
            info: WifiManager.get_device_info() 반환값과 동일한 dict
                  필수 키: wifi_connected, ssid, ip, signal,
                            security, frequency, hostname, mac

        Returns:
            wifi_device_info 메시지 dict
        """
        return {
            "type": MessageType.WIFI_DEVICE_INFO,
            "wifi_connected": info.get("wifi_connected", False),
            "ssid": info.get("ssid", ""),
            "ip": info.get("ip", ""),
            "signal": info.get("signal", 0),
            "security": info.get("security", ""),
            "frequency": info.get("frequency", ""),
            "hostname": info.get("hostname", ""),
            "mac": info.get("mac", ""),
        }

    @staticmethod
    def make_wifi_scan_result(networks: list) -> dict:
        """Wi-Fi 스캔 결과 메시지 생성

        Args:
            networks: WifiManager.scan() 반환값과 동일한 list
                      각 항목: {ssid, signal, signal_bars, security,
                                frequency, connected}

        Returns:
            wifi_scan_result 메시지 dict
        """
        return {
            "type": MessageType.WIFI_SCAN_RESULT,
            "networks": networks,
        }

    @staticmethod
    def make_wifi_connect_ack(ssid: str, accepted: bool) -> dict:
        """Wi-Fi 연결 요청 수락 확인 메시지 생성

        Args:
            ssid: 연결 요청된 네트워크 SSID
            accepted: 요청 수락 여부 (False 예시: SSID 비어있음)

        Returns:
            wifi_connect_ack 메시지 dict
        """
        return {
            "type": MessageType.WIFI_CONNECT_ACK,
            "ssid": ssid,
            "accepted": accepted,
        }

    @staticmethod
    def make_wifi_status(ssid: str, phase: str, message: str, **extra) -> dict:
        """Wi-Fi 실시간 연결 진행 상황 메시지 생성

        Args:
            ssid: 대상 네트워크 SSID
            phase: 진행 단계 (scanning | connecting | authenticating |
                             obtaining_ip | testing_internet | connected |
                             failed | disconnected)
            message: 사람이 읽기 좋은 상태 설명
            **extra: phase별 추가 필드
                - connected 시: ip (str), internet (bool)
                - failed 시: error_code (str)

        Returns:
            wifi_status 메시지 dict
        """
        msg = {
            "type": MessageType.WIFI_STATUS,
            "ssid": ssid,
            "phase": phase,
            "message": message,
        }
        msg.update(extra)
        return msg

    # --- 메모리 관리 관련 메시지 생성 ---

    @staticmethod
    def make_memory_list_result(memories: list, total: int, has_more: bool) -> dict:
        """메모리 목록 결과 메시지 생성

        Args:
            memories: 메모리 항목 리스트
            total: 전체 메모리 수
            has_more: 추가 항목 존재 여부

        Returns:
            memory_list_result 메시지 dict
        """
        return {
            "type": MessageType.MEMORY_LIST_RESULT,
            "memories": memories,
            "total": total,
            "has_more": has_more,
        }

    @staticmethod
    def make_memory_delete_ack(memory_id: int, success: bool, message: str = "") -> dict:
        """메모리 삭제 확인 메시지 생성

        Args:
            memory_id: 삭제 대상 메모리 ID
            success: 삭제 성공 여부
            message: 추가 메시지

        Returns:
            memory_delete_ack 메시지 dict
        """
        return {
            "type": MessageType.MEMORY_DELETE_ACK,
            "memory_id": memory_id,
            "success": success,
            "message": message,
        }

    @staticmethod
    def make_memory_clear_ack(success: bool, deleted_count: int) -> dict:
        """메모리 전체 삭제 확인 메시지 생성

        Args:
            success: 삭제 성공 여부
            deleted_count: 삭제된 메모리 수

        Returns:
            memory_clear_ack 메시지 dict
        """
        return {
            "type": MessageType.MEMORY_CLEAR_ACK,
            "success": success,
            "deleted_count": deleted_count,
        }

    @staticmethod
    def make_memory_stats_result(total: int, by_category: dict, avg_importance: float) -> dict:
        """메모리 통계 결과 메시지 생성

        Args:
            total: 전체 메모리 수
            by_category: 카테고리별 메모리 수
            avg_importance: 평균 중요도

        Returns:
            memory_stats_result 메시지 dict
        """
        return {
            "type": MessageType.MEMORY_STATS_RESULT,
            "total": total,
            "by_category": by_category,
            "avg_importance": avg_importance,
        }

    @staticmethod
    def make_conversation_clear_ack(success: bool, deleted_count: int) -> dict:
        """대화 이력 전체 삭제 확인 메시지 생성

        Args:
            success: 삭제 성공 여부
            deleted_count: 삭제된 대화 항목 수

        Returns:
            conversation_clear_ack 메시지 dict
        """
        return {
            "type": MessageType.CONVERSATION_CLEAR_ACK,
            "success": success,
            "deleted_count": deleted_count,
        }

    @staticmethod
    def make_profile_result(profile: dict) -> dict:
        """사용자 프로필 결과 메시지 생성

        Args:
            profile: 사용자 프로필 dict

        Returns:
            profile_result 메시지 dict
        """
        return {
            "type": MessageType.PROFILE_RESULT,
            "profile": profile,
        }

    @staticmethod
    def make_profile_fact_delete_ack(fact: str, success: bool, message: str = "") -> dict:
        """프로필 팩트 삭제 확인 메시지 생성

        Args:
            fact: 삭제 대상 팩트 문자열
            success: 삭제 성공 여부
            message: 추가 메시지

        Returns:
            profile_fact_delete_ack 메시지 dict
        """
        return {
            "type": MessageType.PROFILE_FACT_DELETE_ACK,
            "fact": fact,
            "success": success,
            "message": message,
        }

    @staticmethod
    def make_audio_stream_ack(accepted: bool, reason: str = "") -> dict:
        """오디오 스트리밍 시작/종료 확인 메시지 생성"""
        msg = {"type": MessageType.AUDIO_STREAM_ACK, "accepted": accepted}
        if reason:
            msg["reason"] = reason
        return msg


# --- 비용 추적 메시지 타입 상수 (모듈 레벨 노출) ---
MSG_COST_SUMMARY_REQUEST = MessageType.COST_SUMMARY_REQUEST
MSG_COST_HISTORY_REQUEST = MessageType.COST_HISTORY_REQUEST
MSG_COST_CLEAR_REQUEST = MessageType.COST_CLEAR_REQUEST
MSG_COST_SUMMARY_RESPONSE = MessageType.COST_SUMMARY_RESPONSE
MSG_COST_HISTORY_RESPONSE = MessageType.COST_HISTORY_RESPONSE
MSG_COST_CLEAR_ACK = MessageType.COST_CLEAR_ACK


# --- 비용 추적 메시지 팩토리 (Android → RPi 요청 측) ---


def make_cost_summary_request() -> dict:
    """비용 요약 요청 메시지 생성 (Android → RPi)

    응답: cost_summary_response
    """
    return {"type": MSG_COST_SUMMARY_REQUEST}


def make_cost_history_request(page: int, page_size: int = 50) -> dict:
    """비용 이력 페이지 요청 메시지 생성 (Android → RPi)

    Args:
        page: 1-based 페이지 번호
        page_size: 페이지 당 항목 수 (기본 50)

    응답: cost_history_response
    """
    return {
        "type": MSG_COST_HISTORY_REQUEST,
        "page": page,
        "page_size": page_size,
    }


def make_cost_clear_request() -> dict:
    """비용 이력 전체 삭제 요청 메시지 생성 (Android → RPi)

    응답: cost_clear_ack
    """
    return {"type": MSG_COST_CLEAR_REQUEST}


# --- 비용 추적 메시지 팩토리 (RPi → Android 응답 측) ---


def make_cost_summary_response(summary: dict) -> dict:
    """비용 요약 응답 메시지 생성 (RPi → Android)

    Args:
        summary: CostTracker.get_summary() 반환값
                 (예: {"total_cost_usd": ..., "by_provider": {...}, ...})

    Returns:
        type 필드가 합성된 응답 dict
    """
    msg = {"type": MSG_COST_SUMMARY_RESPONSE}
    if isinstance(summary, dict):
        msg.update(summary)
    return msg


def make_cost_history_response(page: dict) -> dict:
    """비용 이력 페이지 응답 메시지 생성 (RPi → Android)

    Args:
        page: CostTracker.get_history(page, page_size) 반환값
              (예: {"items": [...], "page": N, "page_size": M, "total": K, ...})

    Returns:
        type 필드가 합성된 응답 dict
    """
    msg = {"type": MSG_COST_HISTORY_RESPONSE}
    if isinstance(page, dict):
        msg.update(page)
    return msg


def make_cost_clear_ack(success: bool, deleted_count: int) -> dict:
    """비용 이력 전체 삭제 확인 메시지 생성 (RPi → Android)

    Args:
        success: 삭제 성공 여부
        deleted_count: 삭제된 항목 수

    Returns:
        cost_clear_ack 메시지 dict
    """
    return {
        "type": MSG_COST_CLEAR_ACK,
        "success": success,
        "deleted_count": deleted_count,
    }
