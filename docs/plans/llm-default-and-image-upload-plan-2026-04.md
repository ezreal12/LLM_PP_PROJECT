# 플랜: LLM 기본 모델 변경 + 안드로이드 이미지 업로드 지원

> **For Claude:** REQUIRED SUB-SKILL: Use `superpowers:dispatching-parallel-agents` for parallel groups, and `superpowers:subagent-driven-development` for sequential steps within a group. See **§9 병렬 실행 전략**.

**Goal:** 안드로이드 설정에서 사용자가 LLM 모델을 선택할 수 있게 하고(기본값 `openai/gpt-5-mini`), 채팅 화면에서 이미지를 첨부하여 멀티모달 LLM에 전달한다.

**Architecture:** 안드로이드 PhotoPicker → JPEG 압축(q85, 1024px) → BT JSON line 청크 전송(`image_stream_start/chunk/stop`) → 서버 누적 버퍼 → OpenAI Chat Completions 멀티모달 메시지(`content=[text, image_url]`).

**Tech Stack:** Kotlin/Compose, Material3 ExposedDropdownMenu, androidx.exifinterface, coil-compose, Python LangChain `ChatOpenAI`, OpenRouter API.

> 작성일: 2026-04-26 (§9 병렬 실행 전략 추가: 같은 날)
> 작성자: Claude Code
> 관련 보고서: `docs/llm-default-model-migration-report-2026-04.md`
> 메모리 참조:
> - `memory/openrouter-openai-vision-models-cost-comparison-2026-04.md`
> - `memory/openrouter-openai-multimodal-image-input-api-guide-2026-04.md`
> - `memory/android-rpi-bluetooth-rfcomm-large-binary-image-transfer-protocol.md`

## 0. 작업 개요

| Task | 목적 | 영향 범위 |
|------|------|---------|
| **Task A** | LLM 기본 모델을 `openai/gpt-5-mini`로 변경, 안드로이드 설정 화면에서 사용자가 모델 선택 가능 | 서버 settings.json + 안드로이드 SettingsScreen / AppSettings |
| **Task B** | 안드로이드에서 이미지 업로드 → BT 전송 → 서버 → OpenRouter LLM에 멀티모달 메시지 전달 | 안드로이드 ChatScreen/Bluetooth/Manifest + 서버 protocol/handler/orchestrator/llm-engine |

## 1. 기술적 결정 사항 (사전 확정)

### 1-1. 기본 모델
- **`openai/gpt-5-mini`** 채택 (가성비·이미지·한국어 균형, 별도 보고서 참조)
- 사용자가 안드로이드 설정에서 변경 가능 (드롭다운)
- 폴백/대안 모델: `openai/gpt-4.1-mini`, `openai/gpt-5-nano`, `openai/gpt-4.1-nano`, `google/gemini-2.5-flash-lite`(현재 기본값 유지)

### 1-2. 이미지 BT 전송 프로토콜
조사 결과 두 가지 옵션 검토:
| 옵션 | 장점 | 단점 |
|------|------|------|
| (A) **JSON line + Base64 청크 분할** | 기존 `audio_chunk` 패턴 재사용, 프로토콜 변경 최소 | 33% payload 팽창, JSON 파서 부담 |
| (B) **멀티프레임 length-prefix binary** | 효율 최고 (오버헤드 5바이트) | 프로토콜 호환성 깨짐, 양쪽 모두 큰 변경 |

**결정**: **(A) JSON line + Base64 청크** 채택
- 이유:
  1. 기존 `audio_chunk` 프로토콜 패턴(`data` Base64, `seq` 청크 인덱스)과 완벽 일치 → 학습/유지보수 비용 최소
  2. JPEG 압축(q85, 단변 1024px) 후 100~300KB 수준 → Base64 33% 팽창해도 실용적
  3. RFCOMM 단일 채널 유지, BT MTU 32KB 이내 청크 보장 가능
  4. 기존 protocol.py `_MAX_PACKET_SIZE = 32 * 1024` 정책 활용

### 1-3. 이미지 압축 정책 (안드로이드)
- 포맷: **JPEG, quality=85**
- 최대 단변: **1024px** (긴 변)
- 회전 보정: EXIF orientation 적용
- 청크 크기: **16KB** (Base64 인코딩 후 ~22KB → 32KB MTU 내)
- 최대 원본 크기: **5MB** (압축 전 검증)

### 1-4. LLM 멀티모달 메시지 포맷
LangChain `HumanMessage(content=list)` 포맷:
```python
HumanMessage(content=[
    {"type": "text", "text": user_message},
    {"type": "image_url", "image_url": {
        "url": f"data:image/jpeg;base64,{b64}",
        "detail": "low"  # 비용 최적화 (512×512 축소, 고정 토큰)
    }}
])
```
- `detail`: 기본 `low` (비용 최적화). 향후 settings로 조정 가능.
- OpenRouter는 OpenAI 호환이라 prefix `openai/` 모델만 동작

---

## 2. Task A — LLM 기본 모델 변경 + 안드로이드 드롭다운

### A-1. 서버: 기본값 변경
**파일**: `emotional-chat/config/settings.json`
```diff
   "llm": {
-    "model": "google/gemini-2.5-flash-lite",
+    "model": "openai/gpt-5-mini",
     "temperature": 0.8,
     "max_tokens": 65536
   },
```
- `src/core/config.py`의 `DEFAULT_SETTINGS`에도 동일하게 반영 (해당 위치 검색 후 수정)

**검증**:
- `python -c "import json; print(json.load(open('config/settings.json'))['llm']['model'])"`
- 서버 시작 시 로그에 `LLM 요청 시작 (model=openai/gpt-5-mini)` 확인

### A-2. 안드로이드: AppSettings 기본값 동기화
**파일**: `android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt:16`
```diff
-    val llmModel: String = "google/gemini-2.5-flash-lite",
+    val llmModel: String = "openai/gpt-5-mini",
```
- `fromMap`/`toMap`에는 `"llm_model"` 키가 이미 존재하므로 BT 동기화 변경 불필요

### A-3. 안드로이드: 모델 선택 드롭다운 UI
**파일**: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt:236-242`

기존 `OutlinedTextField` → `ExposedDropdownMenuBox` (Material3) 로 교체.

**선택지 상수** — 새 파일 또는 기존 적절한 위치:
```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/LlmModelOptions.kt
object LlmModelOptions {
    data class Option(val id: String, val label: String, val supportsImage: Boolean)

    val ALL = listOf(
        Option("openai/gpt-5-mini",          "GPT-5 mini (추천, 이미지)", true),
        Option("openai/gpt-4.1-mini",        "GPT-4.1 mini (1M ctx, 이미지)", true),
        Option("openai/gpt-5-nano",          "GPT-5 nano (저렴, 이미지)", true),
        Option("openai/gpt-4.1-nano",        "GPT-4.1 nano (저렴, 이미지)", true),
        Option("openai/gpt-5",               "GPT-5 (플래그십, 이미지)", true),
        Option("google/gemini-2.5-flash-lite","Gemini 2.5 Flash Lite (텍스트)", false),
    )
    fun findById(id: String) = ALL.firstOrNull { it.id == id }
}
```

**드롭다운 컴포저블 (SettingsScreen.kt 내부)**:
```kotlin
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LlmModelDropdown(
    selectedId: String,
    onChange: (String) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    val current = LlmModelOptions.findById(selectedId)
        ?: LlmModelOptions.Option(selectedId, selectedId, false)

    ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = it }) {
        OutlinedTextField(
            value = current.label,
            onValueChange = {},
            readOnly = true,
            label = { Text("LLM 모델") },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) },
            modifier = Modifier.menuAnchor().fillMaxWidth(),
        )
        ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            LlmModelOptions.ALL.forEach { opt ->
                DropdownMenuItem(
                    text = {
                        Column {
                            Text(opt.label)
                            Text(opt.id, style = MaterialTheme.typography.bodySmall)
                        }
                    },
                    onClick = { onChange(opt.id); expanded = false }
                )
            }
        }
    }
}
```

**기존 LLM 섹션 교체** (라인 236-242 부근):
```diff
- SettingsTextRow(
-     label = "LLM 모델",
-     value = currentSettings.llmModel,
-     onValueChange = { onSettingChange("llm_model", it) }
- )
+ LlmModelDropdown(
+     selectedId = currentSettings.llmModel,
+     onChange = { onSettingChange("llm_model", it) },
+ )
```

### A-4. 검증 (Task A)
- 안드로이드 빌드 성공 (`./gradlew assembleDebug`)
- 앱 실행 → 설정 화면 → 드롭다운에서 모델 선택 → BT로 서버에 `setting{key:llm_model, value:openai/gpt-5-mini}` 전송 확인
- 서버 로그: `LLM 요청 시작 (model=openai/gpt-5-mini)` 출력 확인
- 채팅 화면에서 "안녕" → 정상 응답 확인

---

## 3. Task B — 안드로이드 이미지 업로드 → 서버 → LLM 전송

### B-1. 안드로이드 권한 추가
**파일**: `android/app/src/main/AndroidManifest.xml`
```xml
<!-- API 33+ -->
<uses-permission android:name="android.permission.READ_MEDIA_IMAGES" />
<!-- API <33 호환 (필요 시 maxSdkVersion="32") -->
<uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE"
    android:maxSdkVersion="32" />
```

> **중요**: `ActivityResultContracts.PickVisualMedia`(PhotoPicker, Android 13+)는 **권한 없이도 동작**한다. 권한은 Coil 등으로 임의 URI 로드 시에만 필요. 실용적으로 우선 PhotoPicker만으로 시작하고 권한 요청은 보조용.

### B-2. 이미지 압축 유틸 신규 작성
**신규 파일**: `android/app/src/main/java/com/emotionalchat/util/ImageCompressor.kt`
```kotlin
package com.emotionalchat.util

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayOutputStream

object ImageCompressor {
    private const val MAX_DIM = 1024
    private const val JPEG_QUALITY = 85
    private const val MAX_INPUT_BYTES = 5 * 1024 * 1024  // 5MB

    /** Uri → JPEG 바이트 (회전 보정, 단변 1024px, q85) */
    fun compressToJpeg(context: Context, uri: Uri): Result<ByteArray> = runCatching {
        val cr = context.contentResolver

        // 1) 입력 크기 sanity check
        cr.openAssetFileDescriptor(uri, "r")?.use {
            require(it.length <= MAX_INPUT_BYTES) { "이미지가 너무 큼 (>5MB)" }
        }

        // 2) bounds-only decode → sample size 결정
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, bounds) }
        val sample = computeInSampleSize(bounds.outWidth, bounds.outHeight, MAX_DIM)

        // 3) 실제 decode (downsampled)
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bmp = cr.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, opts) }
            ?: error("Bitmap decode 실패")

        // 4) EXIF rotation
        val rotated = applyExifRotation(context, uri, bmp)

        // 5) 단변 정확히 MAX_DIM 이내로 추가 스케일
        val scaled = scaleWithin(rotated, MAX_DIM)

        // 6) JPEG 인코딩
        val baos = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, baos)
        if (rotated !== bmp) bmp.recycle()
        if (scaled !== rotated) rotated.recycle()
        scaled.recycle()
        baos.toByteArray()
    }

    private fun computeInSampleSize(w: Int, h: Int, target: Int): Int {
        var s = 1
        while ((w / s) > target * 2 && (h / s) > target * 2) s *= 2
        return s
    }

    private fun scaleWithin(bmp: Bitmap, maxDim: Int): Bitmap {
        val w = bmp.width; val h = bmp.height
        val long = maxOf(w, h)
        if (long <= maxDim) return bmp
        val ratio = maxDim.toFloat() / long
        return Bitmap.createScaledBitmap(bmp, (w * ratio).toInt(), (h * ratio).toInt(), true)
    }

    private fun applyExifRotation(ctx: Context, uri: Uri, bmp: Bitmap): Bitmap {
        val orientation = ctx.contentResolver.openInputStream(uri).use {
            ExifInterface(it!!).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }
        val deg = when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> 90f
            ExifInterface.ORIENTATION_ROTATE_180 -> 180f
            ExifInterface.ORIENTATION_ROTATE_270 -> 270f
            else -> return bmp
        }
        val m = Matrix().apply { postRotate(deg) }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
    }
}
```

**의존성 추가** (`android/app/build.gradle.kts`):
```kotlin
implementation("androidx.exifinterface:exifinterface:1.3.7")
```

### B-3. ChatMessage / OutgoingMessage 모델 확장
**파일**: `android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt`
```kotlin
data class ChatMessage(
    val id: String,
    val serverMessageId: String?,
    val text: String,
    val isFromUser: Boolean,
    val emotion: String = "neutral",
    val source: MessageSource = MessageSource.TEXT,
    val timestamp: Long = System.currentTimeMillis(),
    val imageThumbnailBase64: String? = null,  // ← 신규: UI 표시용 썸네일
)
```

**파일**: `android/app/src/main/java/com/emotionalchat/data/bluetooth/BtMessage.kt` 또는 동등 위치
```kotlin
sealed class OutgoingMessage {
    // ...
    data class ImageStreamStart(
        override val type: String = "image_stream_start",
        val imageId: String,
        val totalChunks: Int,
        val totalBytes: Int,
        val mimeType: String = "image/jpeg",
        val text: String,                  // 이미지에 동봉되는 사용자 텍스트
        val width: Int,
        val height: Int,
    ) : OutgoingMessage()

    data class ImageChunk(
        override val type: String = "image_chunk",
        val imageId: String,
        val seq: Int,
        val data: String,  // Base64
    ) : OutgoingMessage()

    data class ImageStreamStop(
        override val type: String = "image_stream_stop",
        val imageId: String,
    ) : OutgoingMessage()
}
```

**프로토콜 직렬화** (`MessageProtocol.kt`): 위 3종을 buildJsonObject로 추가.

### B-4. ChatViewModel: 이미지 전송 로직
**파일**: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt`
```kotlin
private val CHUNK_BYTES = 16 * 1024  // 16KB 원본 → ~22KB Base64

fun sendImageMessage(jpeg: ByteArray, text: String, width: Int, height: Int) {
    viewModelScope.launch {
        val imageId = UUID.randomUUID().toString()
        val totalChunks = (jpeg.size + CHUNK_BYTES - 1) / CHUNK_BYTES

        // 낙관적 UI: 썸네일 base64는 작게 (200×200 정도) 별도 생성도 가능, 우선 풀 Base64 사용
        val thumb = Base64.encodeToString(jpeg, Base64.NO_WRAP)  // UI 표시용
        chatRepo.addMessage(
            ChatMessage.fromUser(text).copy(imageThumbnailBase64 = thumb)
        )
        _inputText.value = ""

        // 1) start
        btRepo.send(OutgoingMessage.ImageStreamStart(
            imageId = imageId,
            totalChunks = totalChunks,
            totalBytes = jpeg.size,
            text = text,
            width = width,
            height = height,
        ))

        // 2) chunks
        for (i in 0 until totalChunks) {
            val from = i * CHUNK_BYTES
            val to = minOf(from + CHUNK_BYTES, jpeg.size)
            val b64 = Base64.encodeToString(jpeg, from, to - from, Base64.NO_WRAP)
            btRepo.send(OutgoingMessage.ImageChunk(imageId = imageId, seq = i, data = b64))
        }

        // 3) stop
        btRepo.send(OutgoingMessage.ImageStreamStop(imageId = imageId))
    }
}
```

### B-5. ChatScreen: 이미지 첨부 UI
**파일**: `android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt`

`ChatInputBar` 좌측 마이크 버튼 옆에 이미지 첨부 IconButton 추가:
```kotlin
val context = LocalContext.current
val scope = rememberCoroutineScope()
var pendingImage by remember { mutableStateOf<ByteArray?>(null) }
var pendingDim by remember { mutableStateOf(0 to 0) }

val pickImageLauncher = rememberLauncherForActivityResult(
    ActivityResultContracts.PickVisualMedia()
) { uri: Uri? ->
    if (uri != null) {
        scope.launch(Dispatchers.IO) {
            ImageCompressor.compressToJpeg(context, uri)
                .onSuccess { bytes ->
                    val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
                    pendingImage = bytes
                    pendingDim = opts.outWidth to opts.outHeight
                }
                .onFailure { /* 토스트로 에러 표시 */ }
        }
    }
}

// IconButton in input row
IconButton(onClick = {
    pickImageLauncher.launch(
        PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
    )
}) { Icon(Icons.Default.AttachFile, contentDescription = "이미지 첨부") }

// 첨부된 이미지 미리보기 (입력창 위)
pendingImage?.let { bytes ->
    Row {
        Image(
            painter = rememberAsyncImagePainter(bytes),
            contentDescription = null,
            modifier = Modifier.size(80.dp)
        )
        IconButton(onClick = { pendingImage = null }) {
            Icon(Icons.Default.Close, contentDescription = "첨부 취소")
        }
    }
}

// 전송 버튼 onClick:
val img = pendingImage
if (img != null) {
    chatViewModel.sendImageMessage(img, inputText, pendingDim.first, pendingDim.second)
    pendingImage = null
} else {
    chatViewModel.sendMessage()
}
```

> Coil 의존성 추가: `implementation("io.coil-kt:coil-compose:2.7.0")` (썸네일 표시용)

### B-6. 서버: 프로토콜 추가
**파일**: `emotional-chat/src/bluetooth/protocol.py`
```python
class MessageType:
    # 기존
    CHAT = "chat"
    AUDIO_CHUNK = "audio_chunk"
    # 신규
    IMAGE_STREAM_START = "image_stream_start"
    IMAGE_CHUNK = "image_chunk"
    IMAGE_STREAM_STOP = "image_stream_stop"
```

### B-7. 서버: 이미지 버퍼 + 핸들러
**신규 파일**: `emotional-chat/src/bluetooth/image_buffer.py`
```python
"""이미지 청크 누적 버퍼 (RemoteAudioBuffer 패턴 참조)"""
from __future__ import annotations
import base64
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

@dataclass
class ImageBuffer:
    image_id: str
    total_chunks: int
    total_bytes: int
    mime_type: str
    text: str
    width: int
    height: int
    chunks: dict[int, bytes] = field(default_factory=dict)

    def add_chunk(self, seq: int, b64: str) -> None:
        if seq in self.chunks:
            logger.warning("이미지 청크 중복 seq=%d", seq)
            return
        self.chunks[seq] = base64.b64decode(b64)

    def is_complete(self) -> bool:
        return len(self.chunks) == self.total_chunks

    def assemble(self) -> Optional[bytes]:
        if not self.is_complete():
            return None
        ordered = b"".join(self.chunks[i] for i in range(self.total_chunks))
        if len(ordered) != self.total_bytes:
            logger.error("이미지 크기 불일치 expected=%d got=%d",
                         self.total_bytes, len(ordered))
            return None
        return ordered
```

**파일**: `emotional-chat/src/bluetooth/handler.py` (또는 동등 위치) — 콜백 등록:
```python
self._on_image_upload: Optional[Callable[[ImagePayload], Awaitable[None]]] = None

async def _handle(self, msg: dict):
    t = msg.get("type")
    if t == MessageType.IMAGE_STREAM_START:
        self._image_buffer = ImageBuffer(
            image_id=msg["imageId"],
            total_chunks=msg["totalChunks"],
            total_bytes=msg["totalBytes"],
            mime_type=msg.get("mimeType", "image/jpeg"),
            text=msg.get("text", ""),
            width=msg.get("width", 0),
            height=msg.get("height", 0),
        )
    elif t == MessageType.IMAGE_CHUNK:
        if self._image_buffer and self._image_buffer.image_id == msg["imageId"]:
            self._image_buffer.add_chunk(msg["seq"], msg["data"])
    elif t == MessageType.IMAGE_STREAM_STOP:
        buf = self._image_buffer
        self._image_buffer = None
        if buf and buf.is_complete() and self._on_image_upload:
            data = buf.assemble()
            await self._on_image_upload(ImagePayload(
                bytes_=data, mime=buf.mime_type, text=buf.text,
                width=buf.width, height=buf.height,
            ))
        else:
            logger.error("이미지 누락된 청크: %s/%s",
                         len(buf.chunks) if buf else 0,
                         buf.total_chunks if buf else 0)
```

### B-8. 서버: 오케스트레이터 — 이미지 + 텍스트 처리
**파일**: `emotional-chat/src/core/orchestrator.py`

```python
@dataclass
class ImagePayload:
    bytes_: bytes
    mime: str
    text: str
    width: int
    height: int

# 콜백 등록
self._bt.set_image_upload_callback(self._on_image)

async def _on_image(self, payload: ImagePayload):
    logger.info("이미지 수신: %d bytes, %dx%d, text='%s'",
                len(payload.bytes_), payload.width, payload.height,
                payload.text[:30])

    b64 = base64.b64encode(payload.bytes_).decode("ascii")
    data_url = f"data:{payload.mime};base64,{b64}"

    # 텍스트 처리 흐름 재사용. 멀티모달 인자만 추가
    await self._process_message(
        text=payload.text or "이 이미지를 봐줘.",
        source="text",
        image_data_urls=[data_url],
    )
```

`_process_message` 시그니처 확장:
```python
async def _process_message(
    self,
    text: str,
    source: str,
    image_data_urls: list[str] | None = None,
):
    # ... 기존 메모리 검색, 시스템 프롬프트 빌드 ...
    response = await self._llm.chat(
        user_message=text,
        system_prompt=system_prompt,
        history=history,
        image_data_urls=image_data_urls,  # 신규
    )
```

### B-9. 서버: LLM 엔진 멀티모달 지원
**파일**: `emotional-chat/src/llm/engine.py`

```python
async def chat(
    self,
    user_message: str,
    system_prompt: str,
    history: list[dict],
    image_data_urls: list[str] | None = None,
) -> LLMResponse:
    try:
        messages = [SystemMessage(content=system_prompt)]
        for msg in history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))

        # 멀티모달 user message
        if image_data_urls:
            content_parts: list[dict] = [{"type": "text", "text": user_message}]
            for url in image_data_urls:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": url, "detail": "low"},
                })
            messages.append(HumanMessage(content=content_parts))
            logger.info("LLM 멀티모달 요청 (이미지 %d장)", len(image_data_urls))
        else:
            messages.append(HumanMessage(content=user_message))

        response = await self._llm.ainvoke(messages)
        # ... 기존 응답 파싱 동일 ...
```

> **모델 호환성 검증 필요**: `openai/gpt-5-mini`, `openai/gpt-4.1-mini` 등 OpenAI 모델은 LangChain ChatOpenAI를 통해 멀티모달 동작. 만약 사용자가 `google/gemini-...` 모델을 선택했고 이미지를 보내면 LLM이 무시할 수 있음 → 사전 가드 필요:

```python
# orchestrator._on_image() 시작부에 추가
selected_model = self._llm.model_id  # property 노출 필요
opt = is_vision_model(selected_model)
if not opt:
    await self._bt.send_error("현재 LLM 모델은 이미지를 지원하지 않습니다. 설정에서 GPT 모델로 변경하세요.")
    return
```

`is_vision_model()`은 LlmModelOptions에 대응되는 서버 측 화이트리스트 (또는 모델 ID prefix `openai/gpt-5*`, `openai/gpt-4.1*` 매칭).

### B-10. 서버: 대화 히스토리에 이미지 메타 보존 (선택)
- **MVP**: 이미지는 1턴만 컨텍스트에 들어가고 다음 턴부터 텍스트만 유지 (history 부풀리기 방지)
- 이유: data URL이 history에 누적되면 매 호출마다 토큰 폭주
- 구현: `ConversationStore.add_user_entry(text=text, has_image=True)` — 텍스트 + `[이미지 첨부됨]` 마커만 저장. LLM history 빌드 시 이미지 data URL은 제외하고 마커 텍스트만.

### B-11. 의존성 점검
**서버**: `requirements.txt` 변경 없음 (LangChain 0.3+은 멀티모달 content list 이미 지원)
**안드로이드** (`android/app/build.gradle.kts`):
```kotlin
implementation("androidx.exifinterface:exifinterface:1.3.7")
implementation("io.coil-kt:coil-compose:2.7.0")
```

---

## 4. 구현 단계 (실행 순서)

### Phase 1 — Task A (LLM 모델 변경, 단순)
1. 서버 settings.json + config.py 기본값 변경
2. 안드로이드 AppSettings 기본값 변경
3. LlmModelOptions 신규 + SettingsScreen 드롭다운 교체
4. **검증**: APK 빌드 → 설치 → 모델 선택 → 채팅 → 서버 로그 확인

### Phase 2 — Task B 인프라 (프로토콜·압축·핸들러)
5. 안드로이드 Manifest 권한 추가
6. ImageCompressor 유틸 + exifinterface 의존성
7. OutgoingMessage / MessageProtocol에 이미지 3종 메시지 추가
8. 서버 protocol.py에 MessageType 추가
9. 서버 image_buffer.py 신규
10. 서버 handler.py에 콜백 + 청크 누적 로직

### Phase 3 — Task B UI/통합
11. ChatViewModel.sendImageMessage 추가
12. ChatScreen에 PickVisualMedia 런처 + 첨부 UI + 미리보기
13. ChatMessage에 imageThumbnailBase64 필드 + 메시지 버블 이미지 표시
14. orchestrator._on_image + _process_message 멀티모달 인자
15. engine.py chat() 멀티모달 메시지 빌드
16. is_vision_model 가드

### Phase 4 — 검증
17. **백엔드 단독 테스트** (curl + Python): 가짜 이미지 청크 직접 핸들러에 주입 → orchestrator → LLM → 응답 OK
18. **실기 E2E** (Mobile MCP, devtools-mcp-testing 스킬 적용 불가 — 모바일이므로 Mobile MCP 사용):
    - 앱 설치 → 디바이스 연결 → 설정에서 `openai/gpt-5-mini` 선택
    - 채팅 화면 → 이미지 첨부 → 전송
    - 스크린샷: 첨부 미리보기, 전송 후 메시지 버블에 이미지 표시
    - 서버 로그: `이미지 수신: NNN bytes`, `LLM 멀티모달 요청 (이미지 1장)`
    - LLM 응답이 이미지 내용을 반영하는지 확인 (예: 사진 속 사물 언급)

### 검증 체크리스트 (verification-before-completion)
- [ ] 안드로이드 빌드 통과 (`./gradlew assembleDebug`)
- [ ] Python 단위 테스트 통과 (`python -m pytest tests/ -v`)
- [ ] 모델 변경 BT 메시지 → 서버 로그 model 변경 확인
- [ ] 이미지 청크 누적 → assemble 시 byte 수 일치
- [ ] LLM 호출 메시지 빌드 시 image_url 객체 포함 (디버그 로그)
- [ ] 응답 시간 합리적 (이미지 1장 < 15초)
- [ ] 비전 미지원 모델 선택 후 이미지 전송 시 에러 토스트 표시
- [ ] 5MB 초과 이미지 거부 + 에러 토스트
- [ ] EXIF 회전 이미지 정상 처리 (세로 사진)

---

## 5. 위험 요소 / 미해결 이슈

| # | 위험 | 완화 |
|---|------|------|
| 1 | OpenRouter `usage.cost` 옵션이 LangChain 통해 전달 안 될 가능성 | 별도 비용 추적 작업으로 분리 (본 플랜 범위 외) |
| 2 | Base64 청크 → JSON 라인 파싱 부담 (32KB 제한 근접) | 청크 16KB → Base64 ~22KB로 안전 마진 확보. 필요 시 12KB로 축소 |
| 3 | RFCOMM 단일 채널에서 이미지 전송 중 다른 메시지 인터리브 시 누락 | 이미지 transfer 동안 별도 동기화 또는 전송큐 직렬화 적용 검토 |
| 4 | LangChain 버전이 멀티모달 content list 미지원일 경우 | `requirements.txt` 확인 → langchain-openai 0.2+ 강제. 필요 시 OpenAI SDK 직접 호출로 폴백 |
| 5 | history에 이미지 누적 시 토큰 폭주 | MVP에서 이미지는 1턴만 LLM에 전달 (5장 정책 명시) |
| 6 | 사용자가 비전 비지원 모델 선택 + 이미지 전송 | 가드 + 토스트 (B-9 명시) |
| 7 | PhotoPicker 미지원 구형 안드로이드 (API < 19) | 본 프로젝트 minSdk 확인 필요 — minSdk 21+ 이면 PhotoPicker fallback 자동 처리 |

---

## 6. 작업 외 (Out of Scope)
- LLM 비용 추적 / OpenRouter usage.cost 통합 (별도 이슈)
- 이미지 영구 저장 (파일시스템·DB) — 현재는 메모리에만 보관
- 다중 이미지 동시 전송 — MVP는 1장만
- 카메라 촬영 직접 첨부 — MVP는 갤러리만
- 이미지 응답 (LLM이 이미지 생성하여 안드로이드에 표시) — 본 플랜 범위 외

---

## 7. 변경 파일 요약

### 신규 파일
- `android/app/src/main/java/com/emotionalchat/data/model/LlmModelOptions.kt`
- `android/app/src/main/java/com/emotionalchat/util/ImageCompressor.kt`
- `emotional-chat/src/bluetooth/image_buffer.py`

### 수정 파일
- `emotional-chat/config/settings.json`
- `emotional-chat/src/core/config.py` (DEFAULT_SETTINGS)
- `emotional-chat/src/bluetooth/protocol.py` (MessageType + serialize)
- `emotional-chat/src/bluetooth/handler.py` (콜백 + 핸들러 분기)
- `emotional-chat/src/core/orchestrator.py` (_on_image, _process_message 시그니처)
- `emotional-chat/src/llm/engine.py` (chat 멀티모달, model_id property)
- `android/app/src/main/AndroidManifest.xml` (권한)
- `android/app/build.gradle.kts` (의존성)
- `android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt` (기본값)
- `android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt` (imageThumbnailBase64)
- `android/app/src/main/java/com/emotionalchat/data/bluetooth/BtMessage.kt` (Image 3종)
- `android/app/src/main/java/com/emotionalchat/data/bluetooth/MessageProtocol.kt` (직렬화)
- `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt` (드롭다운)
- `android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt` (이미지 첨부 UI)
- `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` (sendImageMessage)

---

## 8. 다음 단계
이 플랜에 대한 사용자 승인 후 Phase 1부터 순차 실행. 각 Phase 완료 시 커밋 분리 권장:
- `feat(server): LLM 기본 모델을 openai/gpt-5-mini로 변경`
- `feat(android): 설정 화면에 LLM 모델 드롭다운 추가`
- `feat(bluetooth): 이미지 스트리밍 프로토콜 추가 (start/chunk/stop)`
- `feat(android): ChatScreen 이미지 첨부 UI 및 압축 유틸 구현`
- `feat(server): orchestrator 이미지 처리 + LLM 멀티모달 메시지 빌드`

---

## 9. 병렬 실행 전략 (Subagent Dispatch)

`dispatching-parallel-agents` 스킬을 적용한다. 18단계를 **도메인(안드로이드 / 서버)** 으로 분할하면 같은 Phase 내에서 두 도메인이 완전히 독립적이라 동시 실행 가능하다. 도메인 내부 작업은 같은 코드베이스/모듈을 공유하므로(예: `build.gradle.kts`, `engine.py`) **단일 에이전트가 순차 처리**해야 충돌이 없다.

### 9-1. 충돌 방지 규칙

1. **하나의 파일은 한 시점에 한 에이전트만 수정한다.** 같은 파일을 건드리는 작업은 동일 에이전트로 묶는다.
2. **도메인 경계가 곧 병렬 경계.** `android/`와 `emotional-chat/`은 서로 다른 디렉토리·언어이므로 항상 병렬 가능.
3. **Phase 사이에는 통합 체크포인트.** 한 Phase의 모든 병렬 에이전트가 완료된 후 메인 에이전트가 변경 충돌·빌드 깨짐을 확인하고 다음 Phase 디스패치.
4. **단일 도메인 내부 단계는 순차.** Phase 2 안드로이드의 5,6,7은 한 에이전트가 `subagent-driven-development` 방식으로 순차 처리.
5. **각 서브 에이전트 프롬프트에 다음을 강제 포함:**
   - "작업 시작 전 `using-superpowers`로 관련 스킬을 탐색하고 보고한 뒤 시작하라"
   - "웹 검색이 필요하면 memory 디렉토리 우선 → tavily MCP 사용 → memory 백업"
   - "지정된 파일 외에는 수정 금지"
   - "각 step 끝에 빌드/테스트 명령을 실행해 결과를 보고하라"

### 9-2. Phase별 병렬 그룹 매트릭스

```
Phase 1 (Task A) ───┬─ Agent A1 (서버):    A-1
                    └─ Agent A2 (안드로이드): A-2 → A-3
                       [동시 실행, 종료 후 통합 체크]

Phase 2 (Task B 인프라) ───┬─ Agent B1 (안드로이드): 5 → 6 → 7
                          └─ Agent B2 (서버):       8 → 9 → 10
                             [동시 실행, 종료 후 통합 체크]

Phase 3 (Task B UI/통합) ──┬─ Agent C1 (안드로이드): 11 → 12 → 13
                          └─ Agent C2 (서버):       14 → 15 → 16
                             [동시 실행, 종료 후 통합 체크]

Phase 4 (검증) ─── Agent D1: 17 (서버 단위 테스트) → Agent D2: 18 (E2E Mobile MCP)
                  [순차 실행]
```

### 9-3. 에이전트별 작업 분배표

| Phase | 에이전트 | 도메인 | 담당 단계 | 수정 파일 (동시 수정 금지 영역) |
|-------|---------|--------|----------|----------------------------------|
| **1** | A1 | 서버 | A-1 | `emotional-chat/config/settings.json`, `emotional-chat/src/core/config.py` |
| **1** | A2 | 안드로이드 | A-2, A-3 | `AppSettings.kt`, 신규 `LlmModelOptions.kt`, `SettingsScreen.kt` |
| **2** | B1 | 안드로이드 | 5, 6, 7 | `AndroidManifest.xml`, `app/build.gradle.kts`, 신규 `ImageCompressor.kt`, `BtMessage.kt`, `MessageProtocol.kt` |
| **2** | B2 | 서버 | 8, 9, 10 | `src/bluetooth/protocol.py`, 신규 `src/bluetooth/image_buffer.py`, `src/bluetooth/handler.py` |
| **3** | C1 | 안드로이드 | 11, 12, 13 | `ChatViewModel.kt`, `ChatScreen.kt`, `ChatMessage.kt` |
| **3** | C2 | 서버 | 14, 15, 16 | `src/core/orchestrator.py`, `src/llm/engine.py` |
| **4** | D1 | 서버 | 17 | `tests/` 추가 + 기존 테스트 실행 (수정 X) |
| **4** | D2 | 통합 | 18 | Mobile MCP 검증 (코드 수정 X, 발견된 버그는 메인 에이전트에 보고) |

### 9-4. 서브 에이전트 프롬프트 템플릿

병렬 디스패치 시 각 에이전트에게 보낼 프롬프트 골격:

```
역할: <도메인> 단독 구현 에이전트

작업 시작 전 필수 단계:
1. using-superpowers 스킬로 이 작업과 관련된 스킬을 탐색하고 보고하라
2. 발견한 모든 관련 스킬을 적용하라 (예: subagent-driven-development, verification-before-completion)
3. 웹 검색 필요 시: memory 디렉토리 (/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/)
   먼저 Glob/Read로 확인 → 없으면 mcp__tavily__만 사용 → 결과는 즉시 memory에 .md로 백업
   (절대 WebSearch/WebFetch 사용 금지)

작업 범위 (이 파일들만 수정):
- <파일 1>
- <파일 2>
...
이 외 파일은 절대 수정하지 마라. 다른 도메인(<반대 도메인>)은 병렬 에이전트가 처리한다.

구현 사양:
플랜 문서 docs/plans/llm-default-and-image-upload-plan-2026-04.md 의 §<해당 단계>를
완전히 그대로 따른다. 코드 스니펫·파일 경로·라인 번호 모두 일치시켜라.

각 step 종료 시 검증:
- 안드로이드: `cd android && ./gradlew assembleDebug` (해당되면)
- 서버: `cd emotional-chat && python -m pytest tests/ -v` 또는 import 검증

산출물 보고:
1. 변경한 파일 목록과 각 파일의 핵심 변경 라인
2. 실행한 빌드/테스트 명령과 결과 (전체 출력 X, 핵심 라인만)
3. 발견된 이슈 또는 플랜과 다르게 처리한 부분
4. 다음 Phase로 넘어가도 되는지 자체 검증 결과
```

### 9-5. 통합 체크포인트 절차 (메인 에이전트 책임)

각 Phase의 병렬 에이전트가 모두 반환한 직후 메인 에이전트가 수행:

1. `git status` + `git diff` 로 두 에이전트 변경사항 충돌 여부 확인
2. 안드로이드: `./gradlew assembleDebug` 빌드 통과
3. 서버: `python -m py_compile src/**/*.py` import 통과 (또는 pytest)
4. 다음 Phase 에이전트가 의존하는 인터페이스(메시지 타입 이름, 콜백 시그니처 등)가 양측에서 일치하는지 grep으로 교차 검증
5. 통합 OK → 다음 Phase 디스패치 / 문제 발생 → 단일 에이전트 핀포인트 수정

### 9-6. 시간 절감 추정

순차 실행 시 18단계가 직렬 진행되어 안드로이드와 서버 작업 시간이 그대로 합산. 병렬 실행 시 각 Phase가 max(안드로이드 시간, 서버 시간)으로 단축.

| Phase | 순차 추정 | 병렬 추정 | 절감 |
|-------|---------:|---------:|-----:|
| Phase 1 | 안드(15) + 서버(5) = 20분 | 15분 | 5분 |
| Phase 2 | 안드(40) + 서버(35) = 75분 | 40분 | 35분 |
| Phase 3 | 안드(45) + 서버(40) = 85분 | 45분 | 40분 |
| Phase 4 | 17(20) + 18(40) = 60분 (순차) | 60분 | 0 |
| **합계** | **240분** | **160분** | **80분 (-33%)** |

### 9-7. 위험 보강 (병렬 실행 한정)

| # | 위험 | 완화 |
|---|------|------|
| P1 | 두 에이전트가 BT 메시지 타입 이름을 다르게 명명 | 플랜 §B-6/B-7에 정확한 문자열 (`image_stream_start` 등) 명시. 통합 체크에서 grep 교차 검증 |
| P2 | 안드로이드 송신 청크 크기와 서버 buffer가 다른 단위 사용 | 플랜에 16KB 원본 → ~22KB Base64 명시, 양 에이전트가 동일 상수 사용 |
| P3 | 안드로이드 `ImageStreamStart`의 `text` 필드를 서버 핸들러가 모름 | §B-3·§B-7 양쪽에 동일 필드명 표 형태로 고정 |
| P4 | Phase 3가 Phase 2의 BT 메시지 핸들러 시그니처에 의존 | Phase 2 통합 체크포인트 통과 후에만 Phase 3 디스패치 (절대 동시 실행 X) |
| P5 | 한 에이전트가 도메인 경계를 넘어 수정 | 프롬프트 템플릿에 "수정 금지 파일 목록" 명시, 통합 체크에서 git diff 범위 검증 |
