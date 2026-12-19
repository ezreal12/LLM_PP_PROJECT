"""선제 대화 핸들러 믹스인

ConversationOrchestrator에 선제 대화 전용 처리 경로를 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리한다.

히스토리 오염 방지:
    기존 방식은 선제 대화 프롬프트 텍스트를 _process_message에 "proactive" source로
    전달하여 단기 기억에 user 메시지가 저장되었다. 이 모듈은 전용 처리 경로를 통해
    assistant 응답만 기록하고 프롬프트 텍스트는 히스토리에 남기지 않는다.

이 믹스인이 의존하는 속성 (orchestrator에 반드시 존재해야 함):
    self._app_state: AppState
    self._short_mem: ShortTermMemory
    self._long_mem: LongTermMemory
    self._memory_search: MemorySearchEngine
    self._prompt_builder: PromptBuilder
    self._char_mgr: CharacterManager
    self._persona_mgr: PersonaManager
    self._user_profile: UserProfileManager
    self._llm: LLMEngine
    self._conv_store: ConversationStore
    self._bt_server: BluetoothServer
    self._tts: GeminiTTS | None
    self._player: AudioPlayer | None
    self._proactive: ProactiveEngine
    self._emotion_history: deque[str]
    self._event_bus: EventBus
    self._dashboard: Dashboard | None
"""
import logging

from src.core.app import AppStatus
from src.core.events import Events
from src.bluetooth.protocol import MessageProtocol

logger = logging.getLogger(__name__)


class ProactiveHandlersMixin:
    """선제 대화 전용 처리 믹스인

    _on_proactive_trigger()를 ProactiveEngine의 콜백으로 등록하고,
    _process_proactive_message()에서 히스토리 오염 없이 선제 대화를 처리한다.
    """

    async def _on_proactive_trigger(self) -> None:
        """선제 대화 트리거 콜백"""
        await self._process_proactive_message()

    async def _process_proactive_message(self) -> None:
        """선제 대화 전용 처리 — 히스토리에 user 메시지를 남기지 않는다."""
        logger.info("선제 대화 처리 시작")
        try:
            await self._app_state.set_status(AppStatus.THINKING)

            # 1. 최근 대화 요약
            recent = self._short_mem.get_recent(5)
            summary = (
                " / ".join(m["content"][:20] for m in recent) if recent else ""
            )

            # 2. 선제 대화 컨텍스트
            proactive_context = (
                f"사용자가 {int(self._proactive.get_elapsed_seconds())}초 동안 침묵 중입니다. "
                f"최근 대화 요약: {summary if summary else '없음'}. "
                f"자연스럽고 부담 없이 먼저 말을 걸어주세요."
            )

            # 3. 장기 기억 검색 (최근 대화 기반)
            last_user_msg = self._short_mem.get_last_user_message() or ""
            memories = (
                await self._memory_search.search(last_user_msg, limit=3)
                if last_user_msg else []
            )

            # 4. 시스템 프롬프트 조합 (선제 대화 컨텍스트 추가)
            base_prompt = self._prompt_builder.build_system_prompt(
                character=self._char_mgr.to_dict(),
                persona=self._persona_mgr.to_dict(),
                user_profile=self._user_profile.get_profile(),
                memories=memories,
                emotion_history=list(self._emotion_history),
            )
            system_prompt = base_prompt + f"\n\n# 선제 대화 컨텍스트\n{proactive_context}"

            # 5. LLM 호출 — user_message는 간결한 트리거만
            response = await self._llm.chat(
                user_message="(먼저 말 걸기)",
                system_prompt=system_prompt,
                history=self._short_mem.get_history(),
            )

            # 6. ConversationStore에 assistant만 저장 (user 저장 안 함)
            assistant_entry = self._conv_store.add(
                "assistant", "proactive", response.text, emotion=response.emotion
            )

            # 7. 단기 기억에 assistant 응답만 추가 (프롬프트 텍스트 저장 안 함!)
            self._short_mem.add_assistant_message(response.text)

            # 8. 앱에 전송
            await self._bt_server.send(
                MessageProtocol.make_conversation_entry(assistant_entry)
            )
            if self._dashboard:
                self._dashboard.add_conversation(
                    "assistant", response.text, response.emotion
                )

            # 9. 이벤트 발행
            await self._event_bus.emit(
                Events.AI_RESPONSE,
                {"text": response.text, "emotion": response.emotion},
            )

            # 10. TTS (마이크 켜져있을 때만)
            if self._tts and self._player and self._app_state.mic_enabled:
                try:
                    await self._app_state.set_status(AppStatus.SPEAKING)
                    audio_bytes = await self._tts.synthesize(
                        response.text, response.emotion, response.voice_settings
                    )
                    if audio_bytes:
                        await self._player.play_wav(audio_bytes)
                except Exception as e:
                    logger.error("선제 대화 TTS 오류: %s", e)

            # 11. 감정 이력 업데이트 + 활동 기록
            self._emotion_history.append(response.user_emotion)
            self._proactive.record_activity()

            logger.info(
                "선제 대화 완료: [%s] %s", response.emotion, response.text[:50]
            )

        except Exception as e:
            logger.error("선제 대화 처리 오류: %s", e)
        finally:
            if self._app_state.status != AppStatus.LISTENING:
                await self._app_state.set_status(AppStatus.IDLE)
