# 감성형 캐릭터 채팅 서비스

라즈베리파이에서 실행되는 AI 기반 감성형 채팅 서비스입니다.
안드로이드 앱(블루투스 RFCOMM)과 연결하여 대화하며, 캐릭터가 사용자와의 대화를 통해 점진적으로 진화합니다.

---

## 목차

1. [기능 개요](#기능-개요)
2. [시스템 구성](#시스템-구성)
3. [설치 방법](#설치-방법)
4. [설정 방법](#설정-방법)
5. [실행 방법](#실행-방법)
6. [systemd 서비스 등록](#systemd-서비스-등록)
7. [터미널 대시보드](#터미널-대시보드)
8. [블루투스 연결 방법](#블루투스-연결-방법)
9. [앱에서 설정 변경](#앱에서-설정-변경)
10. [로그 확인](#로그-확인)
11. [파일 구조](#파일-구조)
12. [문제 해결](#문제-해결)

---

## 기능 개요

| 기능 | 설명 |
|------|------|
| **AI 감성 대화** | OpenRouter를 통한 LLM 호출, 감정(emotion) 정보 포함 응답 |
| **캐릭터 진화** | N턴마다 대화 분석 → 성격 traits 점진적 변화 |
| **장기 기억** | LangMem으로 사용자 정보 추출 → SQLite에 영구 저장 |
| **선제 대화** | 일정 시간 침묵 시 캐릭터가 먼저 말을 걸음 |
| **블루투스 연결** | RFCOMM/SPP 프로토콜로 안드로이드 앱과 통신 |
| **Wi-Fi 제어** | 안드로이드 앱에서 라즈베리파이의 Wi-Fi 연결/변경 |
| **Heartbeat** | 30초 간격 ping/pong으로 연결 상태 모니터링 |
| **터미널 대시보드** | Rich 기반 실시간 상태 모니터링 (4패널 고정 레이아웃) |
| **앱 설정 제어** | 블루투스 제외 전체 설정을 앱에서 실시간 변경 |

---

## 시스템 구성

```
안드로이드 앱
    │
    │ 블루투스 RFCOMM
    │
    ▼
라즈베리파이 (이 프로그램)
    ├── BluetoothServer  ← 연결/수신/heartbeat
    ├── MessageHandler   ← 메시지 타입별 라우팅
    ├── LLMEngine        ← OpenRouter API 호출
    ├── ShortTermMemory  ← 대화 히스토리 (deque)
    ├── LongTermMemory   ← SQLite 장기 기억
    ├── CharacterManager ← 캐릭터 설정/진화 로그
    ├── PersonaManager   ← 페르소나 설정
    ├── EvolutionEngine  ← 캐릭터 자동 진화
    ├── ProactiveEngine  ← 선제 대화 타이머
    └── Dashboard        ← 터미널 실시간 모니터링
```

---

## 설치 방법

### 필수 요구사항

- Raspberry Pi 4 (또는 호환 Linux, DietPi 포함)
- Python 3.11 이상
- 블루투스 어댑터 (RPi 내장)
- OpenRouter API 키
- **root 권한** (블루투스/Wi-Fi 제어에 필요)

### 방법 1: 올인원 설치 및 실행 (권장)

모든 의존성 설치부터 프로그램 실행까지 한 번에 수행합니다.

```bash
cd /home/ubuntu/first/emotional-chat
sudo bash tools/setup-and-run.sh
```

이 스크립트가 자동으로 수행하는 작업:
1. 블루투스 시스템 패키지 설치 (`libbluetooth-dev`, `bluez` 등)
2. RFCOMM 커널 모듈 로드 + 부팅 시 자동 로드 등록
3. BlueZ 서비스 시작 + SDP 호환 모드 + 자동 페어링 설정
4. Python 패키지 시스템 전역 설치
5. 기존 실행 중인 프로세스 정리
6. `main.py` 실행

### 방법 2: 단계별 수동 설치

#### 1단계: 블루투스 의존성 설치

```bash
sudo bash tools/install_bluetooth.sh
```

블루투스 시스템 패키지, RFCOMM 모듈, BlueZ SDP 호환 모드, PyBluez, sudoers 설정을 일괄 설치합니다.

#### 2단계: Python 패키지 설치 (시스템 전역)

이 프로그램은 root 권한으로 실행되므로, Python 패키지를 **시스템 전역**에 설치해야 합니다.

```bash
sudo python3 -m pip install --break-system-packages -r requirements.txt
```

> **주의:** `pip install`(sudo 없이)로 설치하면 사용자 로컬(`~/.local/`)에만 설치되어 `sudo python3` 실행 시 모듈을 찾지 못합니다.

**주요 의존성:**
- `langchain`, `langchain-openai`, `langmem` — LLM 및 메모리 관리
- `openai` — OpenRouter API 클라이언트
- `rich` — 터미널 대시보드
- `PyBluez` — 블루투스 RFCOMM 통신

---

## 설정 방법

### 1. settings.json 설정

```bash
nano /home/ubuntu/first/emotional-chat/config/settings.json
```

**필수 입력 항목:**

```json
{
  "api_keys": {
    "openrouter": "sk-or-v1-여기에_OpenRouter_API_키_입력"
  },
  "llm": {
    "model": "google/gemini-2.5-flash-lite"
  },
  "character": {
    "name": "미유",
    "user_nickname": "사용자"
  }
}
```

> **OpenRouter API 키 발급:** https://openrouter.ai 에서 회원가입 후 발급

**전체 설정 항목:**

| 섹션 | 키 | 설명 | 기본값 |
|------|----|------|--------|
| `api_keys` | `openrouter` | OpenRouter API 키 (필수) | — |
| `llm` | `model` | 사용할 LLM 모델 | `anthropic/claude-3-haiku` |
| `llm` | `temperature` | 창의성 (0.0~1.0) | `0.8` |
| `llm` | `max_tokens` | 최대 응답 토큰 수 | `500` |
| `character` | `name` | 캐릭터 이름 | — |
| `character` | `user_nickname` | 사용자 호칭 | — |
| `conversation` | `context_window_size` | 단기 기억 대화 수 | `20` |
| `conversation` | `memory_extraction_interval` | 기억 추출 주기 (턴) | `5` |
| `conversation` | `evolution_interval` | 캐릭터 진화 주기 (턴) | `10` |
| `conversation` | `silence_timeout_seconds` | 선제 대화 침묵 시간 (초) | `60` |
| `bluetooth` | `device_name` | 블루투스 장치 이름 | `EmotionalChat` |

### 2. character.json 설정

```bash
nano /home/ubuntu/first/emotional-chat/config/character.json
```

```json
{
  "version": 1,
  "name": "미유",
  "traits": {
    "warmth": 0.7,
    "energy": 0.6,
    "humor": 0.5,
    "empathy": 0.8,
    "curiosity": 0.7,
    "assertiveness": 0.4
  },
  "speech_style": {
    "formality": 0.3,
    "verbosity": 0.5,
    "emotionality": 0.7
  },
  "interests": [],
  "quirks": [],
  "evolution_log": []
}
```

---

## 실행 방법

> **중요:** 이 프로그램은 블루투스/Wi-Fi 제어를 위해 **root 권한**이 필요합니다.

### 올인원 실행 (설치 + 실행)

처음 실행하거나, 환경이 완전히 준비되지 않은 경우:

```bash
sudo bash tools/setup-and-run.sh
```

### 일반 실행

환경이 이미 준비된 경우:

```bash
cd /home/ubuntu/first/emotional-chat
sudo python3 main.py
```

### 런처 스크립트 실행

블루투스 환경을 먼저 준비한 후 프로그램을 실행합니다:

```bash
bash tools/start.sh
```

> `start.sh`는 RFCOMM 모듈 로드, BlueZ 데몬 시작, HCI 어댑터 활성화를 수행한 후 `sudo python3 main.py`를 실행합니다.

### 백그라운드 실행 (SSH 세션 종료 후에도 유지)

```bash
sudo nohup python3 main.py > /tmp/emotional-chat.log 2>&1 &
echo "PID: $!"
```

### 서비스 종료

```bash
# 포그라운드 실행 중: Ctrl+C
# 백그라운드 실행 중:
sudo kill $(pgrep -f "python3 main.py")
```

### 시작 확인

서버가 정상 시작되면 터미널 대시보드가 표시되고, 로그에 아래 메시지가 기록됩니다:

```
[INFO] src.bluetooth.server: RFCOMM 서버 시작: port=X
[INFO] src.core.orchestrator: 선제 대화 엔진 시작
[INFO] emotional-chat: 서비스 준비 완료! 블루투스 연결을 기다립니다...
```

---

## systemd 서비스 등록

부팅 시 자동으로 프로그램을 시작하려면 systemd 서비스를 등록합니다.

### 서비스 설치

```bash
sudo bash tools/install-service.sh
```

### 서비스 관리 명령

```bash
# 서비스 시작
sudo systemctl start emotional-chat

# 서비스 중지
sudo systemctl stop emotional-chat

# 서비스 상태 확인
sudo systemctl status emotional-chat

# 실시간 로그 확인
journalctl -u emotional-chat -f

# 부팅 시 자동 시작 비활성화
sudo systemctl disable emotional-chat
```

> systemd 서비스는 root 권한으로 실행되며, 시작 전 RFCOMM 커널 모듈을 자동으로 로드합니다.

---

## 터미널 대시보드

서비스 실행 시 터미널에 4패널 실시간 대시보드가 표시됩니다.

```
┌─────────── 감성형 캐릭터 채팅 서비스 ─────────────────────────────┐
│ 상태: ● 대기 중    BT: ◆ 연결 대기    캐릭터: 미유    턴: 0  기억: 0개 │
├─────────── 현재 설정 ─────────────────────────────────────────────┤
│ 모델    google/gemini-2.5-flash-lite   캐릭터    미유              │
│ TTS속도 1.0                            닉네임    사용자            │
│ 침묵    60초                           선제대화  True              │
├─────────── 최근 대화 ─────────────────────────────────────────────┤
│ ● 안녕! 나는 홍길동이야                                            │
│ ● [happy] 안녕 홍길동아! 반가워~                                     │
├─────────── 시스템 로그 ────────────────────────────────────────────┤
│ 14:30:01 RFCOMM 서버 시작                                         │
│ 14:30:05 클라이언트 연결: XX:XX:XX:XX:XX:XX                        │
│ 14:31:22 기억 추출 완료: 3개 저장                                  │
└───────────────────────────────────────────────────────────────────┘
```

**패널 설명:**

| 패널 | 내용 |
|------|------|
| **헤더** | 서비스 상태(idle/thinking/...), BT 연결 상태, 캐릭터명, 누적 턴/기억 수 |
| **현재 설정** | LLM 모델, 캐릭터, TTS 속도, 닉네임, 침묵 타임아웃, 선제 대화 활성화 |
| **최근 대화** | 최신 8개 대화 (파랑=사용자, 보라=어시스턴트) |
| **시스템 로그** | 최신 12개 로그 (INFO=흰, WARNING=노랑, ERROR=빨강) |

---

## 블루투스 연결 방법

### 안드로이드 앱에서 연결

1. 스마트폰 설정 → 블루투스 → 새 기기 검색
2. `EmotionalChat` 장치 선택 (settings.json의 `bluetooth.device_name`)
3. 페어링 수락 (PIN 없이 자동 페어링)
4. 앱에서 RFCOMM SPP 프로파일로 연결

### Heartbeat (연결 안정성)

연결 후 서버는 30초마다 `ping`을 전송합니다.
앱이 `pong`으로 응답하지 않으면 3회(90초) 후 자동 연결 해제 및 재연결 대기 상태로 복귀합니다.

**앱 구현 요구사항:**
```json
// 서버 → 앱 (ping)
{"type": "ping"}

// 앱 → 서버 (pong)
{"type": "pong"}
```

---

## 앱에서 설정 변경

앱은 블루투스로 `setting` 메시지를 전송하여 실행 중인 서비스의 설정을 즉시 변경할 수 있습니다.

### 설정 변경 요청

```json
{"type": "setting", "key": "설정키", "value": "값"}
```

### 설정 변경 응답

```json
{"type": "setting_ack", "key": "설정키", "success": true, "message": ""}
```

### 변경 가능한 설정 키 목록

| 키 | 설명 | 타입 | 예시 |
|----|------|------|------|
| `openrouter_api_key` | OpenRouter API 키 | string | `"sk-or-v1-..."` |
| `llm_model` | LLM 모델 | string | `"google/gemini-2.5-flash-lite"` |
| `llm_temperature` | LLM 창의성 (0.0~1.0) | float | `"0.8"` |
| `llm_max_tokens` | 최대 응답 토큰 | int | `"500"` |
| `character_name` | 캐릭터 이름 | string | `"미유"` |
| `user_nickname` | 사용자 호칭 | string | `"홍길동"` |
| `tts_speed` | TTS 재생 속도 | float | `"1.2"` |
| `tts_pitch_shift` | TTS 음정 조절 | int | `"2"` |
| `stt_language` | STT 인식 언어 | string | `"ko"` |
| `silence_timeout` | 선제 대화 침묵 시간(초) | int | `"60"` |
| `proactive_talk_enabled` | 선제 대화 활성화 | bool | `"true"` |
| `proactive_talk_min_delay` | 선제 대화 최소 지연(초) | int | `"30"` |
| `proactive_talk_max_delay` | 선제 대화 최대 지연(초) | int | `"120"` |
| `context_window_size` | 단기 기억 대화 수 | int | `"20"` |
| `memory_extraction_interval` | 기억 추출 주기(턴) | int | `"5"` |
| `evolution_interval` | 캐릭터 진화 주기(턴) | int | `"10"` |

### 메시지 프로토콜 전체 목록

| 메시지 타입 | 방향 | 설명 |
|------------|------|------|
| `chat` | 앱→서버 | 텍스트 채팅 전송 |
| `chat_response` | 서버→앱 | AI 응답 (text, emotion 포함) |
| `setting` | 앱→서버 | 설정 변경 요청 |
| `setting_ack` | 서버→앱 | 설정 변경 결과 |
| `settings_request` | 앱→서버 | 전체 설정 조회 요청 |
| `settings_response` | 서버→앱 | 전체 설정 응답 |
| `status_request` | 앱→서버 | 현재 상태 조회 |
| `status` | 서버→앱 | 현재 상태 응답 |
| `mic_control` | 앱→서버 | 마이크 on/off |
| `wifi_config` | 앱→서버 | Wi-Fi 설정 변경 |
| `ping` | 서버→앱 | heartbeat 핑 |
| `pong` | 앱→서버 | heartbeat 퐁 응답 |

### chat_response 형식

```json
{
  "type": "chat_response",
  "text": "안녕! 오늘 뭐 했어?",
  "emotion": "happy"
}
```

**emotion 값:** `neutral`, `happy`, `sad`, `angry`, `surprised`, `worried`

---

## 로그 확인

### 로그 파일 구조

자정마다 새 파일로 롤링되며 **30일치**가 보관됩니다.

```
logs/
├── app.log               # 당일 활성 로그
├── app.log.2026-03-03    # 3월 3일 로그
├── app.log.2026-03-02    # 3월 2일 로그
└── ...                   # 최대 30일치 보관 (31일째 자동 삭제)
```

### 실시간 로그 스트리밍

```bash
tail -f /home/ubuntu/first/emotional-chat/logs/app.log
```

### 특정 날짜 로그 확인

```bash
# 특정 날짜 로그 확인
cat logs/app.log.2026-03-03

# 특정 날짜 에러 확인
grep "ERROR" logs/app.log.2026-03-03

# 전체 날짜 합쳐서 에러 검색
grep -h "ERROR" logs/app.log* | sort
```

### 중요 로그 필터링

```bash
# 에러만 보기
grep -i "ERROR\|Exception" logs/app.log

# 기억 추출 확인
grep "기억 추출" logs/app.log

# 캐릭터 진화 확인
grep "캐릭터 진화" logs/app.log

# BT 연결/해제 확인
grep "클라이언트 연결" logs/app.log

# heartbeat 확인
grep -i "heartbeat\|pong" logs/app.log
```

### 장기 기억 DB 직접 확인

```bash
sqlite3 /home/ubuntu/first/emotional-chat/data/memory.db \
  "SELECT category, content, importance FROM memories ORDER BY id DESC LIMIT 20;"
```

---

## 파일 구조

```
emotional-chat/
├── main.py                    # 메인 진입점
├── requirements.txt           # Python 의존성
├── README.md                  # 이 문서
├── .gitignore
│
├── config/                    # 설정 파일 (직접 편집)
│   ├── settings.json          # 전체 서비스 설정
│   ├── character.json         # 캐릭터 성격/진화 로그
│   └── persona.json           # 페르소나 (말투, 배경)
│
├── data/                      # 런타임 생성 (git 미추적)
│   └── memory.db              # 장기 기억 SQLite DB
│
├── logs/                      # 로그 파일 (git 미추적)
│   └── app.log                # 서비스 실행 로그
│
├── src/
│   ├── bluetooth/
│   │   ├── server.py          # RFCOMM 서버 + heartbeat + preflight
│   │   ├── handler.py         # 메시지 타입별 핸들러
│   │   └── protocol.py        # 메시지 인코딩/디코딩
│   │
│   ├── core/
│   │   ├── orchestrator.py    # 전체 모듈 통합 조율 + BT 재시도
│   │   ├── config.py          # 설정 파일 관리
│   │   ├── events.py          # EventBus (pub/sub)
│   │   └── app.py             # AppState 관리
│   │
│   ├── llm/
│   │   ├── engine.py          # OpenRouter LLM 호출
│   │   ├── prompts.py         # 시스템 프롬프트 빌더
│   │   └── response_parser.py # LLM 응답 파싱
│   │
│   ├── memory/
│   │   ├── short_term.py      # 단기 기억 (deque)
│   │   ├── long_term.py       # 장기 기억 (SQLite)
│   │   └── user_profile.py    # 사용자 프로필
│   │
│   ├── character/
│   │   ├── character.py       # 캐릭터 데이터 관리
│   │   ├── persona.py         # 페르소나 관리
│   │   ├── evolution.py       # 캐릭터 자동 진화 엔진
│   │   └── proactive.py       # 선제 대화 타이머
│   │
│   └── ui/
│       └── dashboard.py       # Rich 터미널 대시보드
│
└── tools/
    ├── setup-and-run.sh       # 올인원 설치 + 실행 스크립트
    ├── start.sh               # BT 환경 준비 + 프로그램 실행
    ├── install_bluetooth.sh   # 블루투스 의존성 설치 스크립트
    ├── install-service.sh     # systemd 서비스 등록 스크립트
    └── emotional-chat.service # systemd 서비스 파일
```

---

## 문제 해결

### 프로그램이 시작되지 않는 경우

**증상:** `ModuleNotFoundError: No module named 'langmem'`
**원인:** `sudo python3` 실행 시 사용자 로컬 패키지를 찾지 못함
**해결:**
```bash
sudo python3 -m pip install --break-system-packages -r requirements.txt
```

**증상:** `OpenRouter API 키가 설정되지 않았습니다!`
**해결:** `config/settings.json`의 `api_keys.openrouter`에 API 키 입력

**증상:** `_bluetooth.error: (93, 'Protocol not supported')`
**원인:** RFCOMM 커널 모듈이 로드되지 않음
**해결:**
```bash
# 올인원 스크립트로 모든 환경 준비 + 실행
sudo bash tools/setup-and-run.sh

# 또는 수동으로 모듈 로드 후 실행
sudo modprobe rfcomm
sudo python3 main.py
```

### 블루투스 연결이 안 되는 경우

```bash
# 블루투스 서비스 상태 확인
sudo systemctl status bluetooth

# 블루투스 인터페이스 확인
hciconfig

# 블루투스 환경 전체 재설정
sudo bash tools/install_bluetooth.sh
```

### 10회 재시도 후 프로그램이 종료되는 경우

프로그램은 블루투스 시작에 실패하면 10초 간격으로 최대 10회 재시도 후 종료됩니다.
이 경우 올인원 스크립트로 환경을 다시 준비하세요:

```bash
sudo bash tools/setup-and-run.sh
```

### 메모리 DB 초기화

```bash
rm -f data/memory.db
# 다음 실행 시 자동으로 재생성됩니다
```

### 로그에 ERROR가 계속 나오는 경우

```bash
# 최근 에러 로그 확인
grep "ERROR" logs/app.log | tail -20

# 전체 로그 초기화 후 재시작
rm -f logs/app.log
sudo python3 main.py
```
