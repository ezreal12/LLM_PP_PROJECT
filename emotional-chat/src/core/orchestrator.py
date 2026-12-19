"""대화 오케스트레이터 — 모든 모듈을 연결하는 핵심 통합 코드"""
import asyncio
import logging
import os
import sys
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Optional

from src.core.events import EventBus, Events
from src.core.app import AppState, AppStatus
from src.core.config import ConfigManager
from src.core.exit_codes import EXIT_BT_FAILURE
from src.core.circuit_breaker import CircuitBreaker
from src.memory.conversation_store import ConversationStore
from src.llm.engine import LLMEngine, is_vision_model
from src.llm.prompts import PromptBuilder
from src.memory.short_term import ShortTermMemory
from src.memory.long_term import LongTermMemory
from src.memory.user_profile import UserProfileManager
from src.memory.embedding import EmbeddingClient
from src.memory.memory_search import MemorySearchEngine
from src.memory.memory_extractor import MemoryExtractor
from src.character.character import CharacterManager
from src.character.persona import PersonaManager
from src.character.evolution import EvolutionEngine
from src.character.proactive import ProactiveEngine
from src.bluetooth.server import BluetoothServer, BluetoothStartError
from src.bluetooth.handler import MessageHandler
from src.bluetooth.protocol import MessageProtocol
from src.bluetooth.image_buffer import ImagePayload
from src.core.wifi_handlers import WifiHandlersMixin
from src.core.proactive_handlers import ProactiveHandlersMixin
from src.core.memory_handlers import MemoryHandlersMixin
from src.core.cost_handlers import CostHandlersMixin
from src.audio.remote_buffer import RemoteAudioBuffer
from src.audio.recorder import AudioRecorder
from src.audio.player import AudioPlayer
from src.audio.volume import set_system_volume
from src.speech.stt_whisper import WhisperSTT
from src.speech.tts_gemini import GeminiTTS
from src.billing import CostStore, CostTracker, PricingTable

logger = logging.getLogger(__name__)

_SENSITIVE_KEYS = {"openrouter_api_key", "openai_api_key", "gemini_api_key"}


@dataclass(frozen=True)
class TtsDecision:
    """TTS 재생 여부 의사결정 결과 — 단일 라인 로그용 사유 포함.

    speak: True=재생, False=차단
    reason: 한국어 사유 (로그/디버그용)

    TODO: 향후 `tts_enabled` 별도 설정(전역 음소거)을 도입할 경우
          이 클래스에 분기 추가. 현 정책(2026-04 사고 대응)에서는 필요 없음.
    """

    speak: bool
    reason: str


class ConversationOrchestrator(WifiHandlersMixin, ProactiveHandlersMixin, MemoryHandlersMixin, CostHandlersMixin):
    """모든 모듈을 연결하는 오케스트레이터"""

    _BT_MAX_RETRIES = 10     # 최대 재시도 횟수
    _BT_RETRY_INTERVAL = 10  # 재시도 간격 (초)

    def __init__(
        self,
        config: ConfigManager,
        event_bus: EventBus,
        app_state: AppState,
        data_dir: str,
        dashboard=None,
        stop_event: asyncio.Event | None = None,
        wifi_manager=None,
    ) -> None:
        self._config = config
        self._event_bus = event_bus
        self._app_state = app_state
        self._data_dir = data_dir
        self._dashboard = dashboard
        self._stop_event = stop_event

        # Wi-Fi Manager (선택적 주입 — None이면 Wi-Fi 기능 비활성)
        self._wifi_manager = wifi_manager

        settings = config.get_all_settings()
        config_dir = config._config_dir

        # === Wave 3 A4: 비용 추적 시스템 ===
        # CostStore는 ``aiosqlite`` 연결을 lazy-init 하므로 동기 생성 가능.
        # CostHandlersMixin은 self._cost_tracker 를 통해 BT 핸들러로 노출됨.
        try:
            self._cost_store = CostStore(os.path.join(data_dir, "cost_log.db"))
            self._pricing = PricingTable(config_dir)
            self._cost_tracker: Optional[CostTracker] = CostTracker(
                self._cost_store, self._pricing
            )
            logger.info("CostTracker 초기화 완료 (db=%s)", "cost_log.db")
        except Exception as e:
            # pricing.json 누락 등으로 실패해도 메인 흐름은 계속
            logger.warning("CostTracker 초기화 실패 — 비용 추적 비활성: %s", e)
            self._cost_store = None  # type: ignore[assignment]
            self._pricing = None  # type: ignore[assignment]
            self._cost_tracker = None
        # === 끝 ===

        # Memory
        self._short_mem = ShortTermMemory(config.get_section("conversation"))
        self._long_mem = LongTermMemory(os.path.join(data_dir, "memory.db"))
        self._conv_store = ConversationStore(
            db_path=os.path.join(data_dir, "conversations.db")
        )
        self._user_profile = UserProfileManager(config_dir)

        # Embedding & 하이브리드 검색
        self._embedding = EmbeddingClient(settings, cost_tracker=self._cost_tracker)
        self._memory_search = MemorySearchEngine(self._long_mem, self._embedding)

        # LLM
        self._llm = LLMEngine(settings, cost_tracker=self._cost_tracker)
        self._prompt_builder = PromptBuilder()
        self._llm_circuit = CircuitBreaker(
            name="llm", failure_threshold=5, recovery_timeout=60.0
        )

        # Memory Extractor (LangMem 대체)
        self._memory_extractor = MemoryExtractor(
            self._llm, self._embedding, self._long_mem
        )
        self._memory_extraction_interval = (
            config.get("conversation", "memory_extraction_interval") or 5
        )

        # 감정 이력 (최근 5개)
        self._emotion_history: deque[str] = deque(maxlen=5)

        # Character
        self._char_mgr = CharacterManager(config_dir)
        self._persona_mgr = PersonaManager(config_dir)
        self._evolution = EvolutionEngine(
            self._char_mgr, self._persona_mgr, self._llm
        )
        self._evolution_interval = (
            config.get("conversation", "evolution_interval") or 10
        )

        # Proactive
        self._proactive = ProactiveEngine(
            config.get_section("conversation"),
            on_trigger=self._on_proactive_trigger,
        )

        # Bluetooth (RFCOMM)
        self._msg_handler = self._setup_message_handler()
        # Wave 3 C2: 이미지 업로드 콜백 등록 (Android → RPi 멀티모달 입력)
        self._msg_handler.set_image_upload_callback(self._on_image)
        self._bt_server = BluetoothServer(
            bt_config=config.get_section("bluetooth"),
            on_message=self._msg_handler.handle,
            app_state=self._app_state,
            on_wifi_device_info=self._send_wifi_device_info,
        )

        # BT 재시도 태스크
        self._bt_retry_task: asyncio.Task | None = None

        # Audio / STT / TTS (API 키 없으면 None — graceful degradation)
        api_keys = config.get_section("api_keys")
        audio_config = config.get_section("audio")
        stt_config = config.get_section("stt")
        tts_config = config.get_section("tts")
        language = stt_config.get("language", "ko")

        self._recorder: Optional[AudioRecorder] = None
        self._stt: Optional[WhisperSTT] = None
        self._tts: Optional[GeminiTTS] = None
        self._player: Optional[AudioPlayer] = None
        self._voice_loop_task: Optional[asyncio.Task] = None

        # Remote audio (안드로이드 마이크 스트리밍)
        self._remote_audio_buffer: Optional[RemoteAudioBuffer] = None
        self._remote_audio_streaming = False
        self._remote_processing_lock = asyncio.Lock()  # BUG-C: 동시 LLM 호출 방지

        try:
            self._recorder = AudioRecorder(audio_config, stt_config)
            logger.info("AudioRecorder 초기화 완료")
        except Exception as e:
            logger.warning("AudioRecorder 초기화 실패 (마이크 없음?): %s", e)

        try:
            self._stt = WhisperSTT(api_keys, stt_config, cost_tracker=self._cost_tracker)
            logger.info("WhisperSTT 초기화 완료")
        except Exception as e:
            logger.warning("WhisperSTT 초기화 실패 (API 키 미설정?): %s", e)

        try:
            self._tts = GeminiTTS(
                api_keys, tts_config, language, cost_tracker=self._cost_tracker
            )
            logger.info("GeminiTTS 초기화 완료")
        except Exception as e:
            logger.warning("GeminiTTS 초기화 실패 (API 키 미설정?): %s", e)

        try:
            self._player = AudioPlayer(audio_config)
            logger.info("AudioPlayer 초기화 완료")
        except Exception as e:
            logger.warning("AudioPlayer 초기화 실패: %s", e)

        logger.info("오케스트레이터 초기화 완료")

    def _setup_message_handler(self) -> MessageHandler:
        """MessageHandler 생성 및 콜백 등록"""
        return MessageHandler(
            on_setting=self._on_setting,
            on_mic_control=self._on_mic_control,
            on_chat=self._on_chat,
            on_wifi_config=self._on_wifi_config,
            on_status_request=self._on_status_request,
            on_settings_request=self._on_settings_request,
            on_pong=self._on_pong,
            on_wifi_scan_request=self._on_wifi_scan_request,
            on_wifi_connect_request=self._on_wifi_connect_request,
            on_conversation_history_request=self._on_conversation_history_request,
            on_memory_list_request=self._on_memory_list_request,
            on_memory_delete_request=self._on_memory_delete_request,
            on_memory_clear_request=self._on_memory_clear_request,
            on_memory_stats_request=self._on_memory_stats_request,
            on_conversation_clear_request=self._on_conversation_clear_request,
            on_profile_request=self._on_profile_request,
            on_profile_fact_delete_request=self._on_profile_fact_delete_request,
            on_audio_stream_start=self._on_audio_stream_start,
            on_audio_chunk=self._on_audio_chunk,
            on_audio_stream_stop=self._on_audio_stream_stop,
            on_cost_summary_request=self._on_cost_summary_request,
            on_cost_history_request=self._on_cost_history_request,
            on_cost_clear_request=self._on_cost_clear_request,
            on_reset_pairing_request=self._on_reset_pairing_request,
        )

    async def start(self) -> None:
        """모든 서비스 시작 (BT 실패 시에도 다른 서비스 계속 시작)"""
        bt_started = await self._try_start_bluetooth()

        self._proactive.enabled = self._config.get("conversation", "proactive_talk_enabled") or False
        await self._proactive.start()
        logger.info("선제 대화 엔진 시작")

        self._event_bus.subscribe(Events.BT_CONNECTED, self._on_bt_event_connected)
        self._event_bus.subscribe(Events.BT_DISCONNECTED, self._on_bt_event_disconnected)

        if bt_started:
            if self._dashboard:
                self._dashboard.update_bt_state("waiting")
            logger.info("RFCOMM 서버 시작 (Profile1 패턴)")
            logger.info("서비스 준비 완료 - 블루투스 연결을 기다립니다...")
        else:
            self._bt_retry_task = asyncio.create_task(self._bt_retry_loop())
            logger.warning("블루투스 없이 서비스 시작 - 백그라운드 재시도 중...")

        # 5. ALSA 시스템 볼륨 적용
        system_volume = self._config.get("audio", "volume") or 80
        set_system_volume(system_volume)
        logger.info("시스템 볼륨 적용: %d%%", system_volume)

        # 6. config에서 마이크 상태 복원 — 자동 voice_loop 시작
        mic_enabled = self._config.get("audio", "mic_enabled") or False
        if mic_enabled:
            logger.info("=== config에서 마이크 ON 상태 복원 — voice_loop 자동 시작 ===")
            await self._app_state.set_mic(True)
            await self._ensure_voice_loop_running()
        else:
            logger.info("config 마이크 상태: OFF — voice_loop 시작하지 않음")

    async def stop(self) -> None:
        """모든 서비스 중지"""
        if self._bt_retry_task:
            self._bt_retry_task.cancel()
            try:
                await self._bt_retry_task
            except asyncio.CancelledError:
                pass
            self._bt_retry_task = None

        # Voice loop 취소
        await self._ensure_voice_loop_stopped()

        await self._proactive.stop()
        await self._bt_server.stop()
        self._long_mem.close()
        if hasattr(self, '_conv_store'):
            self._conv_store.close()
        logger.info("오케스트레이터 종료")

    # === BT Graceful Degradation ===

    async def _try_start_bluetooth(self) -> bool:
        """BluetoothServer 시작 시도. 성공 여부 반환."""
        try:
            await self._bt_server.start()
            return True
        except BluetoothStartError as e:
            logger.error("블루투스 서버 시작 실패: %s", e)
            for issue in e.issues:
                logger.error("  - %s", issue)
            if self._dashboard:
                self._dashboard.update_bt_state("error", str(e))
            return False
        except Exception as e:
            logger.error("블루투스 서버 시작 중 예기치 않은 오류: %s", e)
            if self._dashboard:
                self._dashboard.update_bt_state("error", str(e))
            return False

    async def _bt_retry_loop(self) -> None:
        """BT 서버 시작 실패 시 주기적 재시도 (최대 10회, 10초 간격)"""
        for attempt in range(1, self._BT_MAX_RETRIES + 1):
            logger.info(
                "블루투스 재시도 %d/%d회 예정 (%d초 후)",
                attempt, self._BT_MAX_RETRIES, self._BT_RETRY_INTERVAL,
            )
            if self._dashboard:
                self._dashboard.update_bt_state(
                    "retrying",
                    f"{self._BT_RETRY_INTERVAL}초 후 재시도 ({attempt}/{self._BT_MAX_RETRIES})",
                )
            await asyncio.sleep(self._BT_RETRY_INTERVAL)

            if await self._try_start_bluetooth():
                logger.info("블루투스 재시도 성공 (시도 %d회)", attempt)
                if self._dashboard:
                    self._dashboard.update_bt_state("waiting")
                return

        self._on_bt_fatal_failure()

    def _on_bt_fatal_failure(self) -> None:
        """BT 10회 재시도 실패 — 가이드 출력 후 종료 트리거"""
        guide = (
            "\n=== 블루투스 시작 실패 (10회 재시도 후 종료) ===\n"
            "root 권한이 필요합니다: sudo python3 main.py\n"
            "또는: bash tools/start.sh / sudo bash tools/install_bluetooth.sh\n"
        )
        logger.error(guide)
        print(guide, flush=True)
        if self._dashboard:
            self._dashboard.update_bt_state("error", "10회 재시도 실패 - 종료 예정")
        sys.exit(EXIT_BT_FAILURE)

    # === 텍스트 채팅 핸들러 ===

    async def _on_chat(self, text: str, client_msg_id: Optional[str] = None) -> None:
        """텍스트 채팅 — _process_message에 위임.

        Args:
            text: 사용자 입력 텍스트
            client_msg_id: 클라이언트가 보낸 UUID. user echo conversation_entry에
                echo_of_client_msg_id로 reflect되어 클라 dedupe에 사용된다.
                None이면 echo 페이로드에 키가 포함되지 않는다 (legacy 호환).
        """
        await self._process_message(text, source="text", client_msg_id=client_msg_id)

    # === 이미지 업로드 핸들러 (Wave 3 C2) ===

    async def _on_image(self, payload: ImagePayload) -> None:
        """안드로이드에서 업로드된 이미지 처리.

        BT MessageHandler가 IMAGE_STREAM_STOP 시점에 ImageBuffer.assemble()을
        호출하고 ImagePayload를 만들어 이 콜백을 1회 호출한다.

        흐름:
          1) 비전 가드: 현재 LLM이 이미지 미지원이면 BT 에러 송신 후 종료
          2) data URL 변환 (data:<mime>;base64,<b64>)
          3) _process_message에 image_data_urls 전달 — 텍스트 처리 흐름 재사용
        """
        logger.info(
            "이미지 수신: %d bytes, %dx%d, mime=%s, text='%s'",
            len(payload.bytes_), payload.width, payload.height,
            payload.mime, payload.text[:30],
        )

        # 1) 비전 지원 가드 — 안드 클라이언트가 모델 옵션을 잘못 본 경우 보호
        model_id = self._llm.model_id
        if not is_vision_model(model_id):
            logger.warning("비전 미지원 모델 (%s) — 이미지 무시", model_id)
            await self._bt_server.send(
                MessageProtocol.make_error(
                    "VISION_NOT_SUPPORTED",
                    "현재 LLM 모델은 이미지를 지원하지 않습니다. 설정에서 GPT 모델로 변경하세요.",
                )
            )
            return

        # 2) data URL 변환
        import base64
        b64 = base64.b64encode(payload.bytes_).decode("ascii")
        data_url = f"data:{payload.mime};base64,{b64}"

        # 3) 텍스트 처리 흐름 재사용. 텍스트가 비어 있으면 기본 프롬프트.
        #    히스토리/스토어에는 텍스트만 저장됨 (§B-10 — 이미지 누적 방지).
        prompt_text = payload.text.strip() if payload.text else ""
        if not prompt_text:
            prompt_text = "이 이미지를 봐줘."
        await self._process_message(
            text=prompt_text,
            source="image",
            image_data_urls=[data_url],
        )

    async def _process_message(
        self,
        text: str,
        source: str,
        image_data_urls: list[str] | None = None,
        client_msg_id: Optional[str] = None,
    ) -> None:
        """통합 메시지 처리 (음성/텍스트 공통). 선제 대화는 _process_proactive_message 사용.

        Args:
            text: 입력 텍스트
            source: "voice" | "text" | "remote_voice" | "image"
            image_data_urls: 멀티모달 이미지 data URL 리스트 (Wave 3 C2 추가).
                None/빈 리스트면 텍스트 전용 — 기존 동작과 완전히 동일.
                값이 있으면 이번 1턴만 LLM에 전달되고 ConversationStore/단기
                기억에는 텍스트만 저장하여 이미지가 누적되지 않는다 (§B-10).
        """
        logger.info("메시지 수신 (source=%s): %s", source, text[:50])
        try:
            await self._app_state.set_status(AppStatus.THINKING)
            if self._dashboard:
                self._dashboard.update_status(status="thinking")

            # 1. ConversationStore에 user 저장
            if source != "proactive":
                user_entry = self._conv_store.add("user", source, text)
                logger.info("ConversationStore 저장: user_entry id=%s", user_entry["id"])
                # client_msg_id가 있으면 echo conversation_entry에 reflect하여
                # 클라이언트가 자기 ChatMessage와 매칭(dedupe)할 수 있도록 한다.
                # ConversationStore 스키마는 변경하지 않으며, 1회성 echo 페이로드에만 동봉한다.
                logger.info(
                    "[orchestrator] client_msg_id=%s received → echo_of_client_msg_id=%s sent",
                    client_msg_id, client_msg_id,
                )
                await self._bt_server.send(
                    MessageProtocol.make_conversation_entry(
                        user_entry,
                        echo_of_client_msg_id=client_msg_id,
                    )
                )

            # 2. 단기 기억에 사용자 메시지 추가
            self._short_mem.add_user_message(text, source=source)
            logger.debug("단기 기억 추가: role=user, source=%s", source)
            if self._dashboard:
                self._dashboard.add_conversation("user", text)

            # 3. 장기 기억에서 관련 기억 검색 (하이브리드)
            memories = await self._memory_search.search(text, limit=5)
            logger.debug("장기 기억 검색: %d건", len(memories))

            # 4. 시스템 프롬프트 조합 (감정 이력 포함)
            system_prompt = self._prompt_builder.build_system_prompt(
                character=self._char_mgr.to_dict(),
                persona=self._persona_mgr.to_dict(),
                user_profile=self._user_profile.get_profile(),
                memories=memories,
                emotion_history=list(self._emotion_history),
            )

            logger.debug("시스템 프롬프트 빌드 완료 (%d자)", len(system_prompt))

            # 5. LLM 호출 (서킷 브레이커 적용)
            if not self._llm_circuit.can_execute():
                logger.warning("LLM 서킷 OPEN — 요청 차단 (source=%s)", source)
                error_msg = "AI 서비스가 일시적으로 비활성화되었습니다. 잠시 후 다시 시도해주세요."
                await self._bt_server.send(
                    MessageProtocol.make_chat_response(error_msg, "neutral")
                )
                return

            logger.info(
                "LLM 호출 시작 (source=%s, text='%s', images=%d)",
                source, text[:50],
                len(image_data_urls) if image_data_urls else 0,
            )
            streaming_enabled = os.environ.get("STREAMING_ENABLED", "false").lower() in ("true", "1", "yes")
            try:
                if streaming_enabled:
                    response = await self._stream_llm_and_send(
                        user_text=text,
                        source=source,
                        system_prompt=system_prompt,
                        image_data_urls=image_data_urls,
                    )
                else:
                    response = await self._llm.chat(
                        user_message=text,
                        system_prompt=system_prompt,
                        history=self._short_mem.get_history()[:-1],
                        image_data_urls=image_data_urls,
                    )
                self._llm_circuit.record_success()
            except Exception as e:
                self._llm_circuit.record_failure()
                logger.warning("LLM 서킷 실패 기록")
                raise

            logger.info("LLM 응답 수신: emotion=%s, text='%s'", response.emotion, response.text[:50])

            # 6. ConversationStore에 assistant 저장 (final 시점 1회)
            assistant_entry = self._conv_store.add(
                "assistant", source, response.text, emotion=response.emotion
            )
            logger.info("ConversationStore 저장: assistant_entry id=%s, emotion=%s", assistant_entry["id"], assistant_entry.get("emotion"))

            # 7. 단기 기억에 어시스턴트 응답 추가
            self._short_mem.add_assistant_message(response.text)
            logger.debug("단기 기억 추가: role=assistant, turn=%d", self._short_mem.turn_count)

            # 8. 앱에 assistant entry 전송
            #    streaming 모드에서는 partial(is_final=True)이 이미 클라에 도착했고
            #    클라 ChatMessage.serverMessageId 가 partial id로 채워져 있으므로,
            #    동일 텍스트의 conversation_entry 를 또 보내면 새 메시지로 중복 추가됨.
            #    → streaming 모드에서는 conversation_entry 송신을 생략한다 (단,
            #      클라가 partial 미지원으로 fallback할 가능성을 위해 환경변수로 강제 가능).
            if not streaming_enabled:
                await self._bt_server.send(
                    MessageProtocol.make_conversation_entry(assistant_entry)
                )
            else:
                logger.info("[stream] skip final conversation_entry send (partial is_final already sent)")
            if self._dashboard:
                self._dashboard.add_conversation(
                    "assistant", response.text, response.emotion
                )

            # 9. 이벤트 발행
            await self._event_bus.emit(
                Events.AI_RESPONSE,
                {"text": response.text, "emotion": response.emotion},
            )

            # 10. TTS — source별 명시 정책 (Wave 2 / Task W2)
            #     voice/text/remote_voice = 사용자 의도 명시 → 항상 재생
            #     proactive               = 자발 발화 → mic_enabled 의존
            #     tts/player None 또는 알 수 없는 source → 차단
            decision = self._decide_tts(source)
            logger.info(
                "[tts-decision] speak=%s reason=%s (source=%s tts=%s player=%s mic_enabled=%s)",
                decision.speak, decision.reason, source,
                self._tts is not None, self._player is not None,
                self._app_state.mic_enabled,
            )
            should_speak = decision.speak
            if not should_speak:
                logger.info(
                    "[audio-pipeline] TTS skip → AudioPlayer not invoked. reason=%s",
                    decision.reason,
                )
            if should_speak:
                try:
                    await self._app_state.set_status(AppStatus.SPEAKING)
                    if source == "voice":
                        await self._bt_server.send(
                            MessageProtocol.make_pipeline_status("speaking", "음성 응답 재생 중")
                        )
                    await self._event_bus.emit(
                        Events.TTS_START,
                        {"text": response.text, "emotion": response.emotion},
                    )
                    logger.info("TTS 합성 시작...")
                    audio_bytes = await self._tts.synthesize(
                        response.text, response.emotion, response.voice_settings
                    )
                    logger.info("TTS 합성 완료: %d bytes", len(audio_bytes) if audio_bytes else 0)
                    if audio_bytes:
                        logger.info("오디오 재생 시작...")
                        await self._player.play_wav_async(audio_bytes)
                        logger.info("오디오 재생 완료")
                    await self._event_bus.emit(Events.TTS_DONE)
                except Exception as e:
                    logger.error("TTS 재생 오류 (source=%s): %s", source, e)

            # 11. 후처리 — 감정 이력, 진화, 기억 추출, overflow 이관
            self._emotion_history.append(response.user_emotion)

            turn = self._short_mem.turn_count
            logger.debug("후처리: turn=%d, 진화=%s, 기억추출=%s", turn, turn > 0 and turn % self._evolution_interval == 0, turn > 0 and turn % self._memory_extraction_interval == 0)
            if turn > 0 and turn % self._evolution_interval == 0:
                asyncio.create_task(self._run_evolution())

            self._proactive.record_activity()

            if turn > 0 and turn % self._memory_extraction_interval == 0:
                asyncio.create_task(self._run_memory_extraction())

            overflow = self._short_mem.get_overflow_messages()
            if overflow:
                asyncio.create_task(self._run_overflow_migration(overflow))

            logger.info(
                "메시지 처리 완료 (source=%s): [%s] %s",
                source, response.emotion, response.text[:50],
            )

        except Exception as e:
            logger.error("_process_message failed (source=%s): %s", source, e, exc_info=True)
            error_code = "VOICE_CHAT_FAILED" if source == "voice" else "CHAT_FAILED"
            await self._bt_server.send(MessageProtocol.make_error(error_code, str(e)))
        finally:
            if self._app_state.status != AppStatus.LISTENING:
                await self._app_state.set_status(AppStatus.IDLE)
            if self._dashboard:
                self._dashboard.update_status(
                    status="idle", turn_count=self._short_mem.turn_count,
                )

    # === 설정 핸들러 ===

    async def _on_setting(self, key: str, value) -> None:
        """설정 변경 처리"""
        success = self._config.apply_bt_setting(key, value)
        await self._bt_server.send(MessageProtocol.make_setting_ack(key, success))
        if success:
            log_value = "***" if key in _SENSITIVE_KEYS else value
            logger.info("설정 변경: %s = %s", key, log_value)
            self._apply_live_setting(key, value)
            if self._dashboard:
                self._dashboard.update_setting(key, value)

    async def _ensure_voice_loop_running(self) -> None:
        """voice_loop이 실행 중이지 않으면 시작. 중복 방지."""
        if not self._recorder or not self._stt:
            logger.warning(
                "음성 파이프라인 미준비 — voice_loop 시작 불가 "
                "(recorder=%s, stt=%s)",
                self._recorder is not None, self._stt is not None,
            )
            return
        if self._voice_loop_task and not self._voice_loop_task.done():
            logger.info("voice_loop 이미 실행 중 — 시작 건너뜀")
            return
        self._voice_loop_task = asyncio.create_task(self._voice_loop())
        logger.info("voice_loop 시작됨 (task=%s)", id(self._voice_loop_task))

    async def _ensure_voice_loop_stopped(self) -> None:
        """voice_loop이 실행 중이면 깔끔하게 중단."""
        if self._voice_loop_task and not self._voice_loop_task.done():
            logger.info("voice_loop 중단 요청 (task=%s)", id(self._voice_loop_task))
            self._voice_loop_task.cancel()
            try:
                await self._voice_loop_task
            except asyncio.CancelledError:
                pass
            logger.info("voice_loop 중단 완료")
        self._voice_loop_task = None
        if self._recorder:
            self._recorder.stop()

    async def _on_mic_control(self, enabled: bool) -> None:
        """마이크 제어 — 음성 파이프라인 시작/중지 + 설정 영속 저장"""
        logger.info("=== 마이크 제어 요청: %s → %s ===",
                    "ON" if self._app_state.mic_enabled else "OFF",
                    "ON" if enabled else "OFF")

        # 1. config.json에 영속 저장
        self._config.update_setting("audio", "mic_enabled", enabled)
        logger.info("마이크 설정 저장: mic_enabled=%s", enabled)

        # 2. AppState 업데이트
        await self._app_state.set_mic(enabled)

        # 3. voice_loop 시작/중지
        if enabled:
            await self._ensure_voice_loop_running()
        else:
            await self._ensure_voice_loop_stopped()
            # BUG-1: voice_loop 취소 후에도 AppState._status가 LISTENING/THINKING 등
            # 으로 남아있을 수 있어 Android UI가 "듣는 중" 배너를 계속 표시하는 문제.
            # 마이크 OFF 시 명시적으로 IDLE 리셋.
            await self._app_state.set_status(AppStatus.IDLE)

        # 4. BT Status 전송 (앱 UI 동기화)
        status = self._app_state.to_status_dict()
        await self._bt_server.send(status)

    async def _on_audio_stream_start(self, sample_rate: int, channels: int, encoding: str) -> None:
        """안드로이드 오디오 스트리밍 시작"""
        logger.info("=== 원격 오디오 스트리밍 시작 요청: sr=%d, ch=%d, enc=%s ===",
                    sample_rate, channels, encoding)

        if self._remote_audio_streaming:
            logger.warning("이미 원격 오디오 스트리밍 중 — 거부")
            await self._bt_server.send(
                MessageProtocol.make_audio_stream_ack(False, "이미 스트리밍 중")
            )
            return

        # 로컬 voice_loop이 실행 중이면 중지
        if self._voice_loop_task and not self._voice_loop_task.done():
            logger.info("로컬 voice_loop 중지 (원격 오디오 스트리밍으로 전환)")
            await self._ensure_voice_loop_stopped()

        # 버퍼 생성
        max_sec = self._config.get("stt", "max_recording_seconds") or 30
        self._remote_audio_buffer = RemoteAudioBuffer(
            sample_rate=sample_rate,
            channels=channels,
            max_duration_sec=max_sec,
        )
        self._remote_audio_streaming = True

        await self._bt_server.send(MessageProtocol.make_audio_stream_ack(True))
        logger.info("원격 오디오 스트리밍 시작 승인")

    async def _on_audio_chunk(self, data: str, seq: int) -> None:
        """안드로이드에서 수신한 오디오 청크 처리"""
        if not self._remote_audio_streaming or self._remote_audio_buffer is None:
            logger.warning("스트리밍 세션 없이 audio_chunk 수신 — 무시 (seq=%d)", seq)
            return

        ok = self._remote_audio_buffer.add_chunk_base64(data)
        if not ok:
            logger.warning("오디오 청크 추가 실패 (seq=%d)", seq)

    async def _on_audio_stream_stop(self) -> None:
        """안드로이드 오디오 스트리밍 종료

        BUG-C 수정: 플래그를 즉시 False로 리셋하여 recv_loop 블로킹 제거.
        처리는 _process_remote_audio 태스크로 위임한다.
        """
        logger.info("=== 원격 오디오 스트리밍 종료 ===")

        if not self._remote_audio_streaming or self._remote_audio_buffer is None:
            logger.warning("스트리밍 세션 없이 audio_stream_stop 수신 — 무시")
            return

        # BUG-C 수정: 즉시 플래그 리셋 + 버퍼 스냅샷 (recv_loop 즉시 복귀)
        self._remote_audio_streaming = False
        buffer_snapshot = self._remote_audio_buffer
        self._remote_audio_buffer = None
        logger.info("원격 오디오 스트리밍 플래그 즉시 리셋 완료")

        asyncio.ensure_future(self._process_remote_audio(buffer_snapshot))

    async def _process_remote_audio(self, buffer: "RemoteAudioBuffer") -> None:
        """스냅샷 버퍼를 STT → LLM → TTS로 처리.

        Lock으로 동시 LLM 호출을 직렬화한다.
        BUG-B 수정: RMS 사전 필터로 TTS 에코 차단.
        """
        try:
            metrics = buffer.get_metrics()
            logger.info(
                "원격 오디오 메트릭: duration=%.1fms, rms=%.1f, peak=%d, chunks=%d",
                metrics["duration_ms"], metrics["rms"], metrics["peak"],
                metrics["chunk_count"],
            )

            if metrics["duration_ms"] < 500:
                logger.info("원격 오디오 너무 짧음 (%.1fms) — STT 건너뜀", metrics["duration_ms"])
                return

            # BUG-B 수정: RMS 사전 필터 — TTS 에코(320~1118) 차단
            min_rms = self._config.get("stt", "min_rms_energy") or 1200
            if metrics["rms"] < min_rms:
                logger.info(
                    "원격 오디오 RMS 부족 (%.1f < %d) — TTS 에코로 판단, STT 건너뜀",
                    metrics["rms"], min_rms,
                )
                return

            wav_bytes = buffer.to_wav_bytes()
            if wav_bytes is None:
                logger.warning("WAV 변환 실패 — 빈 버퍼")
                return

            if not self._stt:
                logger.warning("STT 미준비 — 원격 오디오 처리 불가")
                return

            audio_metrics = {
                "rms": metrics["rms"],
                "peak": metrics["peak"],
                "duration_ms": metrics["duration_ms"],
            }

            async with self._remote_processing_lock:
                await self._bt_server.send(
                    MessageProtocol.make_pipeline_status("stt_start", "음성 인식 중 (원격)")
                )
                text = await self._stt.transcribe(wav_bytes, audio_metrics)

                if text:
                    logger.info("원격 STT 결과: '%s'", text[:50])
                    await self._bt_server.send(
                        MessageProtocol.make_pipeline_status("stt_done", f"인식 완료: {text[:30]}")
                    )
                    await self._process_message(text, source="remote_voice")
                else:
                    logger.info("원격 STT — 텍스트 없음 (무음 또는 인식 실패)")
                    await self._bt_server.send(
                        MessageProtocol.make_pipeline_status("idle", "음성 인식 결과 없음")
                    )

        except Exception as e:
            logger.error("원격 오디오 STT 처리 오류: %s", e, exc_info=True)
            try:
                await self._bt_server.send(
                    MessageProtocol.make_error("REMOTE_VOICE_FAILED", str(e))
                )
            except Exception:
                pass
        finally:
            buffer.clear()

    def _decide_tts(self, source: str) -> TtsDecision:
        """TTS 재생 여부를 source별 명시 정책으로 결정.

        Wave 2 / Task W2 정책 매트릭스:
          | source        | TTS              | 사유                          |
          |---------------|------------------|-------------------------------|
          | voice         | 항상             | 로컬 마이크 발화에 대한 응답   |
          | text          | 항상             | 앱 텍스트 채팅 사용자 시작     |
          | remote_voice  | 항상             | 앱→서버 BT 음성 사용자 시작    |
          | proactive     | mic_enabled 의존 | 자발 발화 (조용 모드 존중)     |
          | unknown       | 차단             | 안전 기본값                   |
          | tts/player None | 차단           | 모듈 미초기화                 |

        주의: 2026-04-28 사고 (logs/app.log 20:45:50, 20:50:29) — 기존
              `(source == "voice" or mic_enabled)` 조건은 mic_enabled=False일 때
              text/remote_voice 응답 음성을 차단했음. 본 메서드가 그 회귀를 봉쇄.
        """
        if self._tts is None:
            return TtsDecision(False, "차단: tts=None (TTS 모듈 미초기화)")
        if self._player is None:
            return TtsDecision(False, "차단: player=None (AudioPlayer 미초기화)")
        if source in ("voice", "text", "remote_voice"):
            return TtsDecision(True, f"허용: source={source} (사용자 의도 명시)")
        if source == "proactive":
            if self._app_state.mic_enabled:
                return TtsDecision(
                    True, "허용: source=proactive + mic_enabled=True"
                )
            return TtsDecision(
                False,
                "차단: source=proactive + mic_enabled=False (자발발화 음소거)",
            )
        return TtsDecision(False, f"차단: 알 수 없는 source={source!r}")

    async def _voice_loop(self) -> None:
        """음성 파이프라인 무한 루프 (마이크 ON 동안).

        BT 연결 여부와 무관하게 동작한다.
        BT 미연결 시 send()가 조용히 스킵되지만 녹음→STT→LLM→TTS는 계속 진행.
        """
        logger.info(
            "[voice-loop] 시작 (bt_connected=%s, mic_enabled=%s, recorder=%s, stt=%s, tts=%s, player=%s)",
            self._app_state.bt_connected,
            self._app_state.mic_enabled,
            self._recorder is not None,
            self._stt is not None,
            self._tts is not None,
            self._player is not None,
        )
        _iter_count = 0
        _exit_reason = "stop"
        try:
            while self._app_state.mic_enabled:
                _iter_count += 1
                logger.debug(
                    "[voice-loop] iter#%d state=%s mic_enabled=%s",
                    _iter_count,
                    self._app_state.status,
                    self._app_state.mic_enabled,
                )
                await self._app_state.set_status(AppStatus.LISTENING)
                await self._bt_server.send(
                    MessageProtocol.make_pipeline_status("listening", "음성 감지 대기 중")
                )

                logger.info("voice_loop: 녹음 대기 시작...")
                wav_bytes = await self._recorder.record_until_silence()
                if wav_bytes is None:
                    logger.info("voice_loop: 녹음 결과 — None (발화 미감지)")
                    continue
                logger.info("voice_loop: 녹음 결과 — 성공 (%d bytes)", len(wav_bytes))

                # 2. RMS 에너지 사전 필터 (STT API 호출 절약)
                audio_metrics = getattr(self._recorder, "_last_metrics", None)
                min_rms = self._config.get("stt", "min_rms_energy") or 300
                min_duration = self._config.get("stt", "min_audio_duration_ms") or 500

                if audio_metrics:
                    vad_ratio = audio_metrics.get("vad_ratio", 0.0)
                    logger.info("voice_loop: audio_metrics — rms=%.1f, peak=%d, duration=%.1fms, vad_ratio=%.1f%%", audio_metrics["rms"], audio_metrics["peak"], audio_metrics["duration_ms"], vad_ratio)
                    if audio_metrics["rms"] < min_rms:
                        logger.info(
                            "voice_loop: RMS 에너지 부족 — STT 스킵 "
                            "(rms=%.1f < %d, peak=%d, duration=%.1fms)",
                            audio_metrics["rms"], min_rms,
                            audio_metrics["peak"], audio_metrics["duration_ms"],
                        )
                        continue
                    if audio_metrics["duration_ms"] < min_duration:
                        logger.info(
                            "voice_loop: 녹음 시간 부족 — STT 스킵 (%.1fms < %dms)",
                            audio_metrics["duration_ms"], min_duration,
                        )
                        continue

                # 3. Transcribing
                await self._bt_server.send(
                    MessageProtocol.make_pipeline_status("transcribing", "음성 인식 중")
                )
                text = await self._stt.transcribe(wav_bytes, audio_metrics=audio_metrics)
                if not text:
                    logger.info("voice_loop: STT 결과 없음 (필터링됨 또는 인식 실패)")
                    continue

                logger.info("voice_loop: STT 성공 — '%s'", text[:80])

                # 4-1. 알림음 재생 (STT 성공 알림)
                if self._player:
                    chime_vol = self._config.get("audio", "chime_volume") or 0.2
                    await self._player.play_chime(volume=chime_vol)

                # 4. Thinking + 처리
                await self._bt_server.send(
                    MessageProtocol.make_pipeline_status("thinking", "응답 생성 중")
                )
                await self._process_message(text, source="voice")

            # while 루프가 mic_enabled=False로 탈출한 경우
            _exit_reason = "mic_disabled"
        except asyncio.CancelledError:
            _exit_reason = "cancelled"
            logger.info("[voice-loop] 정상 취소됨 (iter=%d)", _iter_count)
            raise
        except Exception as e:
            _exit_reason = f"exception: {type(e).__name__}"
            logger.error(
                "[voice-loop] 예외 종료 (iter=%d): %s",
                _iter_count, e, exc_info=True,
            )
        finally:
            logger.info(
                "[voice-loop] 종료 reason=%s (iter=%d)",
                _exit_reason, _iter_count,
            )
            await self._bt_server.send(
                MessageProtocol.make_pipeline_status("idle", "대기 중")
            )

    async def _on_wifi_config(self, ssid: str, password: str) -> None:
        """Wi-Fi 설정 (wifi_config 타입 메시지 처리)"""
        self._config.apply_bt_setting("wifi_ssid", ssid)
        self._config.apply_bt_setting("wifi_password", password)
        await self._bt_server.send(MessageProtocol.make_setting_ack("wifi_config", True))
        logger.info("Wi-Fi 설정 저장: %s", ssid)

    async def _on_status_request(self) -> None:
        """현재 상태 전송"""
        await self._bt_server.send(self._app_state.to_status_dict())

    async def _on_settings_request(self) -> None:
        """전체 설정 전송"""
        settings = self._config.get_settings_for_bt()
        await self._bt_server.send(MessageProtocol.make_settings_response(settings))

    def _apply_live_setting(self, key: str, value) -> None:
        """설정 변경을 실행 중인 모듈에 즉시 반영"""
        if key == "llm_model":
            self._llm.update_model(str(value))
        elif key in ("llm_temperature", "llm_max_tokens"):
            if key == "llm_temperature":
                self._llm._temperature = float(value)
            else:
                self._llm._max_tokens = int(value)
            self._llm._llm = self._llm._create_llm()
        elif key == "character_name":
            self._char_mgr._data["name"] = str(value)
            self._char_mgr.save()
        elif key == "silence_timeout":
            self._proactive._timeout = int(value)
        elif key == "proactive_talk_enabled":
            enabled = value if isinstance(value, bool) else str(value).lower() in ("true", "1")
            self._proactive.enabled = enabled
        elif key == "proactive_talk_min_delay":
            self._proactive._min_delay = int(value)
        elif key == "proactive_talk_max_delay":
            self._proactive._max_delay = int(value)
        elif key == "context_window_size":
            self._short_mem._max_size = int(value)
        elif key == "evolution_interval":
            self._evolution_interval = int(value)
        elif key == "memory_extraction_interval":
            self._memory_extraction_interval = int(value)
        elif key == "openrouter_api_key":
            self._llm.update_api_key(str(value))
        elif key == "user_nickname":
            self._user_profile.update_nickname(str(value))
        elif key == "volume":
            vol = max(0, min(100, int(value)))
            set_system_volume(vol)
        elif key == "chime_volume":
            pass  # 다음 알림 시 config에서 읽으므로 실시간 반영 불필요
        elif key == "mic_enabled":
            enabled = value if isinstance(value, bool) else str(value).lower() in ("true", "1")
            asyncio.create_task(self._on_mic_control(enabled))

    async def _on_pong(self) -> None:
        """Heartbeat pong 수신 처리"""
        await self._bt_server.on_pong_received()

    async def _on_reset_pairing_request(self) -> None:
        """페어링 리셋 요청 — 서버에 위임 (BlueZ Adapter1.RemoveDevice + ACK).

        안드로이드 앱의 "페어링 초기화" 버튼이 누르면 호출된다. 비대칭 페어링
        (한쪽만 키 삭제) 비상 회복용. 서버는 ACK 송신 → 300ms 대기 → 자기 BD_ADDR
        페어링 정보를 BlueZ에서 RemoveDevice. 다른 BD_ADDR 페어링은 보존.
        """
        logger.info("[orchestrator] reset_pairing_request 수신 — 서버에 위임")
        if self._bt_server:
            await self._bt_server.remove_pairing()
        else:
            logger.warning("[orchestrator] BT 서버 미초기화 — reset_pairing 무시")

    async def _on_bt_event_connected(self, data) -> None:
        if self._dashboard:
            self._dashboard.update_bt_state("connected", str(data.get("address", "")))
        asyncio.create_task(self._send_conversation_history(before_id=None, limit=50))

    async def _on_bt_event_disconnected(self, data) -> None:
        if self._dashboard:
            self._dashboard.update_bt_state("waiting")

    # === 대화 히스토리 ===

    async def _send_conversation_history(
        self, before_id: Optional[str] = None, limit: int = 50
    ) -> None:
        """대화 히스토리를 앱에 전송."""
        try:
            entries = self._conv_store.get_before(before_id, limit)
            total = self._conv_store.count()
            has_more = bool(entries) and self._conv_store.has_more(entries[0]["id"])
            await self._bt_server.send(
                MessageProtocol.make_conversation_history(entries, total, has_more)
            )
        except Exception as e:
            logger.error("대화 히스토리 전송 실패: %s", e, exc_info=True)

    async def _on_conversation_history_request(
        self, before_id: Optional[str], limit: int
    ) -> None:
        """앱의 히스토리 요청 처리."""
        await self._send_conversation_history(before_id, limit)

    # === Phase 3: LLM 스트리밍 ===

    # 토큰 batching 파라미터: 5 chunk 또는 100ms 경과 시 flush
    _STREAM_BATCH_CHUNKS = 5
    _STREAM_BATCH_MS = 100

    async def _stream_llm_and_send(
        self,
        user_text: str,
        source: str,
        system_prompt: str,
        image_data_urls: list[str] | None,
    ):
        """LLM astream 호출 + partial conversation_entry 송신.

        토큰 chunk를 _STREAM_BATCH_CHUNKS 또는 _STREAM_BATCH_MS 단위로 묶어 BT
        트래픽을 줄인다. 첫 chunk와 마지막 chunk(is_final=True)는 즉시 송신한다.

        Returns:
            response_parser.LLMResponse 호환 객체 (text/emotion/voice_settings/user_emotion).
        """
        from src.llm.response_parser import LLMResponse, DEFAULT_VOICE_SETTINGS

        # streaming용 임시 id — final partial 까지 동일 id 유지.
        # ConversationStore의 정식 msg_{seq}와 다르지만, 클라는 partial id를
        # ChatMessage.serverMessageId로 그대로 사용하므로 화면 표시에는 문제 없음.
        stream_id = f"stream_{uuid.uuid4().hex[:12]}"
        timestamp = int(time.time() * 1000)

        accumulated_text: list[str] = []
        pending_chunks: list[str] = []
        last_flush_ms = time.monotonic() * 1000.0
        first_partial_sent = False
        partial_count = 0
        emotion: Optional[str] = None
        voice_settings: Optional[dict] = None

        async def flush_partial(force_first: bool = False) -> None:
            nonlocal first_partial_sent, partial_count, last_flush_ms
            if not pending_chunks:
                return
            chunk_text = "".join(pending_chunks)
            pending_chunks.clear()
            partial_count += 1
            payload = MessageProtocol.make_conversation_entry_partial(
                id=stream_id,
                role="assistant",
                source=source,
                text_chunk=chunk_text,
                is_final=False,
                timestamp=timestamp,
            )
            try:
                bytes_len = len(chunk_text.encode("utf-8"))
            except Exception:
                bytes_len = -1
            logger.info(
                "[llm] partial sent chunk_len=%d bytes=%d is_final=False (n=%d, first=%s)",
                len(chunk_text), bytes_len, partial_count, force_first,
            )
            await self._bt_server.send(payload)
            first_partial_sent = True
            last_flush_ms = time.monotonic() * 1000.0

        try:
            history = self._short_mem.get_history()[:-1]
            async for ev in self._llm.stream(
                user_message=user_text,
                system_prompt=system_prompt,
                history=history,
                image_data_urls=image_data_urls,
            ):
                if ev.type == "text_delta" and ev.text_delta:
                    accumulated_text.append(ev.text_delta)
                    pending_chunks.append(ev.text_delta)
                    now_ms = time.monotonic() * 1000.0
                    # 첫 partial은 즉시 flush — TTFB(첫 토큰 도달) 최소화
                    if not first_partial_sent:
                        await flush_partial(force_first=True)
                    elif (
                        len(pending_chunks) >= self._STREAM_BATCH_CHUNKS
                        or (now_ms - last_flush_ms) >= self._STREAM_BATCH_MS
                    ):
                        await flush_partial()
                elif ev.type == "meta":
                    emotion = ev.emotion
                    voice_settings = ev.voice_settings
                elif ev.type == "done":
                    # 잔여 pending flush
                    if pending_chunks:
                        await flush_partial()
                    if emotion is None:
                        emotion = ev.emotion or "neutral"
                    if voice_settings is None:
                        voice_settings = ev.voice_settings or DEFAULT_VOICE_SETTINGS.copy()
                    break

            final_text = "".join(accumulated_text)

            # raw_full에서 추출 실패 또는 빈 응답이면 fallback
            if not final_text:
                # ResponseParser가 raw 텍스트 자체를 텍스트로 처리한 결과를 위해
                # accumulated가 빈 케이스 — meta에서 이미 텍스트가 비어있는 상태.
                final_text = "(응답을 생성하지 못했어요. 다시 시도해 주세요.)"

            # 최종 partial(is_final=True) 송신 — 0-byte chunk + 메타 동봉
            partial_count += 1
            final_payload = MessageProtocol.make_conversation_entry_partial(
                id=stream_id,
                role="assistant",
                source=source,
                text_chunk="",
                is_final=True,
                emotion=emotion,
                voice_settings=voice_settings,
                timestamp=timestamp,
            )
            logger.info(
                "[llm] partial sent chunk_len=0 is_final=True totalPartials=%d totalChars=%d emotion=%s",
                partial_count, len(final_text), emotion,
            )
            await self._bt_server.send(final_payload)

            return LLMResponse(
                text=final_text,
                emotion=emotion or "neutral",
                voice_settings=voice_settings or DEFAULT_VOICE_SETTINGS.copy(),
            )
        except Exception as e:
            logger.error("[stream] _stream_llm_and_send 오류: %s", e, exc_info=True)
            raise

    # === 진화 & 기억 추출 ===

    async def _run_evolution(self) -> None:
        """캐릭터 진화 실행 (백그라운드)"""
        try:
            conversation = self._short_mem.get_recent(20)
            await self._evolution.evolve(conversation)
            logger.info("캐릭터 진화 완료 (턴 %d)", self._short_mem.turn_count)
        except Exception as e:
            logger.error("진화 오류: %s", e)

    async def _run_memory_extraction(self) -> None:
        """기억 추출 실행 (백그라운드) — MemoryExtractor 사용"""
        try:
            recent = self._short_mem.get_recent(10)
            if not recent:
                return
            count = await self._memory_extractor.extract_and_store(recent)
            if count > 0:
                logger.info("기억 추출 완료: %d개 저장", count)
        except Exception as e:
            logger.error("기억 추출 오류: %s", e)

    async def _run_overflow_migration(self, messages: list[dict]) -> None:
        """오버플로 메시지 이관 (백그라운드) — MemoryExtractor 사용"""
        try:
            count = await self._memory_extractor.migrate_overflow(messages)
            if count > 0:
                logger.info("단기→장기 이관 완료: %d개", count)
        except Exception as e:
            logger.error("단기→장기 이관 오류: %s", e)
