# BUG-5: RFCOMM 리플렉션 폴백이 잘못된 채널(1)을 하드코딩

**담당**: Android 앱 개발자
**심각도**: P1 (중요)
**상태**: 수정완료
**발견일**: 2026-03-09
**관련 파일**:
- `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt` (라인 302-318)

---

## 1. 증상

RFCOMM 연결의 3단계 폴백(리플렉션 기반 직접 채널 연결)이 **항상 실패**합니다.

```
# Android 로그
21:53:26.952  --- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 (채널 1) ---
21:53:26.952  리플렉션 RFCOMM 소켓 생성 완료 (채널 1)
21:53:26.952  리플렉션 RFCOMM 소켓 연결 시도 (블로킹)...
21:53:29.735  리플렉션 RFCOMM 연결도 실패: IOException: read failed, socket might closed or timeout, read ret: -1
              ↑ 2.78초 후 실패
```

1단계(Secure UUID)와 2단계(Insecure UUID) 모두 SDP 조회 실패로 연결이 안 되는 상황에서, 3단계 리플렉션 폴백이 **마지막 희망**이지만 **잘못된 채널 번호 때문에 이것도 실패**합니다.

---

## 2. 근본 원인

### 2.1 채널 번호 하드코딩 문제

현재 코드 (`BluetoothConnectionManager.kt:302-318`):

```kotlin
// === 3단계: 리플렉션 기반 RFCOMM 폴백 (채널 1 직접 연결) ===
Log.i(TAG, "--- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 (채널 1) ---")
try {
    val method = device.javaClass.getMethod(
        "createRfcommSocket", Int::class.javaPrimitiveType
    )
    btSocket = method.invoke(device, 1) as BluetoothSocket  // ← 채널 1 고정!
    Log.d(TAG, "리플렉션 RFCOMM 소켓 생성 완료 (채널 1)")
    Log.d(TAG, "리플렉션 RFCOMM 소켓 연결 시도 (블로킹)...")
    btSocket.connect()
    // ...
} catch (reflectionEx: Exception) {
    // ...
    throw secureEx  // ← 1단계 예외를 재발생 (3단계 실패 원인이 손실됨)
}
```

**문제점**:

| 항목 | 값 | 설명 |
|------|-----|------|
| Android 리플렉션 채널 | `1` (하드코딩) | `BluetoothConnectionManager.kt:306` |
| 서버 실제 채널 | `2` (PORT_ANY 할당) | `server.py:104`, 서버 로그: `port=2` |
| **결과** | **채널 불일치** | 채널 1에는 서비스가 없으므로 연결 실패 |

### 2.2 서버의 동적 포트 할당

서버 코드 (`server.py:103-113`):

```python
self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
self._bt_socket.bind(("", bluetooth.PORT_ANY))  # ← OS가 동적으로 포트 할당
self._bt_socket.listen(1)
# ...
port = self._bt_socket.getsockname()[1]  # 할당된 포트 확인 (현재 2)
```

`bluetooth.PORT_ANY`는 OS가 사용 가능한 RFCOMM 채널을 자동 할당합니다. 현재는 채널 2가 할당되지만, **서버 재시작 시 다른 채널이 할당될 수 있습니다** (1~30 범위).

### 2.3 추가 문제: 예외 정보 손실

라인 317에서 `throw secureEx`로 1단계 예외를 재발생시킵니다. 3단계 리플렉션의 실패 원인(`reflectionEx`)은 로그에만 남고, 호출자에게는 1단계 Secure RFCOMM의 예외가 전달됩니다. 이로 인해 **실제 실패 원인 추적이 어렵습니다**.

---

## 3. 영향 범위

- SDP 서비스가 정상 등록된 환경에서는 1단계 또는 2단계에서 연결 성공하므로 영향 없음
- **SDP 서비스가 등록되지 않은 환경** (BUG-4 참조)에서는 3단계가 마지막 희망인데, 채널 불일치로 인해 **모든 연결이 실패**
- 서버가 채널 1에서 우연히 리스닝하는 경우에만 3단계가 성공 (확률 약 1/30)

---

## 4. 수정 방안

### 4.1 다중 채널 순차 시도 (권장)

SDP가 실패한 경우를 대비하여, 리플렉션 폴백에서 **여러 채널을 순차적으로 시도**합니다.

```kotlin
// === 3단계: 리플렉션 기반 RFCOMM 폴백 (다중 채널 시도) ===
Log.i(TAG, "--- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 ---")
val rfcommChannels = intArrayOf(2, 1, 3, 4, 5)  // 서버 기본 채널 2를 최우선
var lastReflectionEx: Exception? = null

for (channel in rfcommChannels) {
    try {
        val method = device.javaClass.getMethod(
            "createRfcommSocket", Int::class.javaPrimitiveType
        )
        btSocket = method.invoke(device, channel) as BluetoothSocket
        Log.d(TAG, "리플렉션 RFCOMM 소켓 생성 완료 (채널 $channel)")
        Log.d(TAG, "리플렉션 RFCOMM 소켓 연결 시도 (블로킹)...")
        btSocket.connect()
        Log.i(TAG, "리플렉션 RFCOMM 연결 성공! (채널 $channel)")
        connected = true
        break
    } catch (e: Exception) {
        Log.w(TAG, "리플렉션 RFCOMM 채널 $channel 실패: ${e.message}")
        lastReflectionEx = e
        try { btSocket?.close() } catch (_: Exception) {}
        btSocket = null
    }
}

if (!connected) {
    Log.e(TAG, "리플렉션 RFCOMM 모든 채널 시도 실패")
    // 모든 단계의 실패를 종합한 예외 메시지
    throw IOException(
        "RFCOMM 연결 실패: Secure(${secureEx.message}), " +
        "Insecure(${insecureEx.message}), " +
        "Reflection(${lastReflectionEx?.message})"
    )
}
```

### 4.2 채널 시도 순서 근거

| 우선순위 | 채널 | 근거 |
|---------|------|------|
| 1 | **2** | 서버가 `PORT_ANY`로 바인딩 시 가장 자주 할당되는 채널 |
| 2 | **1** | RFCOMM 기본 채널, 일부 SPP 서버 기본값 |
| 3 | **3** | 채널 2가 이미 사용 중일 때 다음 할당 후보 |
| 4 | **4** | 추가 폴백 |
| 5 | **5** | 추가 폴백 |

> **참고**: RFCOMM 채널 범위는 1~30이지만, 대부분의 SPP 서버는 1~5 범위를 사용합니다. 6 이상은 시도해도 성공 확률이 매우 낮아 시간 낭비입니다.

### 4.3 예외 정보 개선

현재 `throw secureEx` (라인 317)를 수정하여 모든 단계의 실패 정보를 포함합니다:

```kotlin
// 변경 전:
throw secureEx  // 1단계 예외만 전달

// 변경 후:
throw IOException(
    "RFCOMM 연결 실패 - " +
    "Secure: ${secureEx.message}, " +
    "Insecure: ${insecureEx.message}, " +
    "Reflection: ${lastReflectionEx?.message}"
)
```

---

## 5. 전체 수정 코드

`BluetoothConnectionManager.kt`의 3단계 폴백 부분 (라인 302-318)을 아래로 교체:

```kotlin
// === 3단계: 리플렉션 기반 RFCOMM 폴백 (다중 채널 순차 시도) ===
Log.i(TAG, "--- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 ---")
val rfcommChannels = intArrayOf(2, 1, 3, 4, 5)
var lastReflectionEx: Exception? = null

for (channel in rfcommChannels) {
    try {
        val method = device.javaClass.getMethod(
            "createRfcommSocket", Int::class.javaPrimitiveType
        )
        btSocket = method.invoke(device, channel) as BluetoothSocket
        Log.d(TAG, "리플렉션 RFCOMM 소켓 생성 완료 (채널 $channel)")
        Log.d(TAG, "리플렉션 RFCOMM 소켓 연결 시도 (블로킹)...")
        btSocket.connect()
        Log.i(TAG, "리플렉션 RFCOMM 연결 성공! (채널 $channel)")
        connected = true
        break
    } catch (chEx: Exception) {
        Log.w(TAG, "리플렉션 RFCOMM 채널 $channel 실패: ${chEx::class.simpleName}: ${chEx.message}")
        lastReflectionEx = chEx
        try { btSocket?.close() } catch (_: Exception) {}
        btSocket = null
    }
}

if (!connected) {
    Log.e(TAG, "리플렉션 RFCOMM 모든 채널(${rfcommChannels.toList()}) 시도 실패")
    throw IOException(
        "RFCOMM 연결 실패 - " +
        "Secure: ${secureEx.message}, " +
        "Insecure: ${insecureEx.message}, " +
        "Reflection(채널 ${rfcommChannels.toList()}): ${lastReflectionEx?.message}"
    )
}
```

---

## 6. 검증 방법

### 6.1 로그 확인

수정 후 연결 시도 시 아래와 같은 로그가 출력되어야 합니다:

```
I  --- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 ---
W  리플렉션 RFCOMM 채널 2 실패: IOException: ...   ← 또는
I  리플렉션 RFCOMM 연결 성공! (채널 2)             ← 채널 2에서 성공
```

### 6.2 서버가 다른 채널에서 리스닝하는 경우

서버 로그에서 실제 포트를 확인합니다:
```
RFCOMM 서버 시작: port=3, name=EmotionalChat
```

이 경우 Android 로그에서:
```
W  리플렉션 RFCOMM 채널 2 실패: ...
W  리플렉션 RFCOMM 채널 1 실패: ...
I  리플렉션 RFCOMM 연결 성공! (채널 3)  ← 채널 3에서 성공
```

---

## 7. 관련 버그

- **BUG-4** (SDP 등록 실패): SDP가 정상 작동하면 1단계/2단계에서 연결 성공하여 이 버그가 트리거되지 않음
- **BUG-6** (미페어링 상태): 페어링이 완료되어야 Secure RFCOMM이 성공함
- 3개 버그가 **동시에 존재**하여 모든 연결 경로가 차단된 상태
