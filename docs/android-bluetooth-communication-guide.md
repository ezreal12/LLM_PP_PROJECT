# Android 앱 블루투스 통신 구조 및 프로토콜 가이드

> **문서 목적**: RPi 디바이스 담당자가 Android 앱의 블루투스 통신 구조를 이해하고, 연동 및 디버깅에 활용할 수 있는 기술 가이드입니다.

---

## 목차

1. [통신 개요](#1-통신-개요)
2. [Android 앱 아키텍처](#2-android-앱-아키텍처)
3. [연결 흐름](#3-연결-흐름)
4. [메시지 전송 흐름](#4-메시지-전송-흐름)
5. [메시지 수신 흐름](#5-메시지-수신-흐름)
6. [메시지 프로토콜 상세](#6-메시지-프로토콜-상세)
7. [Heartbeat 메커니즘](#7-heartbeat-메커니즘)
8. [재연결 메커니즘](#8-재연결-메커니즘)
9. [로그 태그 목록](#9-로그-태그-목록)
10. [디버깅 팁](#10-디버깅-팁)

---

## 1. 통신 개요

Android 앱과 RPi 디바이스 간의 통신은 **Bluetooth RFCOMM (Serial Port Profile, SPP)** 을 사용합니다. RFCOMM은 블루투스 위에서 직렬 포트(시리얼) 통신을 에뮬레이션하는 프로토콜로, TCP 소켓과 유사한 스트림 기반 양방향 통신을 제공합니다.

| 항목 | 값 |
|------|-----|
| **통신 방식** | Bluetooth RFCOMM (Serial Port Profile, SPP) |
| **SPP UUID** | `00001101-0000-1000-8000-00805F9B34FB` |
| **메시지 프로토콜** | JSON + 개행문자(`\n`) 구분 |
| **인코딩** | UTF-8 |
| **최대 메시지 크기** | 4096 bytes (Android 측), 4KB (RPi 측) |

### 핵심 원칙

- 모든 메시지는 **한 줄짜리 JSON 문자열** 형태로 전송됩니다.
- 각 메시지의 끝에는 반드시 **개행문자(`\n`)** 가 붙어야 합니다. 이것이 메시지 구분자 역할을 합니다.
- JSON 내부에는 개행문자가 포함되지 않아야 합니다 (한 줄 JSON).
- 문자 인코딩은 **UTF-8**을 사용합니다.
- 메시지 크기가 **4096 bytes**를 초과하면 Android 측에서 전송을 거부합니다.

---

## 2. Android 앱 아키텍처

Android 앱의 블루투스 통신 관련 컴포넌트는 다음과 같은 계층 구조를 가집니다:

```
[MainActivity]
  └─ ChatViewModel (UI 상태 관리)
       └─ BluetoothRepository (통신 오케스트레이션)
            ├─ BluetoothService (메시지 직렬화/전송)
            │    └─ MessageProtocol (JSON 변환)
            ├─ BluetoothConnectionManager (RFCOMM 소켓 관리)
            ├─ MessageParser (수신 데이터 버퍼링 및 파싱)
            └─ ReconnectionManager (재연결 관리)
```

### 각 컴포넌트의 역할

#### BluetoothConnectionManager
- **파일**: `BluetoothConnectionManager.kt`
- **역할**: Android `BluetoothAdapter` / `BluetoothSocket` 래퍼
- **주요 기능**:
  - RFCOMM 소켓 생성 (`createRfcommSocketToServiceRecord(SPP_UUID)`)
  - 블로킹 방식의 소켓 연결 (`BluetoothSocket.connect()`)
  - I/O 스트림(`InputStream`, `OutputStream`) 관리 및 제공
  - 연결 상태 관리 (`DISCONNECTED` -> `CONNECTING` -> `CONNECTED` / `ERROR`)
  - 페어링된 디바이스 목록 조회
  - 연결 전 블루투스 검색 중지 (연결 성능 향상)

#### BluetoothService
- **파일**: `BluetoothService.kt`
- **역할**: 메시지 직렬화(`OutgoingMessage` -> JSON + `\n`) 및 역직렬화(JSON -> `IncomingMessage`), 데이터 송수신
- **주요 기능**:
  - `prepareMessage()`: `OutgoingMessage` 객체를 JSON 문자열로 변환하고 끝에 `\n`을 추가
  - `sendData()`: 변환된 바이트 데이터를 `OutputStream`에 기록하고 flush
  - `parseReceivedLine()`: 수신된 한 줄의 문자열을 `IncomingMessage`로 역직렬화
  - 메시지 크기 검증 (4096 bytes 초과 시 예외 발생)
  - `ConnectionManager`의 스트림을 우선 사용하고, 없으면 직접 설정된 스트림을 fallback으로 사용

#### BluetoothRepository
- **파일**: `BluetoothRepository.kt`
- **역할**: 전체 블루투스 통신 흐름 관리
- **주요 기능**:
  - 연결 / 해제 전체 흐름 관리 (`connect()`, `disconnect()`)
  - 수신 루프 운영: `InputStream`에서 데이터를 읽어 `MessageParser`로 전달하고, 파싱된 메시지를 타입별로 라우팅
  - 메시지 타입별 Kotlin Flow 발행:
    - `deviceStatus`: `StateFlow<DeviceStatus>` (상태 메시지)
    - `incomingMessages`: `SharedFlow<ChatMessage>` (채팅 응답, 음성 인식 결과)
    - `settingAcks`: `SharedFlow<SettingAck>` (설정 변경 확인)
    - `settingsResponse`: `SharedFlow<Settings>` (전체 설정 응답)
    - `errors`: `SharedFlow<BluetoothError>` (오류 메시지)
  - 연결 끊김 감지 및 재연결 트리거
  - 다양한 발신 메시지 전송 메서드 제공 (`sendChat()`, `sendSetting()`, `sendMicControl()` 등)

#### MessageProtocol
- **파일**: `MessageProtocol.kt`
- **역할**: `kotlinx.serialization` 기반 JSON 직렬화/역직렬화
- **주요 기능**:
  - `serialize()`: `OutgoingMessage` -> JSON 문자열 (개행 없는 한 줄)
  - `deserialize()`: JSON 문자열 -> `IncomingMessage`
  - `type` 필드 기반으로 메시지 종류를 판별
  - 알 수 없는 `type`인 경우 `IncomingMessage.Unknown` 반환
  - JSON 설정: `ignoreUnknownKeys = true` (미지 필드 무시), `encodeDefaults = true`

#### MessageParser
- **파일**: `MessageParser.kt`
- **역할**: 스트림 데이터를 `\n` 기준으로 분할하여 완성된 JSON 메시지 추출
- **주요 기능**:
  - `feed()`: 수신된 데이터를 내부 버퍼에 추가하고, `\n` 기준으로 완성된 줄을 분리하여 `MessageProtocol.deserialize()`로 파싱
  - 불완전한 데이터(아직 `\n`이 오지 않은 부분)는 버퍼에 보관하여 다음 수신 데이터와 결합
  - `reset()`: 버퍼를 초기화 (재연결 시 반드시 호출해야 함)
  - 파싱 실패한 줄은 로그에 오류를 기록하고 건너뜀

#### ReconnectionManager
- **파일**: `ReconnectionManager.kt`
- **역할**: 지수 백오프 기반 자동 재연결 관리
- **주요 기능**:
  - 지수 백오프: 2초 -> 4초 -> 8초 -> 16초 -> 최대 30초
  - 최대 재시도 횟수: 10회
  - 재연결 성공 시 콜백 실행 (버퍼 초기화, 수신 루프 시작, 상태/설정 요청)
  - 최대 재시도 초과 시 연결 상태를 `ERROR`로 전환
  - `isReconnecting` StateFlow로 재연결 중 여부 제공

#### ChatViewModel
- **파일**: `ChatViewModel.kt`
- **역할**: UI와 Repository 사이의 중개자
- **주요 기능**:
  - 채팅 메시지 목록 (`messages`) 관리
  - 블루투스 연결 상태 (`connectionState`) 관찰 및 UI 반영
  - 사용자 입력 텍스트 (`inputText`) 관리
  - 페어링된 디바이스 목록 (`pairedDevices`) 로드
  - 디바이스 상태 (`deviceStatus`) 관찰
  - 수신 메시지 및 오류를 채팅 목록에 자동 추가

---

## 3. 연결 흐름

사용자가 블루투스 디바이스에 연결하는 전체 흐름입니다:

```
1. 사용자가 페어링된 디바이스 목록에서 RPi 디바이스를 선택

2. ChatViewModel.connect(address) 호출
   └─ viewModelScope에서 btRepo.connect(address) 호출

3. BluetoothRepository.connect(address) 실행
   ├─ lastAddress = address (재연결용 주소 저장)
   ├─ 연결 상태: DISCONNECTED -> CONNECTING
   └─ BluetoothConnectionManager.connect(address) 호출
       ├─ 기존 연결 정리 (소켓, 스트림 닫기)
       ├─ adapter.getRemoteDevice(address) 로 BluetoothDevice 획득
       ├─ device.createRfcommSocketToServiceRecord(SPP_UUID) 로 RFCOMM 소켓 생성
       ├─ adapter.cancelDiscovery() 로 블루투스 검색 중지 (연결 성능 향상)
       ├─ btSocket.connect() 로 블로킹 연결 수행
       └─ inputStream, outputStream 획득

4. 연결 성공 시:
   ├─ 연결 상태: CONNECTING -> CONNECTED
   └─ reconnectionManager.onConnected() 호출
       └─ onReconnected 콜백 실행:
           a) messageParser.reset()      - 수신 버퍼 초기화
           b) startReceiveLoop()         - 수신 루프 시작
           c) sendStatusRequest()        - 디바이스 상태 요청 전송
           d) sendSettingsRequest()      - 전체 설정 요청 전송

5. 연결 실패 시:
   └─ 연결 상태: CONNECTING -> ERROR
```

### RPi 측 참고사항

- Android는 **클라이언트** 역할로, RPi 측 RFCOMM 서버에 연결을 시도합니다.
- RPi는 SPP UUID `00001101-0000-1000-8000-00805F9B34FB`로 RFCOMM 서버 소켓을 열어 대기해야 합니다.
- 연결 성공 직후 Android는 `status_request`와 `settings_request`를 전송하므로, RPi는 이에 대한 응답을 준비해야 합니다.

---

## 4. 메시지 전송 흐름

Android에서 RPi로 메시지를 전송하는 과정입니다. 채팅 메시지 전송을 예시로 설명합니다:

```
사용자가 텍스트 입력 후 전송 버튼 클릭

ChatViewModel.sendMessage()
  ├─ 입력 텍스트 trim 및 빈 문자열 검사
  ├─ 사용자 메시지를 메시지 목록에 추가 (UI 즉시 반영)
  ├─ 입력 필드 초기화
  └─ btRepo.sendChat(text) 호출

BluetoothRepository.sendChat(text)
  └─ service.prepareMessage(OutgoingMessage.Chat(text=text))
       └─ MessageProtocol.serialize(message)
            ├─ OutgoingMessage 타입에 따라 buildJsonObject로 JSON 생성
            │   예: {"type":"chat","text":"안녕하세요"}
            └─ JSON 문자열 반환

  └─ JSON 문자열 + "\n" 추가
       결과: {"type":"chat","text":"안녕하세요"}\n

  └─ service.sendData(jsonWithNewline)
       ├─ UTF-8 바이트 변환
       ├─ 크기 검증 (4096 bytes 초과 시 예외)
       ├─ outputStream.write(bytes)
       └─ outputStream.flush()
```

### RPi 측 수신 처리 가이드

RPi 측에서는 다음 순서로 수신 데이터를 처리해야 합니다:

1. RFCOMM 소켓에서 바이트 데이터를 읽습니다.
2. UTF-8로 디코딩합니다.
3. `\n`을 기준으로 줄을 분리합니다.
4. 각 줄을 JSON으로 파싱합니다.
5. `type` 필드를 확인하여 메시지 종류에 따라 처리합니다.

**중요**: 블루투스 RFCOMM은 스트림 프로토콜이므로, 하나의 `read()` 호출에서 메시지가 잘려서 올 수 있습니다. 반드시 `\n`을 기준으로 버퍼링하여 완성된 줄만 처리해야 합니다.

---

## 5. 메시지 수신 흐름

RPi에서 Android로 메시지를 수신하는 과정입니다:

```
[IO 스레드 - 수신 루프]

inputStream.read(buffer: ByteArray(4096))
  ├─ bytesRead == -1 이면 EOF (연결 끊김) -> 루프 탈출
  └─ 수신 바이트를 UTF-8 String으로 변환

messageParser.feed(data)
  ├─ 내부 StringBuilder 버퍼에 수신 데이터 추가
  ├─ "\n" 기준으로 완성된 줄 분리
  │   ├─ 완성된 줄: MessageProtocol.deserialize()로 파싱
  │   └─ 불완전한 줄: 버퍼에 보관 (다음 수신 데이터와 결합)
  └─ 파싱된 IncomingMessage 객체 리스트 반환

각 메시지에 대해 processIncomingMessage(msg) 호출
  └─ 메시지 타입별 라우팅:

     Status
       └─ _deviceStatus StateFlow 업데이트
           (state, mic, bt 값 반영)

     ChatResponse
       └─ ChatMessage.fromCharacter() 생성
           -> _incomingMessages SharedFlow emit

     SettingAck
       └─ SettingAck 객체 생성
           -> _settingAcks SharedFlow emit

     SettingsResponse
       └─ Settings 객체 생성
           -> _settingsResponse SharedFlow emit

     VoiceTranscript
       └─ ChatMessage.fromVoiceTranscript() 생성
           -> _incomingMessages SharedFlow emit

     Error
       └─ BluetoothError 객체 생성
           -> _errors SharedFlow emit

     Ping
       └─ sendPong() 자동 호출 (Heartbeat 응답)

     Unknown
       └─ 로그 경고 출력, 무시
```

### 수신 루프 heartbeat

수신 루프는 5초 간격으로 "수신 루프 대기 중: 마지막 데이터 이후 N초 경과" 로그를 출력합니다. 이를 통해 수신 루프가 정상 동작 중인지 모니터링할 수 있습니다.

### 연결 끊김 감지

수신 루프에서 다음 상황이 발생하면 연결 끊김으로 판단합니다:

- `inputStream.read()` 가 `-1`을 반환 (EOF)
- `IOException` 발생 (소켓 닫힘, 네트워크 오류 등)

연결 끊김이 감지되면 `onConnectionLost()`가 호출되어 재연결 프로세스가 시작됩니다.

---

## 6. 메시지 프로토콜 상세

모든 메시지는 `type` 필드를 포함하는 JSON 객체이며, 한 줄(개행 없음)로 전송하고 끝에 `\n`을 붙입니다.

### Android -> RPi (OutgoingMessage)

| type | 필드 | 설명 |
|------|------|------|
| `status_request` | (없음) | 디바이스 상태 요청. 연결 직후 자동 전송됨. |
| `settings_request` | (없음) | 전체 설정 요청. 연결 직후 자동 전송됨. |
| `chat` | `text`: String | 채팅 메시지 전송. 사용자가 입력한 텍스트. |
| `setting` | `key`: String, `value`: String | 개별 설정 변경. key-value 쌍으로 전달. |
| `mic_control` | `enabled`: Boolean | 마이크 제어. true=활성화, false=비활성화. |
| `wifi_config` | `ssid`: String, `password`: String | Wi-Fi 설정. SSID와 비밀번호 전달. |
| `pong` | (없음) | Heartbeat 응답. RPi의 `ping`에 대한 응답. |

### RPi -> Android (IncomingMessage)

| type | 필드 | 설명 |
|------|------|------|
| `status` | `state`: String, `mic`: Boolean, `bt`: Boolean | 디바이스 상태. state는 현재 상태 문자열, mic은 마이크 활성화 여부, bt는 블루투스 연결 여부. |
| `chat_response` | `text`: String, `emotion`: String | AI 채팅 응답. text는 응답 텍스트, emotion은 감정 상태(예: "happy", "neutral"). |
| `setting_ack` | `key`: String, `success`: Boolean, `message`: String | 설정 변경 확인. key는 변경된 설정 키, success는 성공 여부, message는 추가 메시지. |
| `settings_response` | `settings`: Map\<String, String\> | 전체 설정 응답. settings 객체 안에 key-value 쌍으로 모든 설정 포함. |
| `voice_transcript` | `text`: String, `source`: String | 음성 인식 결과. text는 인식된 텍스트, source는 음원 출처. |
| `error` | `code`: String, `message`: String | 오류 메시지. code는 오류 코드, message는 상세 설명. |
| `ping` | (없음) | Heartbeat 요청. Android가 `pong`으로 응답해야 함. |

### 메시지 예시

#### Android -> RPi

```json
{"type":"status_request"}
```

```json
{"type":"settings_request"}
```

```json
{"type":"chat","text":"안녕하세요"}
```

```json
{"type":"setting","key":"character_name","value":"미유"}
```

```json
{"type":"mic_control","enabled":true}
```

```json
{"type":"wifi_config","ssid":"MyWiFi","password":"password123"}
```

```json
{"type":"pong"}
```

#### RPi -> Android

```json
{"type":"status","state":"idle","mic":false,"bt":true}
```

```json
{"type":"chat_response","text":"안녕! 오늘 기분이 어때?","emotion":"happy"}
```

```json
{"type":"setting_ack","key":"character_name","success":true,"message":""}
```

```json
{"type":"settings_response","settings":{"character_name":"미유","user_nickname":"홍길동"}}
```

```json
{"type":"voice_transcript","text":"오늘 날씨 어때","source":"mic"}
```

```json
{"type":"error","code":"CHAT_ERROR","message":"LLM API 호출 실패"}
```

```json
{"type":"ping"}
```

### 필드명 주의사항

RPi 측에서 메시지를 구성할 때 다음 필드명을 정확히 사용해야 합니다:

- `status` 메시지의 마이크 필드명은 `mic`입니다 (`micEnabled`가 아님).
- `status` 메시지의 블루투스 필드명은 `bt`입니다 (`btConnected`가 아님).
- `settings_response` 메시지의 설정 필드명은 `settings`입니다 (`values`가 아님).
- `setting_ack` 메시지에는 `message` 필드가 포함됩니다 (빈 문자열 가능).
- `chat_response`의 `emotion` 필드가 없으면 기본값 `"neutral"`이 사용됩니다.

---

## 7. Heartbeat 메커니즘

Heartbeat는 블루투스 연결이 살아있는지 확인하는 메커니즘입니다.

```
RPi (능동적)                        Android (수동적)
    │                                    │
    │  {"type":"ping"}\n                 │
    │ ─────────────────────────────────> │
    │                                    │ (자동 응답)
    │  {"type":"pong"}\n                 │
    │ <───────────────────────────────── │
    │                                    │
    │       (30초 대기)                   │
    │                                    │
    │  {"type":"ping"}\n                 │
    │ ─────────────────────────────────> │
    │                                    │
    │  {"type":"pong"}\n                 │
    │ <───────────────────────────────── │
    │                                    │
```

### 동작 규칙

| 항목 | 값 |
|------|-----|
| **Ping 발신 주체** | RPi (Android는 Ping을 보내지 않음) |
| **Ping 간격** | 30초 |
| **Pong 응답 주체** | Android (수신 즉시 자동 응답) |
| **타임아웃 기준** | RPi가 3회 연속 Pong 미수신 시 연결 끊김 처리 |
| **Android 측 heartbeat** | 없음 (수동적 응답만 수행) |

### RPi 구현 가이드

1. **30초 간격**으로 `{"type":"ping"}\n`을 전송합니다.
2. 전송 후 Pong 응답을 대기합니다.
3. **3회 연속** Pong을 수신하지 못하면 연결이 끊긴 것으로 판단합니다.
4. 연결 끊김 시 RFCOMM 소켓을 닫고, 다시 클라이언트 연결을 대기합니다.

### Android 측 동작

- `IncomingMessage.Ping`을 수신하면 `BluetoothRepository.processIncomingMessage()`에서 즉시 `sendPong()`을 호출하여 `{"type":"pong"}\n`을 전송합니다.
- Android 측에서는 별도의 heartbeat 타이머나 발신 로직이 없습니다.

---

## 8. 재연결 메커니즘

연결이 끊어졌을 때 Android 앱이 자동으로 재연결을 시도하는 메커니즘입니다.

### 트리거 조건

연결 끊김은 수신 루프에서 다음 상황이 발생할 때 감지됩니다:

- `inputStream.read()`가 `-1` 반환 (EOF, 스트림 끝)
- `IOException` 발생 (소켓 닫힘, 통신 오류)

### 재연결 프로세스

```
연결 끊김 감지
  └─ onConnectionLost() 호출
       ├─ 수신 루프(receiveJob) 취소
       ├─ 연결 상태: DISCONNECTED
       └─ reconnectionManager.scheduleReconnect()

재연결 루프 (ReconnectionManager)
  ├─ 시도 #1: 2초 대기 후 연결 시도
  │   ├─ 성공 -> onConnected() -> onReconnected 콜백
  │   └─ 실패 -> 다음 시도
  ├─ 시도 #2: 4초 대기 후 연결 시도
  ├─ 시도 #3: 8초 대기 후 연결 시도
  ├─ 시도 #4: 16초 대기 후 연결 시도
  ├─ 시도 #5: 30초 대기 후 연결 시도 (최대 대기 시간 도달)
  ├─ 시도 #6 ~ #10: 30초 대기 후 연결 시도
  └─ 시도 #10 실패 -> onMaxRetriesExceeded()
       └─ 연결 상태: ERROR (재연결 포기)
```

### 지수 백오프 상세

| 시도 횟수 | 대기 시간 | 계산식 |
|-----------|----------|--------|
| 1회 | 2초 | 2000 * 2^0 = 2000ms |
| 2회 | 4초 | 2000 * 2^1 = 4000ms |
| 3회 | 8초 | 2000 * 2^2 = 8000ms |
| 4회 | 16초 | 2000 * 2^3 = 16000ms |
| 5회 | 30초 | min(2000 * 2^4, 30000) = 30000ms |
| 6~10회 | 30초 | min(2000 * 2^n, 30000) = 30000ms (상한) |

### 재연결 성공 시 동작

재연결에 성공하면 `onReconnected` 콜백이 실행됩니다:

1. `messageParser.reset()` - 수신 버퍼 초기화 (이전 연결의 불완전한 데이터 제거)
2. `startReceiveLoop()` - 새로운 수신 루프 시작
3. `sendStatusRequest()` - 디바이스 상태 요청 전송
4. `sendSettingsRequest()` - 전체 설정 요청 전송

### RPi 측 참고사항

- Android가 재연결을 시도하므로, RPi는 연결이 끊긴 후에도 RFCOMM 서버 소켓을 열어 대기해야 합니다.
- 재연결 성공 직후 Android는 `status_request`와 `settings_request`를 전송합니다.
- RPi 측에서도 heartbeat 타임아웃으로 연결 끊김을 감지한 경우, 기존 소켓을 정리하고 새로운 연결을 수락할 준비를 해야 합니다.

---

## 9. 로그 태그 목록

Android 앱에서 블루투스 통신 관련 로그를 출력할 때 사용하는 태그 목록입니다. `adb logcat`으로 필터링할 때 활용하세요.

| 태그 | 소스 파일 | 로그 내용 |
|------|----------|----------|
| `BTConnectionManager` | `BluetoothConnectionManager.kt` | RFCOMM 소켓 연결/해제, I/O 스트림 관리, 블루투스 어댑터 상태 |
| `BTService` | `BluetoothService.kt` | 메시지 직렬화/전송, 크기 검증, 스트림 관리, 연결 상태 변경 |
| `BluetoothRepository` | `BluetoothRepository.kt` | 수신 루프 동작, 메시지 라우팅, 연결/해제 흐름, 연결 끊김 감지 |
| `BTMessageParser` | `MessageParser.kt` | 데이터 버퍼링, `\n` 기준 분할, 파싱 성공/실패 |
| `BTMessageProtocol` | `MessageProtocol.kt` | JSON 직렬화/역직렬화, type 판별, 알 수 없는 메시지 |
| `BTReconnection` | `ReconnectionManager.kt` | 재연결 시도 횟수, 대기 시간, 성공/실패, 카운터 리셋 |
| `ChatViewModel` | `ChatViewModel.kt` | UI 이벤트 (전송 버튼 클릭), 수신 메시지 도착, 연결 요청/결과 |

---

## 10. 디버깅 팁

### Android logcat 필터

블루투스 통신 관련 모든 로그를 한 번에 확인하려면 다음 명령어를 사용하세요:

```bash
adb logcat -s BTConnectionManager BTService BluetoothRepository BTMessageParser BTMessageProtocol BTReconnection ChatViewModel
```

### 주요 로그 패턴

#### 연결 상태 확인

```
# 연결 시도 시작
I/BTConnectionManager: ========== RFCOMM 연결 시도: AA:BB:CC:DD:EE:FF ==========

# 연결 성공
I/BTConnectionManager: ========== 연결 성공: AA:BB:CC:DD:EE:FF ==========

# 연결 상태 변경
I/BTService: 연결 상태 변경: DISCONNECTED -> CONNECTING
I/BTService: 연결 상태 변경: CONNECTING -> CONNECTED
```

#### 수신 루프 상태 확인

```
# 수신 루프 시작
I/BluetoothRepository: ========== 수신 루프 시작 ==========

# 수신 루프 heartbeat (5초 간격)
D/BluetoothRepository: 수신 루프 대기 중: 마지막 데이터 이후 5초 경과
D/BluetoothRepository: 수신 루프 대기 중: 마지막 데이터 이후 10초 경과
```

#### 데이터 송수신 확인

```
# 전송 확인
D/BTService: 데이터 전송 완료: 42바이트

# 수신 확인
I/BluetoothRepository: ========== 수신 데이터: 128바이트 ==========
D/BluetoothRepository: MessageParser 결과: 2개 메시지 파싱됨
```

#### 메시지 파싱 확인

```
# 파싱 성공
D/BTMessageParser: feed(): 메시지 파싱 성공: ChatResponse
D/BTMessageProtocol: deserialize(): type='chat_response'

# 파싱 실패
E/BTMessageParser: feed(): 메시지 파싱 실패! 원본='invalid json', 오류=...
```

#### 재연결 모니터링

```
# 연결 끊김 감지
W/BluetoothRepository: ========== 연결 끊김 감지! 재연결 스케줄링 ==========

# 재연결 시도
I/BTReconnection: 재연결 시도 #1/10, 2000ms 후 시도
W/BTReconnection: 재연결 실패 (시도 #1): Connection refused

# 재연결 성공
I/BTReconnection: 재연결 성공! (시도 #3)
```

### 일반적인 문제와 해결 방법

| 증상 | 가능한 원인 | 확인 방법 |
|------|-----------|----------|
| 연결 실패 | RPi RFCOMM 서버가 실행되지 않음 | RPi에서 서버 프로세스 확인 |
| 연결 실패 | UUID 불일치 | RPi 서버의 SPP UUID가 `00001101-0000-1000-8000-00805F9B34FB`인지 확인 |
| 연결 실패 | 페어링되지 않음 | Android 블루투스 설정에서 RPi와 페어링 확인 |
| 메시지 수신 안됨 | `\n` 누락 | RPi가 보내는 JSON 끝에 `\n`이 있는지 확인 |
| 메시지 파싱 실패 | 잘못된 JSON 형식 | `BTMessageParser` 태그의 에러 로그에서 원본 데이터 확인 |
| 메시지 파싱 실패 | 필드명 오류 | `type` 필드 값, `mic`/`bt`/`settings` 등 정확한 필드명 사용 확인 |
| 메시지 잘림 | 메시지 크기 초과 | 단일 메시지가 4096 bytes 이하인지 확인 |
| Pong 미응답 | 수신 루프 중단 | `BluetoothRepository` 태그에서 수신 루프 heartbeat 로그 확인 |
| 반복 재연결 | RPi 소켓 정리 안됨 | RPi에서 이전 연결의 소켓이 제대로 닫혔는지 확인 |
