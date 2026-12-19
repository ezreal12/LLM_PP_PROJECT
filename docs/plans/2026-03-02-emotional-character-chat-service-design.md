# 감성형 캐릭터 채팅 서비스 설계 문서

> 작성일: 2026-03-02
> 상태: 브레인스토밍 완료 → 설계 확정

---

## 1. 프로젝트 개요

### 1.1 프로젝트 목표
사용자와 음성/텍스트로 감성적인 대화를 나눌 수 있는 AI 캐릭터 채팅 서비스.
인형 또는 피규어 안에 내장되어 캐릭터가 직접 말하는 듯한 몰입감을 제공한다.

### 1.2 핵심 특징
- **살아있는 캐릭터**: 백지 상태에서 시작하여 대화를 통해 성격과 페르소나가 점진적으로 진화
- **음성 대화**: USB 마이크로 사용자 음성 입력 → AI 응답 → USB 스피커로 출력
- **텍스트 채팅**: 안드로이드 앱에서 말풍선 형태의 감성 텍스트 채팅도 가능
- **영구 기억**: 사용자 정보, 대화 내역, 캐릭터 성격을 영구적으로 저장
- **블루투스 설정**: 안드로이드 앱을 통한 Wi-Fi, API 키, 캐릭터 이름 등 설정
- **독립 동작**: 블루투스 연결 없이도 음성 대화 독립적으로 작동

### 1.3 사용 시나리오
- **형태**: 인형/피규어 내장형 (라즈베리파이 + 스피커 + 마이크를 캐릭터 안에 배치)
- **사용자 수**: 1:1 전용 (라즈베리파이 1대당 사용자 1명)
- **대화 언어**: 한국어 전용
- **우선순위**: 균형 잡힌 경험 (응답 속도 / 음성 품질 / 대화 내용 품질 모두 적정 수준)

---

## 2. 시스템 아키텍처

### 2.1 전체 구성도

```
┌──────────────────────────────────────────────────────────┐
│                 Raspberry Pi 4 (2GB RAM)                  │
│                                                            │
│  ┌──────────────────────────────────────────────────┐     │
│  │            메인 프로그램 (Python)                   │     │
│  │                                                    │     │
│  │  ┌───────────┐  ┌────────────┐  ┌──────────────┐ │     │
│  │  │ 오디오     │  │ 대화 엔진   │  │ BT 서버      │ │     │
│  │  │ 매니저     │  │ (LLM Core) │  │ (RFCOMM/SPP) │ │     │
│  │  │            │  │            │  │              │ │     │
│  │  │ - VAD      │  │ - 프롬프트 │  │ - 설정 수신  │ │     │
│  │  │ - 녹음     │  │ - 응답생성 │  │ - 채팅 중계  │ │     │
│  │  │ - 재생     │  │ - 컨텍스트 │  │ - 상태 전송  │ │     │
│  │  └─────┬──┬──┘  └──┬───┬────┘  └──────┬───────┘ │     │
│  │        │  │        │   │               │          │     │
│  │   USB마이크 USB스피커   │   │          Bluetooth    │     │
│  │        │  │        │   │               │          │     │
│  │        ▼  ▼        ▼   ▼               │          │     │
│  │  ┌──────────┐ ┌────────────┐           │          │     │
│  │  │ STT/TTS  │ │ 메모리     │           │          │     │
│  │  │ 클라이언트│ │ 매니저     │           │          │     │
│  │  │          │ │            │           │          │     │
│  │  │ Whisper  │ │ - 단기기억 │           │          │     │
│  │  │ Supertone│ │ - 장기기억 │           │          │     │
│  │  └──────────┘ │ - 사용자   │           │          │     │
│  │               │   프로필   │           │          │     │
│  │               └────────────┘           │          │     │
│  │                                         │          │     │
│  │  ┌────────────┐  ┌──────────────────┐  │          │     │
│  │  │ 캐릭터     │  │ 침묵 감지 &      │  │          │     │
│  │  │ 진화 엔진  │  │ 선제 대화 엔진   │  │          │     │
│  │  │            │  │                  │  │          │     │
│  │  │ 대화마다   │  │ 일정 시간 침묵 시│  │          │     │
│  │  │ 성격 파일  │  │ 캐릭터가 먼저    │  │          │     │
│  │  │ 점진 업데이│  │ 말을 건다        │  │          │     │
│  │  └────────────┘  └──────────────────┘  │          │     │
│  └──────────────────────────────────────────┘          │     │
│                                                         │     │
│  ┌─────────────────────────────────────────────────┐   │     │
│  │                 데이터 저장소                      │   │     │
│  │                                                   │   │     │
│  │  settings.json      - 시스템 설정                 │   │     │
│  │  character.json     - 캐릭터 성격 (진화 가능)     │   │     │
│  │  persona.json       - 페르소나 정의 (진화 가능)   │   │     │
│  │  user_profile.json  - 사용자 정보                 │   │     │
│  │  conversation.db    - 대화 히스토리 (SQLite)      │   │     │
│  │  memories.db        - 장기 기억 (SQLite)          │   │     │
│  └─────────────────────────────────────────────────┘   │     │
└─────────────────────────────────────────────────────────┘     │
                                                                │
              Bluetooth RFCOMM/SPP                              │
              ◄────────────────────────────────────────────────┘

┌─────────────────────────────────────┐
│       Android App                    │
│       (Kotlin + Jetpack Compose)     │
│                                      │
│  ┌────────────┐  ┌───────────────┐  │
│  │ 설정 화면   │  │ 채팅 화면     │  │
│  │             │  │               │  │
│  │ - Wi-Fi     │  │ - 말풍선 UI  │  │
│  │ - API 키    │  │ - LLM 채팅   │  │
│  │ - LLM 모델  │  │ - 입력/응답  │  │
│  │ - 캐릭터명  │  │               │  │
│  │ - 사용자명  │  │               │  │
│  │ - STT/TTS   │  │               │  │
│  │   API 키    │  │               │  │
│  └────────────┘  └───────────────┘  │
│                                      │
│  ┌────────────┐  ┌───────────────┐  │
│  │ BT 연결    │  │ 음성 ON/OFF  │  │
│  │ 관리        │  │ 토글          │  │
│  └────────────┘  └───────────────┘  │
└─────────────────────────────────────┘
```

### 2.2 클라우드 API 의존성

```
                    인터넷 (Wi-Fi)
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
   ┌──────────┐  ┌──────────┐  ┌──────────┐
   │ OpenAI   │  │ Open     │  │ Supertone│
   │ Whisper  │  │ Router   │  │ Play     │
   │ API      │  │ API      │  │ API      │
   │          │  │          │  │          │
   │ STT      │  │ LLM      │  │ TTS      │
   │ 음성→텍스│  │ 대화생성 │  │ 텍스트→음│
   │ 트       │  │          │  │ 성       │
   └──────────┘  └──────────┘  └──────────┘
```

**모든 AI 처리는 클라우드에서 수행** → 라즈베리파이 2GB RAM에서도 여유롭게 동작.

---

## 3. 기술 스택 상세

### 3.1 하드웨어
| 항목 | 사양 |
|------|------|
| **메인 보드** | Raspberry Pi 4 Model B, 2GB RAM |
| **OS** | Raspberry Pi OS (64-bit, Lite 권장) |
| **마이크** | USB 마이크 (16kHz 이상 지원) |
| **스피커** | USB 스피커 (또는 USB DAC + 스피커) |
| **블루투스** | 내장 Bluetooth 5.0 (RPi4 내장) |
| **네트워크** | Wi-Fi 802.11ac (RPi4 내장) |
| **저장소** | microSD 카드 (32GB 이상 권장) |

### 3.2 메인 프로그램 (Raspberry Pi)
| 항목 | 기술 |
|------|------|
| **언어** | Python 3.11+ |
| **LLM 연동** | LangChain + langchain-openrouter (또는 ChatOpenAI with OpenRouter base_url) |
| **메모리 관리** | LangGraph + SqliteSaver (대화 히스토리 영구 저장) |
| **오디오 입력** | PyAudio 또는 sounddevice (USB 마이크 캡처) |
| **오디오 출력** | PyAudio 또는 sounddevice (USB 스피커 재생) |
| **VAD** | webrtcvad 또는 silero-vad (음성 활동 감지) |
| **블루투스** | btfpy 또는 PyBluez (RFCOMM 서버) |
| **설정 관리** | JSON 파일 기반 (settings.json) |
| **데이터베이스** | SQLite (경량, ARM 호환) |
| **비동기 처리** | asyncio (I/O 바운드 작업 최적화) |

### 3.3 안드로이드 앱
| 항목 | 기술 |
|------|------|
| **언어** | Kotlin |
| **UI 프레임워크** | Jetpack Compose |
| **블루투스** | Android Bluetooth API (RFCOMM/SPP) |
| **최소 SDK** | Android 8.0 (API 26) |
| **데이터 직렬화** | JSON (kotlinx.serialization 또는 Gson) |

### 3.4 API 서비스
| 서비스 | 제공사 | 용도 | 비용 |
|--------|--------|------|------|
| **OpenRouter** | OpenRouter | LLM 대화 생성 | 모델별 상이 (사용자 선택) |
| **Whisper API** | OpenAI | STT (한국어 음성→텍스트) | ~$0.006/분 |
| **Supertone Play API** | Supertone (한국) | TTS (텍스트→한국어 음성) | $2.99~/월 (Starter 30분) |

---

## 4. STT (Speech-to-Text) 상세 설계

### 4.1 OpenAI Whisper API

**선택 이유**:
- 한국어 CER(Character Error Rate) 11.39% - 합리적 성능
- 저렴한 가격 (~$0.006/분)
- 잘 검증된 API, 안정적
- 다양한 오디오 포맷 지원

**API 호출 방식**:
```python
# OpenAI Whisper API 호출 예시
import openai

client = openai.OpenAI(api_key=settings["whisper_api_key"])

# 음성 파일을 텍스트로 변환
with open("recording.wav", "rb") as audio_file:
    transcript = client.audio.transcriptions.create(
        model="whisper-1",
        file=audio_file,
        language="ko",  # 한국어 고정
        response_format="text"
    )
```

**오디오 캡처 흐름**:
```
USB 마이크
    │
    ▼
PyAudio 캡처 (16kHz, 16bit, mono)
    │
    ▼
VAD (음성 활동 감지)
    │
    ├── 음성 감지됨 → 녹음 시작
    │                    │
    │                    ▼
    │               침묵 감지 (0.8초 이상) → 녹음 종료
    │                    │
    │                    ▼
    │               WAV 파일 저장 (임시)
    │                    │
    │                    ▼
    │               Whisper API 전송
    │                    │
    │                    ▼
    │               텍스트 결과 반환
    │
    └── 음성 없음 → 대기 (침묵 타이머 진행)
```

**VAD (Voice Activity Detection) 설정**:
- webrtcvad 라이브러리 사용 (경량, C 확장)
- 공격성 레벨: 2 (보통) - 너무 민감하지 않게
- 프레임 크기: 30ms
- 침묵 감지 임계값: 0.8초 연속 침묵 → 발화 종료로 판단

### 4.2 STT 최적화 (2GB RAM)
- 오디오 버퍼: 최대 30초 제한 (메모리 절약)
- 녹음 완료 즉시 API 전송 → 로컬 처리 최소화
- 임시 WAV 파일 즉시 삭제
- webrtcvad는 C 확장이므로 메모리 사용량 매우 적음

---

## 5. TTS (Text-to-Speech) 상세 설계

### 5.1 Supertone Play API

**선택 이유**:
- 한국 회사, 한국어 전문 TTS
- 감정 표현 우수 (happy, sad, neutral 등 스타일)
- 150+ 프리미엄 음성
- pitch_shift, pitch_variance, speed 파라미터로 세밀한 음성 제어
- Voice Cloning 지원
- API rate limit: 분당 20-30 요청 (감성 채팅에는 충분)

**요금 구조**:
| 플랜 | 가격 | 월 사용량 | 비고 |
|------|------|-----------|------|
| Free | $0 | 5분 | Attribution 필수 |
| Starter | $2.99/월 | 30분 | 상업적 이용 가능 |
| Creator | $14.99/월 | 150분 | 인기 플랜 |
| Pro | $79.99/월 | 800분 | 전문가용 |

**API 호출 방식**:
```python
# Supertone Play TTS API 호출 예시
import requests

def text_to_speech(text: str, voice_id: str, settings: dict) -> bytes:
    url = f"https://api.supertone.ai/v1/text-to-speech/{voice_id}"
    headers = {
        "x-sup-api-key": settings["supertone_api_key"],
        "Content-Type": "application/json"
    }
    payload = {
        "text": text,
        "language": "ko",
        "style": "neutral",  # neutral, happy, sad 등
        "model": "sona_speech_2",  # 최신 다국어 모델
        "voice_settings": {
            "pitch_shift": 0,      # -12 ~ +12 (반음 단위)
            "pitch_variance": 1.0, # 0.1 ~ 2.0 (억양 변화)
            "speed": 1.0           # 0.5 ~ 2.0 (발화 속도)
        }
    }
    response = requests.post(url, json=payload, headers=headers)
    return response.content  # WAV 또는 MP3 오디오 데이터
```

**TTS 출력 흐름**:
```
LLM 응답 텍스트
    │
    ▼
텍스트 전처리 (300자 제한 분할)
    │
    ▼
Supertone Play API 호출
    │  (감정 스타일은 LLM이 판단하여 전달)
    ▼
오디오 데이터 수신 (WAV/MP3)
    │
    ▼
USB 스피커로 재생 (PyAudio/sounddevice)
    │
    ▼
재생 완료 → 마이크 다시 활성화 (턴제)
```

### 5.2 감정 스타일 연동
LLM 응답 시 감정 태그를 함께 생성하도록 프롬프트에 포함:
```
LLM 응답 형식:
{
    "text": "오늘 하루 어땠어? 궁금해!",
    "emotion": "happy",
    "voice_settings": {
        "pitch_variance": 1.3,
        "speed": 1.1
    }
}
```

이를 통해 TTS가 감정에 맞는 음성을 생성할 수 있다.

### 5.3 Supertone 모델 옵션
| 모델 | 지원 언어 | 특징 |
|------|-----------|------|
| sona_speech_1 | ko, en, ja | 기본 모델 |
| sona_speech_2 | 23개 언어 | 최신, 고품질, 감정 표현 향상 |
| supertonic_api_1 (beta) | ko, en, ja, es, pt | 경량, 저지연 |

**감성 채팅에는 `sona_speech_2` 권장** (감정 표현이 가장 우수).

### 5.4 TTS 최적화 (2GB RAM)
- 300자 초과 시 문장 단위로 분할 전송
- 스트리밍 TTS 지원 시 활용 (v1.2.0부터 베타 제공)
- 오디오 데이터 수신 즉시 재생 시작 (버퍼링 최소화)
- 재생 완료 후 오디오 데이터 즉시 해제

---

## 6. LLM (Large Language Model) 상세 설계

### 6.1 OpenRouter 연동

**선택 이유**:
- 단일 API 키로 300+ LLM 모델 접근
- OpenAI, Anthropic, Google, Meta 등 모든 주요 모델
- GPU 프로바이더 간 가격 경쟁 → 최저가 자동 라우팅
- OpenAI API 호환 → LangChain 통합 용이
- 사용자가 안드로이드 앱에서 모델 선택 가능

**LangChain 연동 방식**:
```python
# 방법 1: 공식 langchain-openrouter (최신, 권장)
# pip install langchain-openrouter
from langchain_openrouter import ChatOpenRouter

llm = ChatOpenRouter(
    model="anthropic/claude-3-sonnet",
    api_key=settings["openrouter_api_key"],
    temperature=0.8,
)

# 방법 2: ChatOpenAI with custom base_url (호환 방식)
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(
    model=settings["llm_model"],  # 사용자 선택 모델
    openai_api_key=settings["openrouter_api_key"],
    openai_api_base="https://openrouter.ai/api/v1",
    temperature=0.8,
    max_tokens=500,  # 응답 길이 제한 (속도 최적화)
)
```

### 6.2 시스템 프롬프트 구조

시스템 프롬프트는 여러 소스에서 동적으로 조합된다:

```python
def build_system_prompt(character, persona, user_profile, memories):
    return f"""
    # 캐릭터 정보
    {character.to_prompt()}

    # 페르소나
    {persona.to_prompt()}

    # 사용자 정보
    이름: {user_profile.get("nickname", "사용자")}
    알려진 정보: {user_profile.get("known_facts", "")}

    # 관련 기억
    {format_memories(memories)}

    # 대화 규칙
    - 한국어로만 대화한다
    - 감정을 풍부하게 표현한다
    - 사용자의 감정에 공감한다
    - 응답은 1-3문장으로 짧고 자연스럽게
    - 응답 시 감정 태그를 함께 반환한다

    # 응답 형식 (반드시 JSON)
    {{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried"}}
    """
```

### 6.3 모델 선택 가이드 (안드로이드 앱에서 설정)
사용자가 OpenRouter에서 제공하는 모델 중 선택. 권장 모델 예시:

| 모델 | 특징 | 가격대 |
|------|------|--------|
| anthropic/claude-3-haiku | 빠르고 저렴, 감성 대화 적합 | 저 |
| openai/gpt-4o-mini | 균형 잡힌 성능 | 저~중 |
| anthropic/claude-3-sonnet | 높은 감성 이해력 | 중 |
| google/gemini-2.0-flash | 빠르고 저렴 | 저 |

---

## 7. 메모리 관리 상세 설계

### 7.1 메모리 구조 개요

```
메모리 시스템
├── 단기 기억 (Short-term Memory)
│   └── 현재 대화 세션의 메시지 히스토리
│       - 최근 N개 메시지 유지 (메모리 절약)
│       - LangGraph 체크포인터로 관리
│
├── 장기 기억 (Long-term Memory)
│   └── 대화에서 추출한 핵심 정보
│       - 사용자가 알려준 사실들
│       - 중요한 대화 요약
│       - SQLite에 영구 저장
│
├── 사용자 프로필 (User Profile)
│   └── user_profile.json
│       - 닉네임, 선호도, 특징 등
│       - 대화에서 자동 업데이트
│
└── 캐릭터 상태 (Character State)
    ├── character.json  (성격 - 진화)
    └── persona.json    (페르소나 - 진화)
```

### 7.2 단기 기억 (대화 히스토리)

**LangGraph + SqliteSaver 사용**:
```python
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver

# 대화 히스토리 영구 저장
conn = sqlite3.connect('data/conversation.db', check_same_thread=False)
checkpointer = SqliteSaver(conn)

# 대화 세션 관리
config = {"configurable": {"thread_id": "main_conversation"}}
```

**컨텍스트 윈도우 관리**:
- 최근 20개 메시지만 LLM에 전달 (토큰 절약)
- 20개 초과 시 오래된 메시지는 요약하여 장기 기억으로 이관
- 요약은 LLM을 통해 수행 (별도 API 호출)

### 7.3 장기 기억

**SQLite 기반 키-값 저장**:
```sql
CREATE TABLE memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,       -- 'fact', 'preference', 'event', 'summary'
    content TEXT NOT NULL,         -- 기억 내용
    importance REAL DEFAULT 0.5,   -- 중요도 (0.0 ~ 1.0)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_accessed TIMESTAMP,
    access_count INTEGER DEFAULT 0
);

CREATE INDEX idx_memories_category ON memories(category);
CREATE INDEX idx_memories_importance ON memories(importance DESC);
```

**기억 추출 흐름**:
```
대화 완료 (N턴마다)
    │
    ▼
LLM에 "이 대화에서 기억할 만한 정보를 추출해줘" 요청
    │
    ▼
추출된 정보를 memories.db에 저장
    │
    ▼
중요도 기반 정렬 → 시스템 프롬프트에 포함
```

**기억 조회** (대화 시작 시):
```python
def get_relevant_memories(query: str, limit: int = 10) -> list:
    """중요도 순으로 관련 기억 조회"""
    cursor.execute("""
        SELECT content, importance FROM memories
        ORDER BY importance DESC, last_accessed DESC
        LIMIT ?
    """, (limit,))
    return cursor.fetchall()
```

### 7.4 ChromaDB 미사용 결정

2GB RAM 환경에서 ChromaDB는 메모리 부담이 클 수 있으므로,
벡터 검색 대신 **SQLite의 텍스트 검색 + 중요도 기반 정렬**로 대체한다.

향후 RAM이 충분한 환경(4GB+)에서는 ChromaDB 추가를 고려할 수 있다:
- 시맨틱 검색으로 관련 기억을 더 정확하게 찾을 수 있음
- 단, 현재 설계에서는 YAGNI 원칙에 따라 제외

---

## 8. 캐릭터 진화 시스템 상세 설계

### 8.1 핵심 개념
캐릭터는 **백지 상태**에서 시작한다.
사용자와 대화할수록 성격과 페르소나가 점진적으로 변화하며,
각각 별도의 JSON 파일로 관리되어 **대화 후마다 조금씩 업데이트**된다.

### 8.2 캐릭터 성격 파일 (character.json)

```json
{
    "version": 1,
    "name": "",
    "traits": {
        "warmth": 0.5,
        "energy": 0.5,
        "humor": 0.5,
        "empathy": 0.5,
        "curiosity": 0.5,
        "assertiveness": 0.5
    },
    "speech_style": {
        "formality": 0.5,
        "verbosity": 0.5,
        "emotionality": 0.5
    },
    "interests": [],
    "quirks": [],
    "evolution_log": []
}
```

- **traits**: 각 성격 특성은 0.0~1.0 범위의 float 값
- **초기값**: 모두 0.5 (중립, 백지 상태)
- **진화**: 대화마다 ±0.01~0.05 범위에서 미세 변화

### 8.3 페르소나 파일 (persona.json)

```json
{
    "version": 1,
    "identity": "",
    "background": "",
    "relationship_with_user": "",
    "emotional_baseline": "neutral",
    "vocabulary_preferences": [],
    "topics_of_interest": [],
    "avoidance_topics": [],
    "catchphrases": [],
    "evolution_log": []
}
```

- 초기값: 모든 필드가 비어있거나 기본값
- 대화를 통해 점진적으로 채워짐

### 8.4 진화 흐름

```
대화 세션 종료 (또는 N턴마다)
    │
    ▼
LLM에 진화 분석 요청:
"아래 대화를 바탕으로, 캐릭터의 성격과 페르소나가
 어떻게 변화해야 하는지 JSON으로 답변해줘.
 변화는 아주 미세해야 한다 (±0.01~0.05)"
    │
    ▼
현재 character.json 읽기
    │
    ▼
LLM이 반환한 변화값 적용 (클램핑: 0.0~1.0)
    │
    ▼
evolution_log에 변화 기록 추가
    │
    ▼
character.json, persona.json 업데이트 저장
```

**진화 분석 프롬프트 예시**:
```
현재 캐릭터 성격:
{current_character_json}

최근 대화:
{recent_conversation}

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
규칙:
1. 각 trait 변화는 최대 ±0.03
2. 사용자와의 상호작용에 기반한 자연스러운 변화만
3. 급격한 변화는 금지
4. JSON 형식으로 반환

응답 형식:
{
    "trait_changes": {"warmth": +0.02, "humor": +0.01, ...},
    "new_interests": ["음악"],
    "new_quirks": [],
    "persona_updates": {"relationship_with_user": "점점 친해지는 중"}
}
```

### 8.5 진화 로그
모든 변화는 `evolution_log`에 기록되어 추적 가능:
```json
{
    "timestamp": "2026-03-02T15:30:00",
    "conversation_turns": 12,
    "changes": {
        "warmth": "+0.02",
        "humor": "+0.01"
    },
    "reason": "사용자와 재미있는 농담을 주고받으며 유머 성향 소폭 증가"
}
```

---

## 9. 대화 흐름 상세 설계

### 9.1 음성 대화 흐름 (턴제)

```
[안드로이드 앱에서 ON 토글]
         │
         ▼
[라즈베리파이: 마이크 활성화, VAD 시작]
         │
         ▼
┌─── 대기 상태 (마이크 모니터링) ◄───────────────────┐
│        │                                            │
│        ├── 음성 감지됨                              │
│        │        │                                    │
│        │        ▼                                    │
│        │   [녹음 시작]                               │
│        │        │                                    │
│        │        ▼                                    │
│        │   [침묵 0.8초 감지 → 녹음 종료]            │
│        │        │                                    │
│        │        ▼                                    │
│        │   [Whisper API로 STT]                      │
│        │        │                                    │
│        │        ▼                                    │
│        │   [사용자 텍스트 획득]                      │
│        │        │                                    │
│        │        ▼                                    │
│        │   [메모리에서 관련 기억 조회]               │
│        │        │                                    │
│        │        ▼                                    │
│        │   [시스템 프롬프트 조합]                     │
│        │   (캐릭터 + 페르소나 + 기억 + 사용자)      │
│        │        │                                    │
│        │        ▼                                    │
│        │   [OpenRouter LLM API 호출]                │
│        │        │                                    │
│        │        ▼                                    │
│        │   [LLM 응답 (텍스트 + 감정)]               │
│        │        │                                    │
│        │        ▼                                    │
│        │   [Supertone TTS API 호출]                 │
│        │   (감정 스타일 적용)                        │
│        │        │                                    │
│        │        ▼                                    │
│        │   [USB 스피커로 오디오 재생]                │
│        │        │                                    │
│        │        ▼                                    │
│        │   [재생 완료]                               │
│        │        │                                    │
│        │        └──────────────────────────────────►┘
│        │
│        └── 침묵 지속 (설정된 시간 초과)
│                 │
│                 ▼
│            [선제 대화 엔진 작동]
│            [캐릭터가 먼저 말 걸기]
│                 │
│                 ▼
│            [LLM에 "사용자에게 먼저 말을 걸어줘" 요청]
│                 │
│                 ▼
│            [TTS → 스피커 재생]
│                 │
│                 └──────────────────────────────────►┘
│
└── [안드로이드 앱에서 OFF 토글]
         │
         ▼
    [마이크 비활성화, VAD 정지, 대기 모드]
```

### 9.2 텍스트 채팅 흐름 (안드로이드 앱)

```
[안드로이드 앱: 채팅 화면]
         │
         ▼
사용자가 텍스트 입력 → 전송 버튼
         │
         ▼
[Bluetooth RFCOMM으로 라즈베리파이에 전송]
메시지 형식: {"type": "chat", "text": "안녕!"}
         │
         ▼
[라즈베리파이: 메시지 수신]
         │
         ▼
[음성 대화와 동일한 LLM 파이프라인 실행]
(메모리 조회 → 프롬프트 조합 → LLM 호출)
         │
         ▼
[LLM 응답 텍스트 + 감정]
         │
         ├──► [Bluetooth로 앱에 응답 전송]
         │    {"type": "chat_response", "text": "안녕! 반가워~", "emotion": "happy"}
         │         │
         │         ▼
         │    [앱: 말풍선으로 표시]
         │
         └──► [동시에 TTS → 스피커 재생] (선택적: ON 상태일 때만)
```

### 9.3 선제 대화 (침묵 시 캐릭터 말걸기)

**트리거 조건**:
- 마이크 ON 상태
- 마지막 대화 후 설정된 시간(기본 60초) 동안 침묵
- 랜덤 지연 추가 (30~120초 범위에서 자연스럽게)

**선제 대화 프롬프트**:
```
사용자가 {elapsed_time}초 동안 아무 말이 없습니다.
자연스럽게 먼저 말을 걸어주세요.
현재 시간: {current_time}
최근 대화 요약: {recent_summary}
```

**선제 대화 주제 예시**:
- 시간대별 인사 ("슬슬 저녁이네? 뭐 먹을 거야?")
- 이전 대화 이어가기 ("아까 그 얘기 더 해줘!")
- 단순 관심 ("뭐 하고 있어?")

---

## 10. 블루투스 통신 상세 설계

### 10.1 프로토콜

- **Bluetooth Classic** (BLE 아님)
- **RFCOMM/SPP** (Serial Port Profile)
- 양방향 스트리밍 가능
- JSON 형식으로 메시지 교환

### 10.2 라즈베리파이 측 (RFCOMM 서버)

**의존성**:
```bash
sudo apt-get install bluetooth bluez blueman
pip install pybluez  # 또는 btfpy
```

**RFCOMM 서버 자동 시작 (systemd)**:
```ini
[Unit]
Description=RFCOMM service
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart=/usr/bin/rfcomm watch 0

[Install]
WantedBy=multi-user.target
```

**Python 서버 코드 구조**:
```python
import bluetooth

class BluetoothServer:
    UUID = "00001101-0000-1000-8000-00805F9B34FB"  # SPP UUID

    def start(self):
        server_sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        server_sock.bind(("", bluetooth.PORT_ANY))
        server_sock.listen(1)

        bluetooth.advertise_service(
            server_sock, "EmotionalChat",
            service_id=self.UUID,
            service_classes=[self.UUID, bluetooth.SERIAL_PORT_CLASS],
            profiles=[bluetooth.SERIAL_PORT_PROFILE]
        )

        # 연결 대기 (비동기)
        client_sock, address = server_sock.accept()
        # 메시지 수신/송신 루프
```

### 10.3 메시지 프로토콜

모든 메시지는 **JSON + 줄바꿈(\n) 구분자**로 교환:

```
← 라즈베리파이에서 앱으로:
{"type": "status", "state": "ready", "mic": true, "bt": true}

→ 앱에서 라즈베리파이로:
{"type": "setting", "key": "openrouter_api_key", "value": "sk-xxx"}
{"type": "setting", "key": "llm_model", "value": "anthropic/claude-3-haiku"}
{"type": "setting", "key": "character_name", "value": "미유"}
{"type": "setting", "key": "user_nickname", "value": "철수"}
{"type": "setting", "key": "whisper_api_key", "value": "sk-xxx"}
{"type": "setting", "key": "supertone_api_key", "value": "xxx"}
{"type": "setting", "key": "supertone_voice_id", "value": "xxx"}
{"type": "mic_control", "enabled": true}
{"type": "mic_control", "enabled": false}
{"type": "chat", "text": "안녕!"}
{"type": "wifi_config", "ssid": "MyWiFi", "password": "xxx"}

← 라즈베리파이에서 앱으로:
{"type": "chat_response", "text": "안녕! 반가워~", "emotion": "happy"}
{"type": "status", "state": "listening"}
{"type": "status", "state": "thinking"}
{"type": "status", "state": "speaking"}
{"type": "status", "state": "idle"}
{"type": "error", "message": "API 키가 유효하지 않습니다"}
{"type": "setting_ack", "key": "llm_model", "success": true}
```

### 10.4 블루투스 끊김 시 동작
- 메인 프로그램은 **독립 동작 유지**
- 음성 대화는 마지막 설정값으로 계속 작동
- ON/OFF 상태는 마지막 상태 유지
- 블루투스 재연결 시 현재 상태 동기화 전송

---

## 11. 설정 관리 상세 설계

### 11.1 settings.json 구조

```json
{
    "version": 1,

    "network": {
        "wifi_ssid": "",
        "wifi_password": ""
    },

    "api_keys": {
        "openrouter": "",
        "whisper": "",
        "supertone": ""
    },

    "llm": {
        "model": "anthropic/claude-3-haiku",
        "temperature": 0.8,
        "max_tokens": 500
    },

    "stt": {
        "language": "ko",
        "vad_aggressiveness": 2,
        "silence_threshold_ms": 800,
        "max_recording_seconds": 30
    },

    "tts": {
        "voice_id": "",
        "model": "sona_speech_2",
        "default_style": "neutral",
        "pitch_shift": 0,
        "pitch_variance": 1.0,
        "speed": 1.0
    },

    "character": {
        "name": "",
        "user_nickname": ""
    },

    "conversation": {
        "context_window_size": 20,
        "memory_extraction_interval": 5,
        "evolution_interval": 10,
        "silence_timeout_seconds": 60,
        "proactive_talk_min_delay": 30,
        "proactive_talk_max_delay": 120
    },

    "audio": {
        "input_device": "default",
        "output_device": "default",
        "sample_rate": 16000,
        "channels": 1
    },

    "bluetooth": {
        "device_name": "EmotionalChat",
        "auto_accept": true
    }
}
```

### 11.2 설정 변경 경로

**경로 1: 안드로이드 앱 (블루투스)**
```
앱에서 설정 변경
    → BT로 JSON 메시지 전송
    → 라즈베리파이 수신
    → settings.json 업데이트
    → 해당 모듈에 변경 알림
    → ACK 응답 전송
```

**경로 2: 직접 파일 편집**
```
SSH 또는 직접 접근
    → settings.json 파일 편집
    → 프로그램 재시작 (또는 SIGHUP 시그널로 리로드)
```

### 11.3 설정 파일 위치
```
/home/pi/emotional-chat/
├── config/
│   ├── settings.json         # 시스템 설정
│   ├── character.json        # 캐릭터 성격 (진화)
│   ├── persona.json          # 페르소나 (진화)
│   └── user_profile.json     # 사용자 프로필
├── data/
│   ├── conversation.db       # 대화 히스토리 (SQLite)
│   └── memories.db           # 장기 기억 (SQLite)
├── logs/
│   └── app.log               # 애플리케이션 로그
├── src/
│   └── ...                   # 소스 코드
└── main.py                   # 진입점
```

---

## 12. 안드로이드 앱 상세 설계

### 12.1 화면 구성

```
┌─────────────────────────┐
│     메인 화면             │
│                          │
│  ┌────────────────────┐  │
│  │   BT 연결 상태     │  │
│  │   [연결됨/끊김]     │  │
│  └────────────────────┘  │
│                          │
│  ┌────────┐ ┌────────┐  │
│  │ 채팅   │ │ 설정   │  │
│  │ 화면   │ │ 화면   │  │
│  └────────┘ └────────┘  │
│                          │
│  ┌────────────────────┐  │
│  │ 마이크 ON / OFF    │  │
│  │ [큰 토글 버튼]     │  │
│  └────────────────────┘  │
└─────────────────────────┘
```

### 12.2 채팅 화면
```
┌─────────────────────────┐
│  ◄ 채팅        캐릭터명  │
│─────────────────────────│
│                          │
│        ┌──────────┐     │
│        │ 안녕!    │     │ ← 캐릭터 말풍선 (왼쪽)
│        │ (happy)  │     │
│        └──────────┘     │
│                          │
│     ┌──────────┐        │
│     │ 안녕~    │        │ ← 사용자 말풍선 (오른쪽)
│     └──────────┘        │
│                          │
│        ┌──────────┐     │
│        │ 오늘     │     │
│        │ 기분이   │     │
│        │ 어때?    │     │
│        │ (curious)│     │
│        └──────────┘     │
│                          │
│─────────────────────────│
│ [메시지 입력...]  [전송] │
└─────────────────────────┘
```

### 12.3 설정 화면
```
┌─────────────────────────┐
│  ◄ 설정                  │
│─────────────────────────│
│                          │
│  ── 네트워크 ──          │
│  Wi-Fi SSID    [______]  │
│  Wi-Fi 비밀번호 [______] │
│                          │
│  ── 캐릭터 ──           │
│  캐릭터 이름   [______]  │
│  사용자 닉네임  [______]  │
│                          │
│  ── API 설정 ──          │
│  OpenRouter 키  [______]  │
│  LLM 모델     [선택 ▼]   │
│  Whisper API 키 [______]  │
│  Supertone 키   [______]  │
│  TTS 음성      [선택 ▼]   │
│                          │
│  ── 대화 설정 ──         │
│  침묵 시 말걸기  [ON/OFF] │
│  침묵 대기 시간  [60초 ▼] │
│  TTS 속도       [1.0 ━━] │
│  TTS 음높이     [0 ━━━━] │
│                          │
│  ── 오디오 ──           │
│  입력 장치     [선택 ▼]   │
│  출력 장치     [선택 ▼]   │
│                          │
│        [설정 저장]        │
└─────────────────────────┘
```

### 12.4 블루투스 연결 관리

```kotlin
// Android: BluetoothSocket (RFCOMM/SPP)
class BluetoothService {
    private val MY_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")

    fun connectToDevice(device: BluetoothDevice) {
        val socket = device.createRfcommSocketToServiceRecord(MY_UUID)
        socket.connect()
        // InputStream/OutputStream으로 JSON 메시지 교환
    }
}
```

**필요 Android 권한**:
```xml
<uses-permission android:name="android.permission.BLUETOOTH" />
<uses-permission android:name="android.permission.BLUETOOTH_ADMIN" />
<uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
<uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
<uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />
```

---

## 13. 오디오 I/O 상세 설계

### 13.1 USB 마이크 입력

```python
import sounddevice as sd
import numpy as np

# 설정
SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = 'int16'

# 녹음 스트림
stream = sd.InputStream(
    samplerate=SAMPLE_RATE,
    channels=CHANNELS,
    dtype=DTYPE,
    device=settings["audio"]["input_device"],
    blocksize=480,  # 30ms @ 16kHz
    callback=audio_callback
)
```

### 13.2 USB 스피커 출력

```python
# 오디오 재생
def play_audio(audio_data: bytes, sample_rate: int = 24000):
    """TTS 결과 오디오를 스피커로 재생"""
    audio_array = np.frombuffer(audio_data, dtype=np.int16)
    sd.play(audio_array, samplerate=sample_rate,
            device=settings["audio"]["output_device"])
    sd.wait()  # 재생 완료까지 대기
```

### 13.3 오디오 장치 자동 감지
```python
def list_audio_devices():
    """사용 가능한 USB 오디오 장치 목록"""
    devices = sd.query_devices()
    input_devices = [d for d in devices if d['max_input_channels'] > 0]
    output_devices = [d for d in devices if d['max_output_channels'] > 0]
    return input_devices, output_devices
```

---

## 14. 2GB RAM 최적화 전략

### 14.1 메모리 사용량 예상

| 구성 요소 | 예상 메모리 |
|-----------|------------|
| Raspberry Pi OS (Lite) | ~200MB |
| Python 인터프리터 | ~30MB |
| 메인 프로그램 | ~50MB |
| PyAudio/sounddevice | ~10MB |
| SQLite | ~5MB |
| 네트워크 버퍼 | ~20MB |
| **합계** | **~315MB** |
| **여유 메모리** | **~1.7GB** |

### 14.2 최적화 원칙

1. **모든 AI 처리는 클라우드**: LLM, STT, TTS 모두 API 호출 → 로컬 GPU/메모리 부담 없음
2. **SQLite 사용**: ChromaDB, PostgreSQL 등 무거운 DB 대신 경량 SQLite
3. **단일 프로세스**: 멀티프로세스 대신 asyncio 기반 비동기 처리
4. **오디오 버퍼 제한**: 최대 30초 녹음 버퍼, 즉시 API 전송 후 해제
5. **JSON 파일 기반 설정**: 추가 설정 서버/DB 불필요
6. **의존성 최소화**: 꼭 필요한 라이브러리만 설치
7. **Swap 설정**: 512MB~1GB swap 파일 구성 (보험)
8. **로그 로테이션**: 로그 파일 크기 제한 (10MB 로테이션)

### 14.3 OS 최적화 권장

```bash
# Raspberry Pi OS Lite 사용 (데스크탑 환경 없음)
# GPU 메모리 최소화
echo "gpu_mem=16" | sudo tee -a /boot/config.txt

# Swap 설정 (보험)
sudo dphys-swapfile swapoff
sudo sed -i 's/CONF_SWAPSIZE=100/CONF_SWAPSIZE=512/' /etc/dphys-swapfile
sudo dphys-swapfile setup
sudo dphys-swapfile swapon
```

---

## 15. 프로젝트 디렉토리 구조

```
emotional-chat/
├── main.py                          # 진입점
├── requirements.txt                 # Python 의존성
├── setup.sh                         # 초기 설정 스크립트
│
├── config/                          # 설정 파일 (JSON)
│   ├── settings.json                # 시스템 설정
│   ├── character.json               # 캐릭터 성격 (진화)
│   ├── persona.json                 # 페르소나 (진화)
│   └── user_profile.json            # 사용자 프로필
│
├── data/                            # 데이터 저장소
│   ├── conversation.db              # 대화 히스토리 (SQLite)
│   └── memories.db                  # 장기 기억 (SQLite)
│
├── logs/                            # 로그
│   └── app.log
│
├── src/                             # 소스 코드
│   ├── __init__.py
│   │
│   ├── core/                        # 핵심 모듈
│   │   ├── __init__.py
│   │   ├── app.py                   # 애플리케이션 메인 루프
│   │   ├── config.py                # 설정 관리
│   │   └── events.py                # 이벤트 시스템
│   │
│   ├── audio/                       # 오디오 처리
│   │   ├── __init__.py
│   │   ├── recorder.py              # 마이크 녹음 + VAD
│   │   └── player.py                # 스피커 재생
│   │
│   ├── speech/                      # STT/TTS
│   │   ├── __init__.py
│   │   ├── stt_whisper.py           # OpenAI Whisper STT
│   │   └── tts_supertone.py         # Supertone Play TTS
│   │
│   ├── llm/                         # LLM 대화 엔진
│   │   ├── __init__.py
│   │   ├── engine.py                # 대화 엔진 (OpenRouter)
│   │   ├── prompts.py               # 프롬프트 빌더
│   │   └── response_parser.py       # 응답 파싱 (텍스트+감정)
│   │
│   ├── memory/                      # 메모리 관리
│   │   ├── __init__.py
│   │   ├── short_term.py            # 단기 기억 (대화 히스토리)
│   │   ├── long_term.py             # 장기 기억 (SQLite)
│   │   └── user_profile.py          # 사용자 프로필 관리
│   │
│   ├── character/                   # 캐릭터 시스템
│   │   ├── __init__.py
│   │   ├── character.py             # 캐릭터 성격 관리
│   │   ├── persona.py               # 페르소나 관리
│   │   ├── evolution.py             # 진화 엔진
│   │   └── proactive.py             # 선제 대화 (침묵 시 말걸기)
│   │
│   └── bluetooth/                   # 블루투스 통신
│       ├── __init__.py
│       ├── server.py                # RFCOMM 서버
│       ├── protocol.py              # 메시지 프로토콜
│       └── handler.py               # 메시지 핸들러
│
├── android/                         # 안드로이드 앱 프로젝트
│   ├── app/
│   │   └── src/main/
│   │       ├── java/com/emotionalchat/
│   │       │   ├── MainActivity.kt
│   │       │   ├── ui/
│   │       │   │   ├── theme/
│   │       │   │   ├── screens/
│   │       │   │   │   ├── MainScreen.kt
│   │       │   │   │   ├── ChatScreen.kt
│   │       │   │   │   └── SettingsScreen.kt
│   │       │   │   └── components/
│   │       │   │       ├── ChatBubble.kt
│   │       │   │       ├── MicToggle.kt
│   │       │   │       └── ConnectionStatus.kt
│   │       │   ├── bluetooth/
│   │       │   │   ├── BluetoothService.kt
│   │       │   │   └── MessageProtocol.kt
│   │       │   ├── data/
│   │       │   │   ├── Settings.kt
│   │       │   │   └── ChatMessage.kt
│   │       │   └── viewmodel/
│   │       │       ├── ChatViewModel.kt
│   │       │       └── SettingsViewModel.kt
│   │       ├── res/
│   │       └── AndroidManifest.xml
│   ├── build.gradle.kts
│   └── settings.gradle.kts
│
├── systemd/                         # systemd 서비스 파일
│   ├── emotional-chat.service       # 메인 프로그램 서비스
│   └── rfcomm.service               # RFCOMM 서비스
│
└── docs/                            # 문서
    └── plans/
        └── 2026-03-02-emotional-character-chat-service-design.md
```

---

## 16. 의존성 목록

### 16.1 Python (requirements.txt)
```
# LLM / AI
langchain>=0.3
langchain-openrouter>=0.1
langgraph>=0.2
langgraph-checkpoint-sqlite>=0.1
openai>=1.0           # Whisper API

# 오디오
sounddevice>=0.4
numpy>=1.24
webrtcvad>=2.0.10     # VAD (C 확장, 경량)

# 블루투스
pybluez>=0.23         # 또는 btfpy

# HTTP
requests>=2.31
httpx>=0.25           # 비동기 HTTP (선택)

# 기타
python-dotenv>=1.0
```

### 16.2 시스템 패키지 (apt)
```bash
sudo apt-get install -y \
    bluetooth bluez blueman \
    python3-pip python3-venv \
    portaudio19-dev \
    libasound2-dev \
    libatlas-base-dev
```

### 16.3 Android (build.gradle)
```kotlin
dependencies {
    // Jetpack Compose
    implementation("androidx.compose.ui:ui:1.6+")
    implementation("androidx.compose.material3:material3:1.2+")
    implementation("androidx.activity:activity-compose:1.8+")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.7+")
    implementation("androidx.navigation:navigation-compose:2.7+")

    // JSON
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6+")

    // Coroutines
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7+")
}
```

---

## 17. 보안 고려사항

### 17.1 API 키 관리
- API 키는 settings.json에 저장되나, 파일 권한을 600으로 제한
- 블루투스로 전송 시 RFCOMM은 페어링된 기기만 접근 가능
- API 키는 로그에 출력하지 않음 (마스킹 처리)

### 17.2 블루투스 보안
- 페어링 필수 (인증된 기기만 연결)
- RFCOMM은 암호화된 연결 지원
- 설정에서 auto_accept 비활성화 가능 (수동 페어링 승인)

### 17.3 네트워크 보안
- 모든 API 호출은 HTTPS
- Wi-Fi 비밀번호는 settings.json에 평문 저장 (로컬 전용이므로 허용)
- 외부에서 라즈베리파이로의 인바운드 연결은 차단 권장

---

## 18. 에러 처리 전략

### 18.1 API 호출 실패
| 상황 | 대응 |
|------|------|
| Whisper API 실패 | 재시도 1회 → 실패 시 "잘 못 들었어, 다시 말해줘" TTS 재생 |
| OpenRouter API 실패 | 재시도 1회 → 실패 시 "잠깐, 생각이 안 나..." TTS 재생 |
| Supertone API 실패 | 재시도 1회 → 실패 시 로그만 기록 (음성 없이 텍스트만 앱에 전송) |
| 인터넷 끊김 | 주기적 연결 체크 → "인터넷이 끊어진 것 같아" 상태 알림 |

### 18.2 하드웨어 오류
| 상황 | 대응 |
|------|------|
| USB 마이크 분리 | 오디오 장치 재탐색 → 실패 시 앱에 알림 |
| USB 스피커 분리 | 오디오 장치 재탐색 → 실패 시 앱에 알림 |
| 블루투스 끊김 | 독립 동작 유지, 재연결 시 상태 동기화 |

### 18.3 로깅
```python
import logging
from logging.handlers import RotatingFileHandler

handler = RotatingFileHandler(
    'logs/app.log',
    maxBytes=10*1024*1024,  # 10MB
    backupCount=3
)
logging.basicConfig(
    level=logging.INFO,
    handlers=[handler],
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
```

---

## 19. 향후 확장 가능성

본 설계에서는 YAGNI 원칙에 따라 제외하지만, 향후 추가 가능한 기능:

1. **Supertonic (온디바이스 TTS)**: 인터넷 없이도 TTS 가능 (오프라인 폴백)
2. **ChromaDB 벡터 메모리**: RAM 여유 있는 환경에서 시맨틱 검색 추가
3. **다국어 지원**: STT/TTS 언어 설정 확장
4. **복수 사용자**: 음성 인식으로 사용자 구분 (화자 인식)
5. **감정 LED**: GPIO 연동으로 감정에 따른 LED 색상 변화
6. **표정 디스플레이**: 소형 LCD로 캐릭터 표정 표시
7. **Wake Word**: 오프라인 호출어 감지 (Porcupine 등)
8. **OTA 업데이트**: 안드로이드 앱에서 메인 프로그램 업데이트

---

## 20. 개발 우선순위

### Phase 1: 코어 기능 (MVP)
1. 설정 파일 시스템 (settings.json, character.json, persona.json)
2. OpenRouter LLM 연동 (기본 대화)
3. Whisper STT 연동 (음성→텍스트)
4. Supertone TTS 연동 (텍스트→음성)
5. 오디오 입출력 (USB 마이크/스피커)
6. VAD (음성 활동 감지)
7. 기본 대화 루프 (턴제)

### Phase 2: 메모리 & 캐릭터
8. 단기 기억 (대화 히스토리 영구 저장)
9. 장기 기억 (핵심 정보 추출/저장)
10. 캐릭터 진화 엔진
11. 선제 대화 (침묵 시 말걸기)

### Phase 3: 블루투스 & 앱
12. RFCOMM 블루투스 서버
13. 안드로이드 앱: BT 연결 관리
14. 안드로이드 앱: 설정 화면
15. 안드로이드 앱: 텍스트 채팅 화면
16. 안드로이드 앱: 마이크 ON/OFF 토글

### Phase 4: 안정화
17. 에러 처리 강화
18. 2GB RAM 최적화 테스트
19. systemd 서비스 등록 (부팅 시 자동 시작)
20. 로깅 및 모니터링

---

## 부록 A: 한국어 STT API 벤치마크 (참고)

| API | 평균 CER(%) | 비고 |
|-----|-----------|------|
| Naver ClovaSpeech | 7.52% | 한국어 최고 성능 |
| ETRI | 10.19% | |
| Azure batch STT | 10.88% | |
| AWS Transcribe | 11.11% | |
| **OpenAI Whisper** | **11.39%** | **선택됨** |
| Google Cloud STT v2 | 11.50% | |
| Deepgram (nova-2) | 21.02% | |

출처: https://github.com/rtzr/Awesome-Korean-Speech-Recognition

## 부록 B: 한국어 TTS API 비교 (참고)

| API | 한국어 품질 | 감정 표현 | 가격 |
|-----|-----------|-----------|------|
| **Supertone Play** | **최고** | **우수** | **$2.99~/월** (**선택됨**) |
| 네이버 CLOVA Voice | 최고 | 우수 | 9만원~/월 |
| Google Cloud TTS | 좋음 | 보통 | $16/1M chars |
| ElevenLabs | 좋음 | 최고 | 구독제, 느림 |
| Amazon Polly | 보통 | 낮음 | $16/1M chars |
| Typecast | 최고 | 최고 | 비쌈 |

## 부록 C: 확정된 기술 선택 요약

| 항목 | 선택 | 선택 이유 |
|------|------|-----------|
| 메인 보드 | Raspberry Pi 4, 2GB | 사용자 지정 |
| 메인 언어 | Python | LangChain/오디오/BT 생태계 최고 |
| 앱 개발 | Kotlin + Jetpack Compose | Google 공식 권장 |
| LLM | OpenRouter | 300+ 모델, 단일 API |
| STT | OpenAI Whisper API | 검증된 성능, 저렴, 안정적 |
| TTS | Supertone Play API | 한국어 전문, 감정 표현, 합리적 가격 |
| 메모리 DB | SQLite | 경량, ARM 호환, 2GB RAM 적합 |
| 블루투스 | RFCOMM/SPP | 양방향 스트리밍, 안드로이드 호환 |
| 설정 포맷 | JSON | 보편적, Python/Kotlin 네이티브 지원 |
