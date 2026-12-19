# RPi 메인 프로그램 팀별 상세 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 5개 서브팀이 완전 독립적으로 병렬 작업하여 감성형 캐릭터 채팅 서비스의 RPi 메인 프로그램을 구현한다.

**Architecture:** 각 서브팀은 Mock/Stub/Interface로 다른 팀 코드에 대한 의존성을 완전히 제거한다. 모든 모듈은 asyncio 기반 비동기로 동작하며, 이벤트 시스템(EventBus)을 통해 모듈 간 통신한다. 설정은 dict 직접 주입으로 config 모듈 의존성을 제거한다.

**Tech Stack:** Python 3.11+, asyncio, pytest, pytest-asyncio, SQLite, LangChain, LangGraph, sounddevice, webrtcvad, httpx, pybluez

**프로젝트 루트:** `emotional-chat/`

---

## 서브팀 구성 및 파일 분리

| 서브팀 | 담당 | 계획서 파일 |
|--------|------|------------|
| **A: Core/Config** | `src/core/`, `config/`, `main.py` | [서브팀 A 계획서](2026-03-02-rpi-team-A-core-config.md) |
| **B: Audio/Speech** | `src/audio/`, `src/speech/` | [서브팀 B 계획서](2026-03-02-rpi-team-B-audio-speech.md) |
| **C: LLM/Memory** | `src/llm/`, `src/memory/` | [서브팀 C 계획서](2026-03-02-rpi-team-C-llm-memory.md) |
| **D: Character/Evolution** | `src/character/` | [서브팀 D 계획서](2026-03-02-rpi-team-D-character.md) |
| **E: Bluetooth** | `src/bluetooth/` | [서브팀 E 계획서](2026-03-02-rpi-team-E-bluetooth.md) |

---

## 공통 규칙

### 1. 의존성 제거 원칙
- **config**: dict로 직접 주입 (config 모듈 import 금지)
- **다른 모듈**: Mock/Stub으로 대체 (직접 import 금지)
- **외부 API**: Mock 응답 사용 (실제 API 호출 금지)

### 2. TDD 순서
1. 실패하는 테스트 작성 (RED)
2. 테스트 실행하여 실패 확인
3. 최소 구현 (GREEN)
4. 테스트 실행하여 통과 확인
5. 커밋

### 3. 공유 인터페이스
블루투스 메시지 프로토콜: `docs/plans/2026-03-02-shared-interface-contract.md` 참조

### 4. settings.json 구조
```json
{
  "version": 1,
  "network": {"wifi_ssid": "", "wifi_password": ""},
  "api_keys": {"openrouter": "", "whisper": "", "supertone": ""},
  "llm": {"model": "anthropic/claude-3-haiku", "temperature": 0.8, "max_tokens": 500},
  "stt": {"language": "ko", "vad_aggressiveness": 2, "silence_threshold_ms": 800, "max_recording_seconds": 30},
  "tts": {"voice_id": "", "model": "sona_speech_2", "default_style": "neutral", "pitch_shift": 0, "pitch_variance": 1.0, "speed": 1.0},
  "character": {"name": "", "user_nickname": ""},
  "conversation": {"context_window_size": 20, "memory_extraction_interval": 5, "evolution_interval": 10, "silence_timeout_seconds": 60, "proactive_talk_min_delay": 30, "proactive_talk_max_delay": 120},
  "audio": {"input_device": "default", "output_device": "default", "sample_rate": 16000, "channels": 1},
  "bluetooth": {"device_name": "EmotionalChat", "auto_accept": true}
}
```

### 5. LLM 응답 JSON 형식
```json
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}
```

### 6. 실행 방법
각 서브팀은 `dispatching-parallel-agents`로 5개 팀을 동시에 실행한다. 각 에이전트는 자신의 서브팀 계획서 파일을 참조하여 순차적으로 Task를 수행한다.

---

## Task 요약

### 서브팀 A: Core/Config (8 Tasks)
| Task | 내용 | 파일 |
|------|------|------|
| 1 | 프로젝트 구조 및 의존성 설정 | requirements.txt, pytest.ini, __init__.py |
| 2 | EventBus - 이벤트 발행/구독 시스템 | src/core/events.py |
| 3 | ConfigManager - 설정 파일 로드/저장 | src/core/config.py |
| 4 | EventBus 이벤트 이름 상수 정의 | src/core/events.py (Events 클래스) |
| 5 | AppState - 앱 상태 관리 | src/core/app.py |
| 6 | main.py - 앱 진입점 및 라이프사이클 | main.py |
| 7 | ConfigManager - 설정 키 매핑 및 유효성 검증 | tests/test_config.py |
| 8 | core/__init__.py 모듈 export 정리 | src/core/__init__.py |

### 서브팀 B: Audio/Speech (6 Tasks)
| Task | 내용 | 파일 |
|------|------|------|
| 1 | 프로젝트 구조 및 테스트 환경 설정 | __init__.py, mocks/mock_audio.py |
| 2 | AudioRecorder - VAD 기반 음성 녹음 | src/audio/recorder.py |
| 3 | AudioPlayer - 스피커 오디오 재생 | src/audio/player.py |
| 4 | WhisperSTT - OpenAI Whisper API 연동 | src/speech/stt_whisper.py |
| 5 | SupertoneTTS - Supertone Play API 연동 | src/speech/tts_supertone.py |
| 6 | Audio/Speech __init__.py export 정리 | __init__.py |

### 서브팀 C: LLM/Memory (7 Tasks)
| Task | 내용 | 파일 |
|------|------|------|
| 1 | 프로젝트 구조 설정 | __init__.py |
| 2 | ResponseParser - LLM 응답 JSON 파싱 | src/llm/response_parser.py |
| 3 | PromptBuilder - 시스템 프롬프트 조합 | src/llm/prompts.py |
| 4 | LLMEngine - OpenRouter LLM 연동 | src/llm/engine.py |
| 5 | LongTermMemory - SQLite 기반 장기 기억 | src/memory/long_term.py |
| 6 | ShortTermMemory - 대화 히스토리 관리 | src/memory/short_term.py |
| 7 | UserProfileManager - 사용자 프로필 관리 | src/memory/user_profile.py |

### 서브팀 D: Character/Evolution (6 Tasks)
| Task | 내용 | 파일 |
|------|------|------|
| 1 | 프로젝트 구조 설정 | __init__.py |
| 2 | CharacterManager - 캐릭터 성격 관리 | src/character/character.py |
| 3 | PersonaManager - 페르소나 관리 | src/character/persona.py |
| 4 | EvolutionEngine - 캐릭터 진화 엔진 | src/character/evolution.py |
| 5 | ProactiveEngine - 선제 대화 엔진 | src/character/proactive.py |
| 6 | Character 모듈 export 정리 | __init__.py |

### 서브팀 E: Bluetooth (6 Tasks)
| Task | 내용 | 파일 |
|------|------|------|
| 1 | 프로젝트 구조 설정 | __init__.py, mocks/mock_bt_client.py |
| 2 | MessageProtocol - JSON 메시지 프로토콜 | src/bluetooth/protocol.py |
| 3 | MessageHandler - 수신 메시지 처리 | src/bluetooth/handler.py |
| 4 | BluetoothServer - TCP 폴백 RFCOMM 서버 | src/bluetooth/server.py |
| 5 | 통합 테스트 - MockBTClient + Server 연동 | tests/test_bt_integration.py |
| 6 | Bluetooth 모듈 export 정리 | __init__.py |

**총 33 Tasks** (5개 서브팀 완전 병렬 실행 가능)

---

## 실행 안내

**계획서 작성 완료. 두 가지 실행 옵션:**

**1. Subagent-Driven (이 세션)** - `dispatching-parallel-agents`로 5개 서브팀을 병렬 실행, 각 에이전트가 자신의 계획서를 순차 수행

**2. Parallel Session (별도 세션)** - 새 세션에서 `executing-plans` 스킬로 배치 실행

**어떤 방식으로 진행할까요?**
