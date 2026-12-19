# 블루투스 통신 문제 분석 및 해결 방안

## 문서 목적

이 문서는 RPi(Raspberry Pi) 디바이스 담당자가 Android 앱과의 블루투스 RFCOMM 통신에서 발생하는 **"RPi → Android 방향 응답 누락"** 문제의 원인을 이해하고, 문제를 체계적으로 진단 및 해결하기 위한 가이드입니다.

현재 Android 앱에서 RPi로의 메시지 전송(Android → RPi)은 정상 동작하지만, RPi에서 Android 앱으로의 응답(RPi → Android)이 전혀 수신되지 않는 상황입니다. Android 앱 측 진단은 완료되었으며, RPi 서버 측에서의 확인이 필요합니다.

---

## 1. 문제 현상

### 1.1 연결 상태

Android 앱에서 RPi와의 RFCOMM 소켓 연결 자체는 **정상적으로 성공**합니다. 앱 UI에서 녹색 "대기 중" 표시가 나타나며, 블루투스 연결이 수립된 상태입니다.

### 1.2 메시지 전송 (Android → RPi) - 정상

Android 앱에서 RPi로의 메시지 전송은 모두 성공적으로 이루어지고 있습니다. 로그를 통해 다음 3가지 메시지가 정상 전송됨을 확인했습니다:

| 메시지 타입 | 전송 데이터 | 바이트 수 | 전송 결과 |
|------------|-----------|----------|----------|
| 상태 요청 | `{"type":"status_request"}\n` | 26바이트 | 전송 성공 |
| 설정 요청 | `{"type":"settings_request"}\n` | 28바이트 | 전송 성공 |
| 채팅 메시지 | `{"type":"chat","text":"hello test message"}\n` | 44바이트 | 전송 성공 |

각 메시지는 JSON 형식에 개행 문자(`\n`)를 구분자로 포함하여 전송되며, OutputStream을 통한 write 및 flush가 정상적으로 완료됩니다.

### 1.3 메시지 수신 (RPi → Android) - 실패

RPi에서 Android 앱으로의 응답이 **0바이트**로, 전혀 수신되지 않습니다. 구체적인 현상은 다음과 같습니다:

- **25초 이상 대기**해도 `inputStream.available()`이 항상 **0**을 반환합니다.
- Android 앱의 수신 루프는 heartbeat(수신 대기 로그)를 통해 **정상 동작 중**임이 확인되었습니다. 즉, 수신 루프가 멈추거나 종료된 것이 아닙니다.
- 수신 버퍼에 데이터가 도착하지 않으므로, 앱에서는 RPi의 어떠한 응답도 처리할 수 없습니다.

### 1.4 이 문제로 인한 영향

| 기능 | 영향 | 상세 |
|------|------|------|
| 채팅 응답 | 불가 | 사용자가 메시지를 보내도 LLM 응답을 받을 수 없음 |
| 상태 정보 | 미수신 | RPi의 현재 상태(배터리, 연결 상태 등)를 확인할 수 없음 |
| 설정 정보 | 미수신 | RPi의 설정 값을 가져올 수 없어 설정 동기화 불가 |

---

## 2. 진단 과정

### 2.1 Android 앱 측 로깅 강화

Android 앱의 블루투스 관련 **7개 파일**에 상세 로깅을 추가하여 전체 통신 흐름을 추적했습니다:

- `BluetoothConnectionManager.kt` - 연결 관리 (connect/disconnect 흐름)
- `BluetoothRepository.kt` - 데이터 레이어 (메시지 송수신 인터페이스)
- `BluetoothService.kt` - 서비스 레이어 (백그라운드 블루투스 서비스)
- `MessageParser.kt` - 수신 메시지 파싱 (JSON 디코딩)
- `MessageProtocol.kt` - 메시지 프로토콜 (송신 메시지 포맷)
- `ReconnectionManager.kt` - 재연결 관리 (연결 유지 로직)
- `ChatViewModel.kt` - UI 상태 관리 (채팅 화면 뷰모델)

### 2.2 실제 디바이스 테스트

Mobile MCP를 통해 실제 디바이스(Android 디바이스, 모델 비공개)에서 앱을 실행하고 로그를 분석했습니다. 시뮬레이터가 아닌 실제 기기에서 블루투스 통신을 테스트하여 신뢰성 있는 결과를 얻었습니다.

### 2.3 로그 분석 결과

로그 분석을 통해 확인된 사항:

1. **모든 전송(Android → RPi)이 성공**: OutputStream.write() 및 flush() 완료, 바이트 수 일치
2. **모든 수신(RPi → Android)이 0바이트**: InputStream.available() = 0, read() 호출 시 데이터 없음
3. **수신 루프 정상 동작**: heartbeat 로그로 수신 루프가 블록되지 않고 지속 실행 중 확인
4. **RFCOMM 소켓 연결 유지**: 소켓이 끊어지거나 IOException이 발생하지 않음

### 2.4 Android 앱 버그 발견 및 수정

진단 과정에서 Android 앱의 **수신 루프 중복 실행 버그**를 발견하고 수정했습니다. 그러나 이 버그를 수정한 후에도 동일한 현상(RPi → Android 0바이트)이 지속되어, 문제의 원인이 RPi 서버 측에 있을 가능성이 높다고 판단했습니다.

---

## 3. 원인 분석

### 3.1 Android 앱 측 버그 (수정 완료)

#### 수신 루프 중복 실행 버그

**문제**: `connect()` 메서드 내에서 `reconnectionManager.onConnected()`를 호출하면, 내부적으로 `onReconnected` 콜백이 실행됩니다. 이 콜백은 다음 3개 함수를 호출합니다:

- `startReceiveLoop()` - 수신 루프 시작
- `sendStatusRequest()` - 상태 요청 전송
- `sendSettingsRequest()` - 설정 요청 전송

그런데 `connect()` 메서드 자체에서도 위와 동일한 함수들을 별도로 호출하고 있었습니다. 이로 인해:

1. **동일한 InputStream에 대해 2개의 수신 루프가 동시에 실행**됩니다.
2. 두 루프가 같은 스트림에서 데이터를 경쟁적으로 읽으려 하므로, **데이터 경쟁(race condition)** 이 발생할 수 있습니다.
3. 한 루프가 데이터를 읽어가면 다른 루프에서는 해당 데이터를 볼 수 없게 됩니다.

**수정**: 중복 호출을 제거하여 수신 루프가 한 번만 실행되도록 수정했습니다.

**결과**: 수정 후에도 RPi → Android 방향의 응답이 여전히 0바이트로, 이 버그가 근본 원인은 아닌 것으로 확인되었습니다. 다만, 향후 정상 통신 시 데이터 손실을 방지하기 위해 필요한 수정이었습니다.

### 3.2 RPi 서버 측 확인 필요 사항

Android 앱은 데이터를 정상적으로 송신하고 있으며, 수신 대기 상태도 정상입니다. 따라서 **RPi 서버에서 다음 사항들을 확인**해야 합니다:

#### (1) 서버 실행 상태 확인

RPi의 `BluetoothServer`가 정상적으로 실행 중인지 확인합니다. 서버 프로세스가 종료되었거나 예외로 인해 중단된 경우, RFCOMM 소켓은 OS 레벨에서 연결을 수락하지만 실제 데이터를 처리하는 프로세스가 없을 수 있습니다.

#### (2) 클라이언트 연결 인식 확인

`_handle_rfcomm_client()` 메서드가 호출되었는지 확인합니다. 서버 로그에서 **"RFCOMM 클라이언트 연결"** 메시지가 출력되어야 합니다. 이 메시지가 없다면 서버가 클라이언트 연결을 인식하지 못하고 있는 것입니다.

#### (3) 메시지 수신 확인

`client_sock.recv(4096)` 호출 결과를 확인합니다. Android 앱이 보낸 JSON 메시지(`{"type":"status_request"}\n` 등)가 RPi 서버에서 정상적으로 수신되는지 확인해야 합니다. recv() 결과가 빈 바이트열이거나 예외가 발생하는 경우, 소켓 연결에 문제가 있을 수 있습니다.

#### (4) 메시지 처리 확인

`_on_message()` 핸들러가 정상적으로 호출되는지 확인합니다. 메시지를 수신했더라도 JSON 파싱이 실패하거나, 메시지 타입 라우팅에서 누락되면 핸들러가 호출되지 않을 수 있습니다.

#### (5) 응답 전송 확인

`send()` 메서드가 호출되고 있는지, 그리고 실제로 전송이 성공하는지 확인합니다. 응답 데이터가 올바르게 JSON 직렬화되고, `\n` 구분자와 함께 소켓에 write되는지 확인해야 합니다.

#### (6) 예외 발생 확인

위 (1)~(5) 과정 중 어디에서 예외(Exception)가 발생하여 응답 전송이 실패하는지 확인합니다. 특히 `try-except` 블록에서 예외를 잡고 있지만 로그를 남기지 않는 경우, 문제가 은폐될 수 있으므로 모든 예외 처리 블록에서 로그가 남고 있는지 확인해야 합니다.

---

## 4. RPi 서버 확인 체크리스트

RPi 서버 담당자는 아래 체크리스트를 순서대로 확인하여 문제 지점을 특정할 수 있습니다. 각 항목을 확인하면서 최초로 실패하는 지점이 문제의 원인입니다.

```
□ RPi에서 main.py가 실행 중인가?
  → ps aux | grep main.py 로 확인

□ RFCOMM 서버가 정상 시작되었는가? (포트 바인딩 성공?)
  → 서버 시작 시 "RFCOMM 서버 시작" 로그 확인

□ SDP 서비스 등록이 성공했는가?
  → "SDP 서비스 등록" 관련 로그 확인
  → sdptool browse local 명령으로 서비스 등록 상태 확인

□ 클라이언트 연결이 accept되었는가?
  → "RFCOMM 클라이언트 연결" 로그 확인

□ recv()로 데이터가 수신되는가?
  → recv() 직후 수신 바이트 수 로그 확인
  → Android가 보낸 JSON 원문이 출력되는지 확인

□ JSON 파싱이 성공하는가?
  → 파싱된 메시지 타입(type 필드) 로그 확인

□ 핸들러(on_status_request, on_settings_request, on_chat)가 정상 호출되는가?
  → 각 핸들러 진입 시 로그 확인

□ send()로 응답이 정상 전송되는가?
  → send() 호출 시 전송 데이터 및 바이트 수 로그 확인
  → send() 완료 후 성공 로그 확인

□ 예외가 발생한 경우 로그에 기록되는가?
  → 모든 except 블록에서 에러 로그가 출력되는지 확인
  → 특히 silent exception(로그 없이 pass하는 경우)이 없는지 확인
```

---

## 5. RPi 서버 측 권장 로깅 추가 위치

문제의 원인을 빠르게 파악하기 위해, RPi 서버 코드의 다음 위치에 로깅을 추가하거나 기존 로그가 충분한지 확인해 주세요.

### 5.1 `server.py` → `_handle_rfcomm_client()`

RFCOMM 클라이언트 처리 루프에서 다음 정보를 로깅합니다:

```python
# recv() 결과 로그 - 수신 바이트 수와 원시 데이터 확인
data = client_sock.recv(4096)
logger.info(f"[RECV] 수신 바이트 수: {len(data)}, 원시 데이터: {data[:200]}")

# buffer 상태 로그 - 데이터가 버퍼에 정상 축적되는지 확인
buffer += data.decode('utf-8')
logger.info(f"[BUFFER] 현재 버퍼 길이: {len(buffer)}, 내용: {buffer[:200]}")

# JSON 파싱 결과 로그 - 메시지가 올바르게 파싱되는지 확인
message = json.loads(line)
logger.info(f"[PARSE] 파싱된 메시지 타입: {message.get('type')}, 전체: {message}")
```

### 5.2 `server.py` → `send()`

응답 전송 시 다음 정보를 로깅합니다:

```python
# 전송 데이터 로그 - 어떤 데이터가 전송되는지 확인
logger.info(f"[SEND] 전송 시도 - 타입: {message.get('type')}, 바이트 수: {len(data)}")
logger.info(f"[SEND] 전송 데이터: {data[:200]}")

# 전송 성공/실패 로그
try:
    client_sock.send(data)
    logger.info(f"[SEND] 전송 성공 - {len(data)} 바이트")
except Exception as e:
    logger.error(f"[SEND] 전송 실패 - 오류: {e}")
```

### 5.3 `handler.py` → 각 핸들러

메시지 타입별 핸들러에서 다음 정보를 로깅합니다:

```python
# 핸들러 진입 로그 - 핸들러가 호출되었는지 확인
logger.info(f"[HANDLER] {message_type} 핸들러 진입")

# 콜백 호출 결과 로그 - 콜백이 정상 실행되었는지 확인
result = callback(message)
logger.info(f"[HANDLER] {message_type} 콜백 실행 완료, 결과: {result}")
```

### 5.4 `orchestrator.py` → 각 콜백

오케스트레이터의 콜백 함수에서 다음 정보를 로깅합니다:

```python
# _on_status_request() - 상태 요청 처리
def _on_status_request(self):
    logger.info("[ORCH] status_request 콜백 진입")
    status = self.app_state.to_status_dict()
    logger.info(f"[ORCH] 상태 데이터: {status}")
    # → send() 호출

# _on_settings_request() - 설정 요청 처리
def _on_settings_request(self):
    logger.info("[ORCH] settings_request 콜백 진입")
    settings = self.config.get_settings_for_bt()
    logger.info(f"[ORCH] 설정 데이터: {settings}")
    # → send() 호출

# _on_chat() - 채팅 메시지 처리
def _on_chat(self, text):
    logger.info(f"[ORCH] chat 콜백 진입, 텍스트: {text}")
    # LLM 호출 전
    logger.info("[ORCH] LLM API 호출 시작")
    response = self.llm.generate(text)
    logger.info(f"[ORCH] LLM API 응답: {response[:200]}")
    # → send() 호출
```

---

## 6. 간단한 테스트 방법

RPi에서 다음 명령들을 사용하여 블루투스 및 RFCOMM 소켓 상태를 직접 확인할 수 있습니다.

### 6.1 RFCOMM 연결 상태 확인

```bash
# 현재 RFCOMM 연결 상태 확인
sudo rfcomm show
```

이 명령으로 현재 RFCOMM 채널에 연결된 디바이스 정보를 확인할 수 있습니다.

### 6.2 블루투스 서비스 상태 확인

```bash
# 블루투스 데몬 상태 확인
systemctl status bluetooth
```

블루투스 서비스가 `active (running)` 상태인지 확인합니다. 서비스가 중지되어 있으면 `sudo systemctl start bluetooth`로 시작합니다.

### 6.3 서버 로그 실시간 확인

```bash
# 서버를 실행하면서 동시에 로그 파일에 저장
python3 main.py 2>&1 | tee /tmp/bt_server.log
```

이 명령으로 서버 실행과 동시에 모든 출력을 화면과 로그 파일에 동시에 기록합니다.

### 6.4 로그 필터링 확인

```bash
# Android 앱에서 메시지 전송 후, 로그에서 송수신 관련 키워드만 필터링
tail -f /tmp/bt_server.log | grep -E "수신|recv|send|전송|오류|error"
```

이 명령으로 대량의 로그 중 통신 관련 핵심 로그만 실시간으로 모니터링할 수 있습니다.

### 6.5 테스트 절차

1. RPi에서 `python3 main.py 2>&1 | tee /tmp/bt_server.log` 실행
2. Android 앱에서 RPi에 블루투스 연결
3. 앱에서 "hello test message" 같은 채팅 메시지 전송
4. RPi 로그에서 다음을 순서대로 확인:
   - `[RECV]` 로그가 출력되는가? (메시지 수신 확인)
   - `[PARSE]` 로그가 출력되는가? (JSON 파싱 확인)
   - `[HANDLER]` 로그가 출력되는가? (핸들러 호출 확인)
   - `[ORCH]` 로그가 출력되는가? (콜백 실행 확인)
   - `[SEND]` 로그가 출력되는가? (응답 전송 확인)

최초로 로그가 출력되지 않는 단계가 문제의 원인 지점입니다.

---

## 7. 예상 원인 시나리오

문제의 원인으로 가능한 시나리오들을 정리했습니다. 각 시나리오별 증상과 확인 방법을 참고하여 순서대로 점검해 주세요.

| 시나리오 | 증상 | 확인 방법 |
|---------|------|---------|
| **서버 미실행** | 클라이언트 연결은 되지만 응답 없음 (OS 레벨에서 소켓 accept만 됨) | `ps aux \| grep main.py` 로 프로세스 확인 |
| **recv 실패** | 데이터 수신 로그(`[RECV]`)가 전혀 없음 | recv() 직후 로그 확인, 소켓 상태 점검 |
| **JSON 파싱 오류** | "잘못된 JSON" 또는 `JSONDecodeError` 경고 로그 출력 | handler.py에서 파싱 예외 로그 확인 |
| **핸들러 예외** | "메시지 처리 오류" 로그 출력, 특정 타입만 실패 | handler.py의 exception 로그 확인 |
| **send 실패** | "RFCOMM 메시지 전송 오류" 로그 출력 | send() 메서드의 에러 로그 확인 |
| **LLM API 오류** | chat 메시지만 응답 없음 (status_request, settings_request는 정상 응답) | orchestrator.py의 `_on_chat()` 로그에서 LLM API 호출 결과 확인 |
| **asyncio 데드락** | 모든 종류의 응답이 없음, 서버가 멈춘 것처럼 보임 | asyncio event loop 상태 확인, `[ORCH]` 로그에서 콜백 진입 후 응답 없는지 확인 |

### 시나리오별 해결 방안

- **서버 미실행**: `python3 main.py`로 서버 재시작
- **recv 실패**: RFCOMM 소켓 재생성, 블루투스 서비스 재시작 (`sudo systemctl restart bluetooth`)
- **JSON 파싱 오류**: 수신 데이터의 인코딩 및 포맷 확인, 버퍼링 로직 점검
- **핸들러 예외**: 해당 핸들러의 예외 스택 트레이스 분석, 누락된 필드나 타입 불일치 확인
- **send 실패**: 소켓 연결 상태 확인, 전송 데이터 크기 및 형식 점검
- **LLM API 오류**: API 키 유효성, 네트워크 연결, API 엔드포인트 접근성 확인
- **asyncio 데드락**: 동기/비동기 혼합 사용 여부 확인, `asyncio.run_coroutine_threadsafe()` 등의 사용 점검

---

## 부록: Android 앱 메시지 프로토콜

RPi 서버에서 Android 앱이 보내는 메시지를 처리할 때 참고할 프로토콜 정보입니다.

### 메시지 형식

- **인코딩**: UTF-8
- **구분자**: 개행 문자 (`\n`, 0x0A)
- **포맷**: 한 줄에 하나의 JSON 객체 (JSON Lines 형식)

### 메시지 타입

```json
// 상태 요청
{"type":"status_request"}

// 설정 요청
{"type":"settings_request"}

// 채팅 메시지
{"type":"chat","text":"사용자가 입력한 메시지"}
```

### 기대하는 응답 형식

Android 앱은 RPi로부터 동일한 형식(UTF-8 인코딩, `\n` 구분자, JSON)의 응답을 기대합니다. 응답이 이 형식을 따르지 않으면 Android 앱의 `MessageParser`에서 파싱에 실패할 수 있습니다.
