# LLM_PP_PROJECT

Last updated: 2026-12-20

라즈베리파이에서 실행되는 감성형 캐릭터 채팅 서버(`emotional-chat/`)와, 블루투스 RFCOMM/SPP로 서버에 연결하는 Android 클라이언트(`android/`)로 구성된 프로젝트입니다. 서버는 LLM 대화·기억·음성 입출력·Wi-Fi 제어를 담당하고, 앱은 채팅·설정 변경·기억/비용 조회·마이크 제어를 제공합니다.

## 주요 기능

### 서버 (`emotional-chat/`, Python)

- **LLM 대화**: OpenRouter API를 LangChain `ChatOpenAI`로 호출해 감정 정보가 포함된 응답을 생성합니다 (`src/llm/engine.py`).
- **캐릭터/페르소나**: 캐릭터 traits·말투 설정, 대화에 따른 진화, 선제 대화 타이머를 관리합니다 (`src/character/`).
- **기억**: 단기 대화 히스토리와 SQLite 기반 장기 기억을 사용하며, 장기 기억 검색에 FTS5와 `sqlite-vec`를 활용합니다 (`src/memory/`).
- **음성 입출력**: `sounddevice`/`webrtcvad` 기반 입력과 OpenAI Whisper STT, Gemini TTS를 사용합니다 (`src/audio/`, `src/speech/`). Supertone TTS 구현도 포함되어 있습니다 (`src/speech/tts_supertone.py`).
- **블루투스 통신**: RFCOMM 서버, 30초 간격 ping/pong heartbeat, 메시지 핸들러, 이미지 전송 버퍼가 있습니다 (`src/bluetooth/`).
- **Wi-Fi 제어**: `wpa_cli`, `iw`, `dhclient`로 Wi-Fi 상태 조회·스캔·연결을 수행합니다 (`src/wifi/manager.py`).
- **비용 추적**: LLM/TTS/STT 사용량과 비용을 기록합니다 (`src/billing/`, `config/pricing.json`).
- **운영 지원**: Rich 기반 터미널 대시보드(`src/ui/dashboard.py`), 자정 롤링 로그(`logs/app.log`, 30일 보관), systemd 서비스 파일(`tools/emotional-chat.service`)이 있습니다.

### Android 앱 (`android/`, Kotlin)

- **구성**: Kotlin + Jetpack Compose(Material3), MVVM(ViewModel + StateFlow), `kotlinx.serialization` 기반 JSON 프로토콜(줄바꿈 `\n` 구분).
- **화면**: `device_selection` → `chat` ↔ `settings`, `memory`, `cost` (`navigation/NavGraph.kt`).
- **채팅**: 텍스트 전송, 이미지 첨부 전송(청크 스트리밍), 이전 대화 불러오기, 연결 상태/파이프라인 단계 표시.
- **마이크**: 서버 마이크 원격 ON/OFF와 Android 기기 마이크 스트리밍(16kHz PCM + RMS 기반 VAD)을 지원합니다 (`audio/AudioStreamManager.kt`).
- **설정/네트워크**: 서버 설정 조회·변경, Wi-Fi 스캔 및 연결 UI, 페어링 초기화.
- **기억/비용**: 저장된 기억·사용자 프로필 조회/삭제, 비용 통계 화면.
- **연결 안정성**: heartbeat `pong` 자동 응답, 지수 백오프 기반 자동 재연결.

## 사용법

### 서버 실행 (라즈베리파이)

`emotional-chat/config/settings.json`의 `api_keys.openrouter`(필수), `openai`, `gemini` 값을 먼저 채워야 합니다. 기본값은 빈 문자열이며, OpenRouter 키가 없으면 `main.py`는 설정 오류로 종료합니다.

```bash
cd emotional-chat

# 올인원 설치 + 실행 (블루투스 패키지/RFCOMM/BlueZ 설정 포함)
sudo bash tools/setup-and-run.sh

# 이미 환경이 준비된 경우
sudo python3 main.py
```

수동 설치와 Bluetooth 환경 준비 후 실행:

```bash
sudo python3 -m pip install --break-system-packages -r requirements.txt
sudo python3 main.py

# RFCOMM 모듈/BlueZ/HCI를 준비한 뒤 실행
bash tools/start.sh
```

systemd 서비스 등록:

```bash
sudo bash tools/install-service.sh
sudo systemctl start emotional-chat
sudo systemctl status emotional-chat
journalctl -u emotional-chat -f
```

라즈베리파이4 + DietPi에서 블루투스 펌웨어(`BCM4345C0.hcd`) 설치:

```bash
sudo bash tools/install_bluetooth_firmware.sh
```

서버 테스트:

```bash
cd emotional-chat
sudo python3 -m pytest tests/ -v
```

> 루트의 `test.sh`는 테스트 실행기가 아니라 DietPi 한글 로케일·폰트·`uim-byeoru` 입력기를 설정하는 스크립트입니다.

### Android 앱 빌드

```bash
cd android

# 디버그 APK 빌드 → app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleDebug

# 단위 테스트 (JUnit4, kotlinx-coroutines-test, Turbine)
./gradlew test
```

실기기 설치:

```bash
adb install app/build/outputs/apk/debug/app-debug.apk
```

## 저장소 구조

```text
.
├── android/             # Android 앱 (Kotlin, Jetpack Compose)
│   ├── app/src/main/    # UI, Bluetooth, audio, data 계층
│   ├── app/src/test/    # 단위 테스트
│   └── README.md        # Android 상세 문서
├── emotional-chat/      # Raspberry Pi 서버 (Python, asyncio)
│   ├── main.py          # 서버 진입점
│   ├── config/          # settings.json, character.json, persona.json, pricing.json
│   ├── src/             # audio, billing, bluetooth, character, core, llm, memory, speech, ui, wifi
│   ├── tests/           # pytest 테스트
│   ├── tools/           # 설치/실행 스크립트, systemd 서비스 파일
│   └── README.md        # 서버 상세 문서
├── docs/                # 분석·설계·계획·검증 문서 (analysis, plans, android-dev 등)
├── reports/             # 온보딩 UX 리뷰 보고서
├── tools/               # RPi 블루투스 펌웨어 설치 스크립트
├── .claude/             # Claude Code 명령어/스킬 설정
├── .serena/             # Serena 프로젝트 메모리
├── CLAUDE.md            # 저장소 작업 규칙
├── settings.json        # Claude Code 도구 설정
└── test.sh              # DietPi 한글 로케일/입력기 설정 스크립트
```

## 요구사항 및 주의사항

- **서버 권한**: Bluetooth RFCOMM 소켓과 Wi-Fi 설정 제어를 위해 root 권한(`sudo`)이 필요합니다.
- **서버 경로**: `emotional-chat/tools/emotional-chat.service`와 일부 문서/스크립트는 `/home/ubuntu/first/emotional-chat` 경로를 가정합니다. 다른 경로에 배치하면 서비스 파일의 `WorkingDirectory`/`ExecStart`를 수정해야 합니다.
- **Wi-Fi 환경**: `WifiManager`는 NetworkManager가 아닌 `ifupdown` + `wpa_supplicant` 환경(`wlan0`)을 기준으로 동작합니다.
- **Android 빌드 환경**: JDK 17+와 Android SDK가 필요합니다. `app/build.gradle.kts` 기준 `minSdk = 26`, `targetSdk = 34`, `compileSdk = 34`, Java/Kotlin target은 11이며, Gradle wrapper는 8.10.2, AGP는 8.7.3, Kotlin은 2.0.21입니다.
- **API 키**: 저장소의 API 키 항목은 비어 있습니다. 실제 키를 커밋하지 말고 `emotional-chat/config/settings.json`에만 입력하세요.
- **문서 시점 차이**: `android/README.md`, `emotional-chat/README.md`와 `docs/` 문서는 작성 시점 기준이므로 현재 코드/설정과 일부 차이가 있을 수 있습니다(예: `build.gradle.kts`의 SDK 버전, `requirements.txt`의 패키지 구성). 현재 값은 코드와 설정 파일을 기준으로 확인하세요.
- **라이선스**: 저장소 루트에 별도 `LICENSE` 파일은 포함되어 있지 않습니다.
