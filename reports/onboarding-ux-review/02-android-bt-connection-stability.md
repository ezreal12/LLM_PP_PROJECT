# 02. Android Bluetooth 연결 수립/유지/재연결/메시지 전송 안정성 비판적 검토

> **관점**: 시니어 모바일/네트워크 엔지니어 — 블루투스 연결 안정성과 재연결 메커니즘
> **시나리오**: "새 폰에 처음 설치, RPi 디바이스 미페어링" → 페어링 → 연결 → 정상 채팅, 그리고 며칠간 간헐적 사용 시 회복력
> **작성일**: 2026-04-28
> **워크트리**: `/home/ubuntu/first/.claude/worktrees/frolicking-soaring-alpaca`

---

## 1. 사전 점검 결과

- **스킬 탐색**: `using-superpowers` 인덱스에서 본 작업과 관련된 스킬 식별 — `systematic-debugging`(연결 실패 시 4-Phase 진단), `root-cause-tracing`(IOException 백트레이스), `condition-based-waiting`(타임아웃/재시도 폴링 점검), `verification-before-completion`(보고서 주장의 코드 인용 검증)을 작업 전반에 적용. 코드 수정은 금지된 작업이므로 4개 스킬 모두 "검토 lens"로만 사용했고 별도 호출은 불필요했음.
- **메모리 사전 조회**: `/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/`에서 `bluetooth-protocol-flow-analysis.md`(2026-03-04, 55일 전), `android-bluetooth-communication-architecture-analysis.md`(2026-03-04, 55일 전), `raspberry-pi-bluetooth-android-communication.md`(57일 전), `rpi4-bluetooth-service-reliability-fault-recovery-comprehensive-guide.md`, `bluetooth-rfcomm-connection-reset-error-analysis.md`, `android-rpi-bluetooth-rfcomm-large-binary-image-transfer-protocol.md`, `emotional-chat-bluetooth-rfcomm-error93-root-cause-analysis.md`, `pybluez-raspberry-pi-installation-guide.md` 8건을 읽었음. 메모리는 35~57일 전 시점이라 본 보고서의 모든 파일:라인 인용은 현재 워크트리 코드를 직접 재검증하여 작성.
- **웹 검색**: 본 보고서 작성에는 신규 외부 정보가 불필요했으며(코드 분석 100%) Tavily MCP 호출 없음. 따라서 memory 백업도 발생하지 않음.
- **변경 사항 요약 (메모리 vs 현재 코드)**: 메모리 시점에 비해 ① `BT_READ_TIMEOUT_MS = 120000ms`로 read 타임아웃이 추가됨(과거 무한 대기 결함 해결), ② `BT_INIT_TIMEOUT_MS = 15000ms` 초기화 워치독 추가, ③ `PendingMessageQueue` 도입(send 실패 시 큐잉), ④ `BT_MAX_MESSAGE_SIZE = 32768`로 확장(이미지 청크 대비), ⑤ Secure → Insecure → Reflection(채널 2/1/3/4/5) 3단 폴백 추가, ⑥ `MessageParser`에 Mutex 동기화 적용. 단, 후술하는 다수 결함은 여전히 잔존.

---

## 2. 모듈 책임 매트릭스

| 모듈 | 라인 수 | 한 줄 책임 | 핵심 문제 지점 |
|---|---|---|---|
| `BluetoothConnectionManager.kt` | 415 | RFCOMM 소켓 lifecycle, paired/discovery, 3단 폴백 connect | bondState 검증 부재(L240~), `connect()` 자체에 타임아웃 없음, ACL_DISCONNECTED 미감지 |
| `BluetoothRepository.kt` | 938 | 송수신 오케스트레이션, 수신 루프, 라우팅, 재연결 콜백 정의, 큐 관리 | `connect()` 성공 직후 `reconnectionManager.onConnected()`를 무조건 호출(L336) — 명시적 첫 연결과 자동 재연결 경로가 동일 콜백 체인에 의존 |
| `IBluetoothRepository.kt` | 313 | 통신 추상화 인터페이스 + Flow/StateFlow 노출 | 인터페이스에 "사용자 명시적 disconnect" vs "자동 disconnect" 구분 신호 없음 |
| `BluetoothService.kt` | 178 | 직렬화/역직렬화, OutputStream write+flush, 상태 StateFlow | 송수신 동시성 보호 없음(여러 호출자가 같은 OutputStream에 동시 write 가능), `directOutputStream` 사용 경로가 dead code 수준 |
| `ReconnectionManager.kt` | 121 | 지수 백오프(2/4/8/16/30s, 30초 캡), 최대 10회, 카운터 리셋 | 누적 백오프 수학(2+4+8+16+30×6 ≈ 240s) 검증 필요, `onReconnected`는 비동기 launch라 onConnected 직후 race window |
| `PendingMessageQueue.kt` | 117 | 송신 실패 큐(최대 100), drainAll로 일괄 재전송 | 영속성 없음(앱 종료 시 손실), `seq` 보장 없음, 큐 가득찼을 때 단순 drop(메시지 손실 사용자 통지 부재) |
| `MessageProtocol.kt` | 438 | JSON 직/역직렬화, 모든 메시지 타입 schema | (이 보고서 범위 외 — 다른 관점 에이전트가 검토) |
| `MessageParser.kt` | 113 | StringBuilder + `\n` 라인 분리, Mutex 동기화 | 4096+ 자 단일 라인 도착 시 buffer 무한 증가 방지 가드 부재 |

---

## 3. 연결 수립/유지/재연결 시퀀스 다이어그램

### 3.1 첫 연결(페어링 완료된 디바이스 탭) 시퀀스

```mermaid
sequenceDiagram
    participant UI as DeviceSelectionScreen
    participant Repo as BluetoothRepository
    participant CM as BluetoothConnectionManager
    participant RM as ReconnectionManager
    participant Sock as BluetoothSocket
    UI->>Repo: connect(address)
    Repo->>Repo: lastAddress = address
    Repo->>CM: connect(address) [Dispatchers.IO]
    CM->>CM: cancelDiscovery()
    CM->>Sock: createRfcommSocketToServiceRecord(SPP_UUID)
    Sock-->>CM: socket
    CM->>Sock: connect()  [BLOCKING, no timeout]
    alt Secure 성공
        Sock-->>CM: connected
    else Secure IOException
        CM->>Sock: createInsecureRfcomm... + connect()
        alt Insecure 성공
            Sock-->>CM: connected
        else Insecure 실패
            loop channels [2,1,3,4,5]
                CM->>CM: reflection createRfcommSocket(ch).connect()
            end
        end
    end
    CM-->>Repo: Result<Unit>
    Repo->>Repo: updateConnectionState(CONNECTED)
    Repo->>RM: onConnected()  [retryCount=0; scope.launch{onReconnected()}]
    Note over RM: onReconnected는 비동기로 실행
    RM-->>Repo: (즉시 리턴)
    Repo-->>UI: Result.success
    par 비동기
        RM->>Repo: scope.launch { onReconnected() }
        Repo->>Repo: messageParser.reset()
        Repo->>Repo: startReceiveLoop()
        Repo->>Repo: startInitialization() → status_request, settings_request
        Repo->>Repo: 15s 타임아웃 워치독 시작
        Repo->>Repo: pendingMessageQueue.drainAll() 재전송
    end
```

### 3.2 자동 재연결 시퀀스

```mermaid
sequenceDiagram
    participant Recv as receiveLoop
    participant Repo as BluetoothRepository
    participant RM as ReconnectionManager
    participant CM as BluetoothConnectionManager
    Recv->>Recv: inputStream.read() [withTimeoutOrNull 120s]
    Recv-->>Repo: bytesRead == -1 OR timeout OR IOException
    Repo->>Repo: onConnectionLost()
    Repo->>Repo: receiveJob.cancel(), updateState(DISCONNECTED)
    Repo->>RM: scheduleReconnect()
    loop retryCount < 10
        RM->>RM: delay = min(2000 << retry, 30000)
        RM->>RM: delay(delay)
        RM->>Repo: onReconnectAttempt()
        Repo->>CM: connect(lastAddress)
        alt 성공
            CM-->>Repo: Result.success
            Repo->>Repo: updateState(CONNECTED)
            RM->>RM: retryCount=0
            RM->>Repo: scope.launch{ onReconnected() }
        else 실패
            CM-->>Repo: Result.failure
            RM->>RM: startReconnectLoop() (다음 시도)
        end
    end
    alt 10회 모두 실패
        RM->>Repo: onMaxRetriesExceeded()
        Repo->>Repo: updateState(ERROR)
    end
```

### 3.3 누적 재연결 백오프 표 (검증 결과)

| retry # | `1L shl retryCount` | `2000 * shl` | min(…, 30000) | 누적 |
|---|---|---|---|---|
| 0 | 1 | 2000 | 2000 | 2.0s |
| 1 | 2 | 4000 | 4000 | 6.0s |
| 2 | 4 | 8000 | 8000 | 14.0s |
| 3 | 8 | 16000 | 16000 | 30.0s |
| 4 | 16 | 32000 | 30000 | 60.0s |
| 5 | 32 | 64000 | 30000 | 90.0s |
| 6 | 64 | 128000 | 30000 | 120.0s |
| 7 | 128 | 256000 | 30000 | 150.0s |
| 8 | 256 | 512000 | 30000 | 180.0s |
| 9 | 512 | 1024000 | 30000 | 210.0s |

→ **최대 약 3분 30초만에 재시도가 끝나고 ERROR 상태로 진입**. 이 시점 이후에는 `reconnectionManager.cancel()` 또는 사용자가 다시 `connect()`를 호출하지 않으면 더 이상 자동 회복하지 않음.

---

## 4. 발견한 문제 (총 17건)

> 형식: 제목 / 심각도(🔴 Critical / 🟠 High / 🟡 Medium / 🟢 Low) / 분류(안정성/UX/양쪽) / 근거(파일:라인) / 영향 / 재현

### F1. `BluetoothSocket.connect()`에 명시적 타임아웃 부재

- **심각도**: 🔴 Critical
- **분류**: 안정성+UX
- **근거**: `BluetoothConnectionManager.kt:282`(`btSocket.connect()`), `:299`(insecure), `:318`(reflection). `connect()`는 OS 레벨 SDP 검색+페이지 스캔 응답 대기로 30~60초 이상 블록 가능하지만 여기에 `withTimeout`/`Socket SO_TIMEOUT` 미적용.
- **영향**: 디바이스가 전원 OFF, RFCOMM 채널이 응답하지 않는 경우, 코루틴이 Dispatchers.IO에서 수십 초~분 단위로 블록. 사용자는 "연결 중..." 인디케이터(DeviceSelectionScreen)에서 "연결 실패"로 전환되는 시점이 오래 걸리거나, 3단 폴백을 모두 거치며 누적 지연이 분 단위로 늘어남.
- **재현**: RPi 전원 OFF 상태에서 디바이스 카드 탭 → "연결 중..." 표시가 매우 오래 지속됨.
- **부수적 위험**: `cancelDiscovery()`는 호출되지만(L266), `connect()` 자체는 OS 호출이라 코루틴 cancel을 보장하지 않음. 즉 사용자가 화면을 떠나도 OS 스레드는 계속 블록될 수 있음.

### F2. `cancelDiscovery()` 호출 시점은 적절하나 polling 검증 없음

- **심각도**: 🟢 Low
- **분류**: 안정성
- **근거**: `BluetoothConnectionManager.kt:265-270`. connect 직전 `adapter.cancelDiscovery()`를 try-catch로 호출. 단, Discovery가 실제로 멈췄는지 확인하지 않음.
- **영향**: `cancelDiscovery()`는 비동기로 동작하므로 직후의 connect()가 여전히 inquiry 트래픽과 경쟁할 가능성. 알려진 Android Classic BT 함정.
- **권장**: `ACTION_DISCOVERY_FINISHED` broadcast를 짧게 대기하거나 50~100ms sleep 후 connect 시도.

### F3. 페어링되지 않은 디바이스(bondState != BOND_BONDED)에 대한 명시적 검증 부재

- **심각도**: 🟠 High
- **분류**: UX (양쪽)
- **근거**: `BluetoothConnectionManager.kt:261-262`에서 `device.bondState`를 로그에만 찍고 분기하지 않음. `connect()`로 진입.
- **영향**: 미페어링 디바이스를 향해 connect()를 부르면 OS가 자동으로 페어링 다이얼로그를 띄우거나(일부 OEM) 즉시 IOException("Service discovery failed")을 던짐. 후자의 경우 사용자에게는 "연결 실패. 다시 시도해 주세요." 메시지만 표시됨(DeviceSelectionScreen). "페어링이 필요합니다 → 시스템 설정으로 가서 페어링하세요" 같은 정확한 안내가 없음.
- **재현**: 새 폰에서 RPi와 한 번도 페어링하지 않은 상태로 디바이스 카드 탭.
- **권장**: connect 진입 직전 `device.bondState != BOND_BONDED`이면 페어링 유도 UX로 분기. 또는 `device.createBond()` 호출 후 `ACTION_BOND_STATE_CHANGED` 대기.
- **관점 1 핸드오프**: DeviceSelectionScreen이 "이 디바이스는 페어링이 필요합니다" 별도 액션 버튼을 제공해야 한다.

### F4. `BluetoothDevice.ACTION_BOND_STATE_CHANGED` 미수신

- **심각도**: 🟠 High
- **분류**: 안정성+UX
- **근거**: 전체 코드베이스 grep 결과 `ACTION_BOND_STATE_CHANGED` 사용 없음. `BluetoothConnectionManager`는 `ACTION_FOUND/ACTION_DISCOVERY_STARTED/FINISHED`만 등록(L162-166).
- **영향**: 사용자가 시스템 설정에서 페어링을 해제하거나, OS가 보안상 해제해도 앱이 모름. `getPairedDevices()`(L68)는 호출 시점만 반환. → 사용자 시나리오: "어제까지 잘 되던 앱이 오늘 갑자기 디바이스 목록에서 사라짐 — 이유 모름."
- **권장**: `BondStateReceiver`를 등록하고 BOND_NONE 전환 시 `_pairedDevices` 갱신 + UI 알림.

### F5. `ACTION_ACL_DISCONNECTED` / `BluetoothAdapter.STATE_OFF` 시 connect 즉시 cleanup 부재

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `MainActivity.kt:46-69`은 `BluetoothAdapter.ACTION_STATE_CHANGED`를 받지만 단지 `chatViewModel.setBluetoothEnabled(false)` 호출만(L59). 진행 중인 RFCOMM 소켓을 강제 close하거나 `onConnectionLost()`를 트리거하지 않음.
- **영향**: 사용자가 BT 어댑터를 OFF → ON 토글하면, 기존 InputStream은 살아있는 듯 보이지만 실제 RFCOMM은 무효화. `read()`가 EOF 또는 IOException으로 깨어나기 전까지 (최악 120s read timeout) 연결이 살아있다고 표시됨.
- **재현**: 채팅 중 시스템 quick settings로 BT OFF → 즉시 ON. 메시지 송신 시도 시 한참 후에야 실패.
- **권장**: `bluetoothStateReceiver`에서 STATE_OFF/TURNING_OFF 시 즉시 `btRepo.disconnect()` 호출 후 ON 복귀 시 사용자에게 재연결 버튼 노출.

### F6. 명시적 사용자 disconnect와 자동 끊김 구분 신호 없음

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `BluetoothRepository.disconnect()` (L354-361)가 `reconnectionManager.cancel()`을 부르므로 사용자가 끊으면 재시도가 멈추는 것은 맞음. 그러나 `onConnectionLost()`(L364-378)는 자동 끊김인지 일시적 끊김인지 구분 없이 무조건 `scheduleReconnect()` 호출. **반대 방향**의 문제 — 사용자가 채팅 화면을 떠나거나 앱이 백그라운드 갈 때 자동 끊김 처리가 없어서, 화면 회전(Activity recreate)/Configuration change 시 `lifecycleScope`가 사라지면 `receiveJob`이 cancel되고 → `isActive`==false라 onConnectionLost()는 호출되지 않으나, `connectionState`는 그대로 CONNECTED로 남음.
- **영향**: 화면 회전 후 다시 진입하면 UI는 "연결됨"인데 실제 read 루프가 죽어 있어 메시지가 안 옴.
- **재현**: 채팅 중 폰 가로/세로 회전 → 메시지 송신 시도.
- **권장**: `BluetoothRepository`를 ApplicationScope/HiltSingleton으로 보유하거나, `Service`(Foreground)로 분리.

### F7. `Foreground Service` 미사용 → Doze/배터리 최적화로 백그라운드에서 OS Kill

- **심각도**: 🔴 Critical
- **분류**: 안정성+UX
- **근거**: `AndroidManifest.xml`에 `<service>` 선언 자체가 없음. `BluetoothRepository`가 `MainActivity.lifecycleScope`로 동작(`MainActivity.kt:105`). 즉 액티비티가 죽으면 RFCOMM도 죽음.
- **영향**: 사용자가 앱을 백그라운드로 보내거나 잠금 화면 진입하면, Doze/Standby 정책에 따라 process가 빠르게 frozen → killed 됨. RPi의 ping이 와도 응답 못 함 → RPi가 90초 후 클라이언트를 끊음. 다음에 사용자가 앱을 열면 "재연결 중..." 또는 ERROR. 시나리오 핵심 질문 "며칠 간헐적으로 사용해도 연결이 되돌아오는가?"의 답이 부정적.
- **재현**: 채팅 후 홈 버튼 → 잠금 → 5분 대기 → 다시 진입. 매번 재연결 발생.
- **권장**: `BluetoothForegroundService`를 추가하여 START_STICKY + 알림 채널("연결 유지 중") 노출. 안드로이드 14+에서는 `foregroundServiceType="connectedDevice"` 명시.
- **관점 1 핸드오프**: 알림 채널/배터리 최적화 화이트리스트 안내 다이얼로그 필요.

### F8. `connect()` 성공 직후 `reconnectionManager.onConnected()` 강제 호출 — 첫 연결과 재연결 경로 결합

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `BluetoothRepository.kt:336`(`reconnectionManager.onConnected()`). 여기서 `onReconnected` 콜백(L116-157)이 항상 실행되어 `messageParser.reset()` → `startReceiveLoop()` → `startInitialization()` → `pendingMessageQueue.drainAll()` 재전송 수행.
- **영향**: 첫 연결 시에도 큐 drain이 호출되는데, 이전 앱 세션에서 누적된 큐가 만약 영속성이 있었다면 첫 연결 시 의도치 않은 재전송 가능. 현재는 `PendingMessageQueue`가 메모리 전용이라 무의미하지만, 향후 영속화하면 첫 연결과 재연결의 의미론적 차이가 무시되어 중복 전송 위험.
- **부수적**: `onReconnected`가 `scope.launch { ... }` 안에 들어 있으므로(L118), `connect()`가 리턴하는 시점에 receive loop가 아직 시작 안 됐을 수 있음. 사용자가 즉시 첫 메시지를 보내려 할 때 InputStream이 준비되지 않을 가능성.

### F9. `onReconnectAttempt` 콜백이 connect 성공 시 `updateConnectionState(CONNECTED)`만 호출, `onReconnected`는 호출 안 함

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `BluetoothRepository.kt:101-115`에서 onReconnectAttempt는 `Result<Unit>`만 반환. `ReconnectionManager.kt:74-81`에서는 success 시 `onConnected()` → `scope.launch { onReconnected() }` 호출.
- **영향**: 단일 책임 측면에서는 OK이지만, **한 가지 미묘한 race**: `connectionManager.connect(addr)`가 success를 반환한 직후 `service.updateConnectionState(CONNECTED)`(L106)를 부르는데, 그 다음 `onConnected()`가 또 같은 동작을 취하지 않음. 그 이전에 무엇인가가 `connectionState`를 읽어 송신 시도하면 receive loop가 아직 없는 상태에서 송신만 발생할 수 있음. 단 자동 재연결 경로에서만 일어나는 매우 짧은 window.

### F10. `read()` 타임아웃이 `withTimeoutOrNull` 코루틴 레벨 — 실제 InputStream은 계속 블록

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `BluetoothRepository.kt:412-436`. `withTimeoutOrNull(BT_READ_TIMEOUT_MS) { withContext(ioDispatcher) { inputStream.read(buffer) } }`.
- **영향**: 코루틴은 120초 후 cancel을 던지지만, **`InputStream.read()`는 InterruptedIOException으로 깨어나지 않을 수 있음**. RFCOMM의 `BluetoothSocket` InputStream은 코루틴 cancel에 응답하지 않아 OS-level read가 그대로 블록 — 그러면 다음 라인 `data == null`로 판별되어 onConnectionLost()는 호출되지만, 백그라운드의 native read 스레드는 살아 있는 좀비. socket.close()를 명시적으로 호출하지 않으면 정리되지 않음.
- **현재 회복 경로**: `onConnectionLost()` → `receiveJob?.cancel()`(L372) → `service.updateConnectionState(DISCONNECTED)` → `scheduleReconnect()` → 재연결 시 `closeConnectionInternal()`(L259, `BluetoothConnectionManager.kt:259`)에서 socket.close() 호출. 따라서 결과적으로는 정리되지만 **120초 + 재시도 백오프 2초 = 122초 동안 연결 끊김 인지 지연**.
- **권장**: read timeout을 만나면 즉시 `service.closeStreams()`(`BluetoothService.kt:168`)를 호출해 native read를 깨우기.

### F11. EOF(`bytesRead == -1`) 시 onConnectionLost 호출되지 않을 가능성

- **심각도**: 🟡 Medium
- **분류**: 안정성
- **근거**: `BluetoothRepository.kt:416-418`에서 `bytesRead == -1`이면 `null`을 리턴. → `data == null` → L438-442 분기로 들어가 `onConnectionLost()` 호출됨. 이 부분은 OK.
- **그러나**: `String(buffer, 0, 0, Charsets.UTF_8)`이 발생하는 경계 케이스(읽었으나 0바이트)를 명시적으로 -1과 동일하게 처리하지 않음. `read()` 계약상 0 반환은 비정상이지만 일부 구현에서 일어남. 빈 문자열을 feed에 넣어도 무해(MessageParser가 `\n` 못 찾으면 그냥 리턴)이므로 무한 busy loop 가능성 — 즉, 0바이트만 계속 반환되면 수신 루프가 CPU를 태움.
- **권장**: `bytesRead <= 0`으로 가드.

### F12. 동시 송신 시 OutputStream race

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `BluetoothService.sendData()` (L102-146)에 `Mutex`/`synchronized` 없음. `BluetoothRepository.sendMessageInternal()`는 `ioDispatcher`로 `withContext`만 감쌈(L549-553). 여러 호출자(예: `sendChat` + 헬스 응답 `sendPong` 동시 발생)가 같은 OutputStream에 동시에 write+flush 가능.
- **영향**: RFCOMM은 줄바꿈으로 구분되므로 두 메시지의 바이트가 인터리브되면 RPi 측에서 JSON 파싱 실패. 흔치 않지만 가능. 특히 ping이 자주 오는 환경에서 chat과 pong 충돌.
- **재현**: 사용자가 메시지를 빠르게 보내는 동안 ping 수신 — 동시 fragment 간섭.
- **권장**: `BluetoothService`에 `sendMutex = Mutex()` 추가, `sendData` 전체를 withLock.

### F13. `PendingMessageQueue`에 영속성 없음 → 앱 재시작 시 큐 손실

- **심각도**: 🟠 High
- **분류**: 안정성
- **근거**: `PendingMessageQueue.kt:24` `ConcurrentLinkedQueue<OutgoingMessage>` 인메모리.
- **영향**: 사용자가 메시지를 입력하고 send 직전 앱이 OS Kill(F7과 결합)되면 메시지 영구 손실. "at-least-once"가 아닌 "best-effort". 사용자에게 "보냄" 표시되었으나 RPi엔 도달하지 않은 좀비 메시지 발생 가능.
- **권장**: Room DB 또는 DataStore에 outbox 테이블, 앱 시작 시 drain.

### F14. `PendingMessageQueue` 가득 차면 silent drop, 사용자 통지 없음

- **심각도**: 🟡 Medium
- **분류**: UX
- **근거**: `PendingMessageQueue.kt:36-40`에서 `messageCount >= 100`이면 `false` 반환. `BluetoothRepository.addToPendingQueue`(L92-96)는 이 false를 무시하고 단지 카운트만 갱신 안 함.
- **영향**: 100건 누적된 상태에서 추가 송신 실패 시 사용자는 그냥 "전송 실패" 메시지만 보고 끝. 100건이 어디서 사라졌는지 모름.
- **권장**: 큐 가득 시 `_errors.emit(BluetoothError("QUEUE_FULL", ...))` 추가.

### F15. 메시지 순서/dedupe 보장 부재 (재전송 시 중복 가능성)

- **심각도**: 🟡 Medium
- **분류**: 안정성
- **근거**: `OutgoingMessage.Chat`에 `clientMsgId`(`IBluetoothRepository.kt:205`)는 있으나, `Setting`/`MicControl`/`WifiConfig`에는 ID 없음. `pendingMessageQueue.drainAll()` 후 sendChat 재호출(L132-137) 시 동일 clientMsgId 보존되지만, 서버 측 dedupe(echo_of_client_msg_id) 미구현이거나 race 시 중복 chat 표시 가능. Setting 등은 dedupe 자체 불가.
- **영향**: 사용자가 같은 설정을 두 번 변경한 것처럼 보일 가능성. 사용자가 보낸 메시지 동일 텍스트 두 줄 생성 가능.
- **재현**: connectionLost 직전 send → 큐에 들어감 → 재연결 후 drain되어 send 됨. 만약 send 실패 직전에 OutputStream에는 도달했으면 RPi엔 두 번 수신.

### F16. INIT_TIMEOUT 후 사용자 액션 없음 — "연결 좀비 상태"

- **심각도**: 🟡 Medium
- **분류**: UX
- **근거**: `BluetoothRepository.kt:498-514`. 15초 내 Status 응답 없으면 errors flow에 `INIT_TIMEOUT` emit하고 그 외 동작 없음. 명시적으로 "재연결 대신 모니터링 계속"으로 의도됨(L502 주석).
- **영향**: RPi가 RFCOMM은 accept했지만 핸들러가 죽었거나 LLM 부하로 응답 안 하는 경우, 사용자는 "연결됨" 상태 + "초기화 응답 대기 중" 토스트만 보고 무엇을 해야 할지 모름. 이 시나리오는 실제로 자주 발생(서버 부팅 직후, RPi 과부하).
- **권장**: 30초 추가 대기 후 onConnectionLost로 강제 재연결 트리거 또는 사용자에게 "다시 연결" 버튼 노출.

### F17. 연결 에러 메시지를 사용자에게 매핑하는 로직 부재

- **심각도**: 🟡 Medium
- **분류**: UX
- **근거**: `BluetoothConnectionManager.kt:332-337`에서 IOException 메시지를 그대로 합쳐 throw. `MainActivity`/`DeviceSelectionScreen`이 받는 텍스트는 "RFCOMM 연결 실패 - Secure: read failed, socket might closed or timeout, read ret: -1, Insecure: ..., Reflection(채널 [2,1,3,4,5]): ..." 같은 구조. 본 보고서 시나리오 핵심 — 흔한 `IOException("read failed, socket might closed or timeout, read ret: -1")`을 사용자에게 의미있는 한국어로 매핑하지 않음.
- **영향**: 사용자는 "왜 안 되는지" 전혀 모름. 디바이스 전원 OFF, RFCOMM 채널 미바인드, 펌웨어 충돌 등을 구분해 안내 못 함.
- **권장**: `BluetoothErrorMapper`를 추가해 메시지 키워드("read failed", "Service discovery failed", "Connection reset")별로 한국어 가이드.

---

## 5. 수정 제안 (각 결함별 구체적 코드 변경 방향)

### F1 — `connect()` 타임아웃

```kotlin
// BluetoothConnectionManager.kt connect() 안에서
withTimeoutOrNull(CONNECT_TIMEOUT_MS /* = 12_000L */) {
    btSocket = device.createRfcommSocketToServiceRecord(SPP_UUID)
    btSocket.connect()
} ?: run {
    try { btSocket?.close() } catch (_: Exception) {}
    throw IOException("Secure RFCOMM connect timeout (${CONNECT_TIMEOUT_MS}ms)")
}
```

3단 폴백 각각에 동일한 withTimeoutOrNull 적용. 단, BluetoothSocket.connect()는 코루틴 cancel에 응답하지 않을 수 있으므로 `socket.close()`를 별도 launch로 동시에 호출하여 native read를 깨우는 방식 병행.

### F3+F4 — bondState 분기 + BondStateReceiver

```kotlin
// BluetoothConnectionManager.kt
if (device.bondState != BluetoothDevice.BOND_BONDED) {
    return@withContext Result.failure(NotPairedException(address))
}

// 새 클래스: BondStateReceiver — onReceive에서 ACTION_BOND_STATE_CHANGED 감지
// _pairedDevices 갱신 → UI에 alert
```

`NotPairedException`을 별도 타입으로 정의해 UI가 매핑 가능하게.

### F5 — BT 어댑터 OFF 시 즉시 cleanup

```kotlin
// MainActivity.bluetoothStateReceiver
BluetoothAdapter.STATE_OFF, BluetoothAdapter.STATE_TURNING_OFF -> {
    chatViewModel.setBluetoothEnabled(false)
    lifecycleScope.launch { btRepo.disconnect() }  // 추가
}
```

### F7 — Foreground Service

`ConnectionForegroundService : Service`를 새로 만들어 `BluetoothRepository`를 보유. `MainActivity`는 bindService로 인터페이스 획득.

```xml
<!-- AndroidManifest.xml -->
<service
    android:name=".bluetooth.ConnectionForegroundService"
    android:foregroundServiceType="connectedDevice"
    android:exported="false" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE" />
<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
```

### F10 — read timeout 시 native 깨우기

```kotlin
val data = withTimeoutOrNull(BT_READ_TIMEOUT_MS) { ... }
if (data == null) {
    Log.e(TAG, "수신 타임아웃 - socket close하여 native read 깨우기")
    service.closeStreams()  // 추가
    onConnectionLost()
    break
}
```

### F12 — sendMutex

```kotlin
// BluetoothService.kt
private val sendMutex = Mutex()
suspend fun sendData(data: String) = sendMutex.withLock {
    /* 기존 본문 */
}
```

`BluetoothRepository.sendMessageInternal`의 호출도 suspend로 통과되므로 인터페이스 변경 최소.

### F13 — outbox 영속화

Room Entity `PendingOutgoingMessage(id, type, payloadJson, createdAt)`. 앱 시작 시 `BluetoothRepository.init`에서 `pendingMessageQueue.addAll(dao.loadAll())`.

### F14 — 큐 풀 시 사용자 통지

```kotlin
private fun addToPendingQueue(message: OutgoingMessage) {
    if (!pendingMessageQueue.add(message)) {
        scope.launch { _errors.emit(BluetoothError("QUEUE_FULL", "전송 대기 메시지가 100건을 초과했습니다.")) }
    } else {
        _pendingMessageCount.value = pendingMessageQueue.size()
    }
}
```

### F16 — INIT_TIMEOUT 강화

```kotlin
delay(BT_INIT_TIMEOUT_MS)
if (!initializationComplete) {
    delay(BT_INIT_FORCE_RECONNECT_GRACE_MS /* 30_000 */)
    if (!initializationComplete) {
        Log.e(TAG, "초기화 응답 누적 ${BT_INIT_TIMEOUT_MS + BT_INIT_FORCE_RECONNECT_GRACE_MS}ms 없음 → 강제 재연결")
        onConnectionLost()
    }
}
```

### F17 — BluetoothErrorMapper

```kotlin
object BluetoothErrorMapper {
    fun toUserMessage(e: Throwable): String = when {
        e is NotPairedException -> "기기와 페어링이 필요합니다. 시스템 설정에서 페어링해 주세요."
        e.message?.contains("read failed") == true -> "기기와 통신이 끊어졌습니다. 디바이스가 켜져 있는지 확인해 주세요."
        e.message?.contains("Service discovery failed") == true -> "기기 서비스를 찾을 수 없습니다. 페어링 상태를 확인해 주세요."
        e.message?.contains("Connection reset") == true -> "디바이스가 연결을 거부했습니다. 잠시 후 다시 시도해 주세요."
        e is TimeoutException -> "응답 시간이 초과되었습니다. 네트워크 또는 디바이스 상태를 확인해 주세요."
        else -> "연결에 실패했습니다. (${e::class.simpleName})"
    }
}
```

---

## 6. 우선순위 매트릭스

| 우선순위 | ID | 결함 | 추정 작업량 |
|---|---|---|---|
| **🔴 Critical** | F1 | connect() 타임아웃 부재 | 0.5d |
| **🔴 Critical** | F7 | Foreground Service 없음 (백그라운드 OS Kill) | 2d (Service 신설+lifecycle 이전) |
| **🟠 High** | F3 | bondState 검증 부재 | 0.5d |
| **🟠 High** | F4 | BOND_STATE_CHANGED 미수신 | 0.5d |
| **🟠 High** | F5 | BT OFF 시 cleanup 부재 | 0.25d |
| **🟠 High** | F6 | 명시적 disconnect/자동 끊김 구분 (Activity scope 의존) | F7과 함께 1d |
| **🟠 High** | F8 | 첫 connect와 reconnect 경로 결합 | 0.5d (분리 리팩) |
| **🟠 High** | F9 | reconnect race window | 0.25d |
| **🟠 High** | F10 | read timeout 시 native 깨우기 부재 | 0.25d |
| **🟠 High** | F12 | sendData OutputStream race | 0.25d |
| **🟠 High** | F13 | PendingMessageQueue 영속성 부재 | 1d (Room 도입) |
| **🟡 Medium** | F11 | bytesRead==0 가드 | 0.1d |
| **🟡 Medium** | F14 | 큐 풀 silent drop | 0.1d |
| **🟡 Medium** | F15 | 메시지 dedupe/순서 | 1d (서버 합의 필요) |
| **🟡 Medium** | F16 | INIT_TIMEOUT 강화 | 0.25d |
| **🟡 Medium** | F17 | 사용자 메시지 매핑 | 0.5d |
| **🟢 Low** | F2 | cancelDiscovery polling | 0.1d |

**총 추정 작업량**: 약 8.6 인일(테스트 제외). Critical+High만 우선 처리하면 6.5 인일.

---

## 7. 시나리오별 안정성 평가 (요청 항목 답변)

### Q1. "사용자가 앱을 며칠 간헐적으로 사용해도 연결이 되돌아오는가?"

**답: 🔴 부정적.** 핵심 원인:
- F7: Foreground Service가 없어 백그라운드 시 OS가 process를 frozen → killed 함. 다시 앱을 열 때마다 `onCreate()`가 새 Repository를 만들고, 자동 연결도 없음(`MainActivity`는 권한만 받고 `loadPairedDevices()`만 호출). 즉 사용자가 매번 디바이스 카드를 다시 탭해야 함.
- 메모리에 마지막 디바이스 주소를 저장하고 자동 reconnect하는 로직이 보이지 않음. `lastAddress`(L72)는 in-memory only.
- F6: Activity scope 의존이라 화면 회전만으로도 연결이 죽음.

### Q2. "페어링이 시스템에서 해제되어도 사용자가 손쉽게 재페어링할 수 있는 신호가 앱에 들어오는가?"

**답: 🔴 부정적.** F4 결함으로 BOND_STATE_CHANGED 미수신. 사용자가 `getPairedDevices()`를 호출(=새로고침 버튼)할 때까지 앱은 모르며, 발견했더라도 "페어링이 필요합니다 → 시스템 설정으로" 같은 액션 가이드 없음(F3, F17).

### Q3. "메시지 손실/중복/순서 꼬임 없는가?"

**답: 🟠 부분적 부정.**
- 손실: F7+F13(앱 죽으면 outbox 손실), F14(큐 풀 시 silent drop). 손실 가능.
- 중복: F15. send 직전 connection lost 시 OutputStream에는 일부 도달했지만 Result.failure로 분류되어 큐에 추가될 수 있음. 같은 메시지가 RPi에 두 번 갈 수 있음. clientMsgId가 있는 chat은 서버 dedupe로 회복 가능, 그 외 setting/mic_control은 회복 불가.
- 순서: F12. 동시 송신 race로 fragment 인터리브 가능. RPi 파싱 실패하면 메시지 자체가 사라짐.

---

## 8. 다른 관점과의 핸드오프

### 관점 1 (UX) — 본 보고서가 발견한 UX 영향 항목
- F3, F17: DeviceSelectionScreen 에러 메시지 매핑이 핵심. "RFCOMM 연결 실패 - Secure: read failed..." 원문은 사용자에게 노출되면 안 됨.
- F4, F14, F16: "디바이스 페어링 해제됨"/"큐 가득"/"초기화 응답 대기"는 모두 새로운 UI 컴포넌트(스낵바, 다이얼로그) 필요.
- F7: Foreground Service 알림 채널 텍스트, 배터리 최적화 화이트리스트 안내 다이얼로그 필요.

### 관점 3 (서버 페어링) — 의존 항목
- 본 보고서 F3에서 "createBond()를 안드로이드에서 호출"하는 옵션을 제시했지만, RPi BlueZ 측 Pairable=true / Discoverable 동작이 보장되어야 함. 서버 페어링 검토 결과를 기반으로 안드로이드 측이 createBond/bondState 흐름을 어디까지 자동화할지 결정 필요.
- F15 dedupe: 서버 측 client_msg_id 처리(echo_of_client_msg_id) 구현 상태 확인 필요. setting/mic_control도 ID 부여를 서버와 합의해야 함.

### 관점 4 (서버 RFCOMM) — 의존 항목
- F1 connect 타임아웃: 서버 측 SDP record가 정상 등록되지 않으면 secure → insecure → reflection 폴백이 무조건 발생. RPi BlueZ의 `Profile1.NewConnection`/SPP 등록 상태 검토 결과로 client측 폴백 순서를 단축할 수 있는지 결정.
- F10 read timeout 후 native 깨우기: 서버측 ping 주기(현재 30s 추정)를 단축하면 client read timeout(120s)보다 훨씬 빨리 끊김 감지 가능. 서버 ping 주기 정책과 함께 결정.
- F12 OutputStream race: 안드로이드 측 sendMutex로 1차 방어하지만, RPi 수신 버퍼가 fragment를 어떻게 처리하는지(`recv(4096)` 한 번에 두 메시지가 합쳐 와도 `\n` 분리하는지)는 서버 검토 결과와 일치 필요.
- F15 메시지 순서: RFCOMM L2CAP은 in-order 전송을 보장하나, 양방향 동시 송신 시 application layer에서 clientMsgId 기반 응답 매칭이 양측 합의로 정의돼야 함.

---

## 9. 결론 한 줄

현재 안드로이드 BT 연결 스택은 **단일 세션 내 짧은 회복(끊김 → 자동 재연결)에는 합리적으로 동작**하지만, **세션 경계(앱 백그라운드/OS Kill/회전/BT 토글/페어링 해제)와 큐의 영속성** 측면에서 사용자가 "며칠 간헐적으로 사용해도 매끄럽게" 경험하기에는 Critical 2건(F1, F7), High 9건이 잔존 — 특히 F7(Foreground Service 부재)이 사용자 체감 안정성의 압도적 병목.
