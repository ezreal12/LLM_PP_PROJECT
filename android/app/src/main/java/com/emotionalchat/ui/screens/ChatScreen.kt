package com.emotionalchat.ui.screens

import android.graphics.BitmapFactory
import android.util.Base64
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AttachFile
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MicOff
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Send
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil.compose.rememberAsyncImagePainter
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.ui.components.ChatBubble
import com.emotionalchat.ui.components.ConnectionStatus
import com.emotionalchat.ui.components.TypingIndicator
import com.emotionalchat.util.ImageCompressor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.emotionalchat.ui.MESSAGE_MAX_LENGTH
import com.emotionalchat.ui.MESSAGE_WARNING_THRESHOLD

/**
 * 채팅 화면 Composable.
 *
 * 구성:
 * 1. 상단 바: ConnectionStatus + 설정 아이콘
 * 2. 채팅 메시지 목록: LazyColumn + ChatBubble
 * 3. 하단 입력 영역: TextField + 마이크 토글 버튼 + 전송 버튼
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    messages: StateFlow<List<ChatMessage>>,
    connectionState: StateFlow<ConnectionState>,
    deviceStatus: StateFlow<DeviceStatus>,
    inputText: StateFlow<String>,
    pipelinePhase: StateFlow<String?>,
    isThinking: StateFlow<Boolean>,
    hasMoreHistory: StateFlow<Boolean>,
    historyLoading: StateFlow<Boolean>,
    onInputChange: (String) -> Unit,
    onSend: () -> Unit,
    onMicToggle: () -> Unit,
    onNavigateToSettings: () -> Unit,
    onLoadMoreHistory: () -> Unit,
    /**
     * 이미지 첨부 메시지 전송 콜백 (Wave 3 C1).
     * - jpeg: ImageCompressor가 압축한 JPEG 바이트
     * - text: 함께 보낼 텍스트 (빈 문자열 허용)
     * - width/height: 이미지 너비/높이 (디코딩하여 추출)
     * 기본 구현은 noop이라 외부에서 ChatViewModel.sendImageMessage 연결 필요.
     */
    onSendImage: (jpeg: ByteArray, text: String, width: Int, height: Int) -> Unit = { _, _, _, _ -> },
    /**
     * micSource 설정에 따른 실제 활성 마이크 상태 (BUG-4 수정).
     * - null이면 기존 동작(devStatus.micEnabled) 유지 — NavGraph Phase 2 연결 전 하위 호환성 보장
     * - non-null이면 이 값을 ChatInputBar 마이크 버튼 아이콘에 사용
     */
    effectiveMicEnabled: StateFlow<Boolean>? = null
) {
    val messageList by messages.collectAsState()
    val connState by connectionState.collectAsState()
    val devStatus by deviceStatus.collectAsState()
    val currentInput by inputText.collectAsState()
    val phase by pipelinePhase.collectAsState()
    val thinking by isThinking.collectAsState()
    val hasMore by hasMoreHistory.collectAsState()
    val isLoadingHistory by historyLoading.collectAsState()
    // BUG-4: effectiveMicEnabled가 주입된 경우 그 값을 사용하고, null이면 기존 devStatus.micEnabled 폴백
    val effMicEnabled: Boolean = effectiveMicEnabled?.collectAsState()?.value ?: devStatus.micEnabled
    val listState = rememberLazyListState()

    // 이미지 첨부 상태 (Wave 3 C1)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var pendingImage by remember { mutableStateOf<ByteArray?>(null) }
    var pendingDim by remember { mutableStateOf(0 to 0) }

    val pickImageLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickVisualMedia()
    ) { uri ->
        if (uri != null) {
            scope.launch {
                val result = withContext(Dispatchers.IO) {
                    ImageCompressor.compressToJpeg(context, uri)
                }
                result
                    .onSuccess { bytes ->
                        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
                        pendingImage = bytes
                        pendingDim = opts.outWidth to opts.outHeight
                    }
                    .onFailure { err ->
                        Toast.makeText(
                            context,
                            "이미지 첨부 실패: ${err.message ?: "알 수 없는 오류"}",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
            }
        }
    }

    // 새 메시지가 추가되거나 "입력 중..." 인디케이터가 켜질 때 자동 스크롤
    LaunchedEffect(messageList.size, thinking) {
        if (messageList.isNotEmpty() || thinking) {
            // thinking일 경우 인디케이터가 마지막 item으로 추가되므로 한 칸 더 내려간다
            val targetIndex = if (thinking) messageList.size else (messageList.size - 1).coerceAtLeast(0)
            listState.animateScrollToItem(targetIndex)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    ConnectionStatus(
                        connectionState = connState,
                        deviceStatus = devStatus
                    )
                },
                actions = {
                    IconButton(onClick = onNavigateToSettings) {
                        Icon(
                            imageVector = Icons.Default.Settings,
                            contentDescription = "설정"
                        )
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface
                )
            )
        }
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .imePadding()
        ) {
            // 파이프라인 상태 배너
            PipelineStatusBanner(phase)

            // 채팅 메시지 목록
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                state = listState,
                verticalArrangement = Arrangement.Bottom
            ) {
                // 이전 대화 불러오기 버튼
                if (hasMore) {
                    item {
                        LoadMoreButton(isLoadingHistory, onLoadMoreHistory)
                    }
                }

                items(
                    items = messageList,
                    key = { it.id }
                ) { message ->
                    Column {
                        ChatBubble(message = message)
                        // 이미지 첨부 메시지는 버블 아래 작은 썸네일을 함께 표시 (Wave 3 C1)
                        message.imageThumbnailBase64?.let { b64 ->
                            ImageMessageAttachment(
                                base64 = b64,
                                isFromUser = message.isFromUser
                            )
                        }
                    }
                }

                // "입력 중..." 인디케이터 — 어시스턴트 응답 대기 중에만 마지막 item으로 표시
                if (thinking) {
                    item(key = "typing_indicator") {
                        TypingIndicator()
                    }
                }
            }

            HorizontalDivider(color = Color.LightGray, thickness = 0.5.dp)

            // 하단 입력 영역
            ChatInputBar(
                inputText = currentInput,
                micEnabled = effMicEnabled,
                pendingImage = pendingImage,
                onInputChange = onInputChange,
                onSend = {
                    val img = pendingImage
                    if (img != null) {
                        onSendImage(img, currentInput, pendingDim.first, pendingDim.second)
                        pendingImage = null
                        pendingDim = 0 to 0
                        // 텍스트 입력도 초기화 (sendImageMessage는 _inputText를 만지지 않으므로 여기서)
                        onInputChange("")
                    } else {
                        onSend()
                    }
                },
                onMicToggle = onMicToggle,
                onPickImage = {
                    pickImageLauncher.launch(
                        PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
                    )
                },
                onCancelPendingImage = {
                    pendingImage = null
                    pendingDim = 0 to 0
                }
            )
        }
    }
}

/**
 * 채팅 버블 아래에 표시되는 이미지 첨부 썸네일 (Wave 3 C1).
 * 사용자 버블 옆이라면 우측 정렬, 봇 버블 옆이라면 좌측 정렬.
 * Coil로 ByteArray를 디코드하여 표시한다 (작은 120dp).
 */
@Composable
private fun ImageMessageAttachment(base64: String, isFromUser: Boolean) {
    val bytes = remember(base64) {
        try {
            Base64.decode(base64, Base64.DEFAULT)
        } catch (e: IllegalArgumentException) {
            ByteArray(0)
        }
    }
    if (bytes.isEmpty()) return
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 2.dp),
        horizontalArrangement = if (isFromUser) Arrangement.End else Arrangement.Start
    ) {
        Image(
            painter = rememberAsyncImagePainter(bytes),
            contentDescription = "첨부 이미지",
            modifier = Modifier
                .size(120.dp)
                .clip(RoundedCornerShape(8.dp))
        )
    }
}

/**
 * 채팅 하단 입력 바.
 * TextField + 마이크 토글 버튼 + 글자 수 표시 + 전송 버튼.
 */
@Composable
private fun ChatInputBar(
    inputText: String,
    micEnabled: Boolean,
    pendingImage: ByteArray?,
    onInputChange: (String) -> Unit,
    onSend: () -> Unit,
    onMicToggle: () -> Unit,
    onPickImage: () -> Unit,
    onCancelPendingImage: () -> Unit
) {
    val charCount = inputText.length
    val isNearLimit = charCount > MESSAGE_WARNING_THRESHOLD  // 90% 이상
    val isOverLimit = charCount > MESSAGE_MAX_LENGTH
    val hasPendingImage = pendingImage != null
    val canSend = (inputText.isNotBlank() || hasPendingImage) && !isOverLimit

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 8.dp)
    ) {
        // 첨부 이미지 미리보기 (입력바 위)
        if (hasPendingImage) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 4.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Image(
                    painter = rememberAsyncImagePainter(pendingImage!!),
                    contentDescription = "첨부 미리보기",
                    modifier = Modifier
                        .size(80.dp)
                        .clip(RoundedCornerShape(8.dp))
                )
                Spacer(Modifier.width(8.dp))
                IconButton(onClick = onCancelPendingImage) {
                    Icon(
                        imageVector = Icons.Default.Close,
                        contentDescription = "첨부 취소",
                        tint = Color.Gray
                    )
                }
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // 마이크 토글 버튼
            IconButton(onClick = onMicToggle) {
                Icon(
                    imageVector = if (micEnabled) Icons.Default.Mic else Icons.Default.MicOff,
                    contentDescription = if (micEnabled) "마이크 끄기" else "마이크 켜기",
                    tint = if (micEnabled) MaterialTheme.colorScheme.primary else Color.Gray
                )
            }

            // 이미지 첨부 버튼 (Wave 3 C1)
            IconButton(onClick = onPickImage) {
                Icon(
                    imageVector = Icons.Default.AttachFile,
                    contentDescription = "이미지 첨부",
                    tint = if (hasPendingImage) MaterialTheme.colorScheme.primary else Color.Gray
                )
            }

            // 텍스트 입력 (4000자 제한)
            OutlinedTextField(
                value = inputText,
                onValueChange = { newText ->
                    if (newText.length <= MESSAGE_MAX_LENGTH) {
                        onInputChange(newText)
                    }
                },
                modifier = Modifier.weight(1f),
                placeholder = { Text("메시지를 입력하세요") },
                maxLines = 3,
                singleLine = false
            )

            Spacer(modifier = Modifier.width(4.dp))

            // 전송 버튼
            IconButton(
                onClick = onSend,
                enabled = canSend
            ) {
                Icon(
                    imageVector = Icons.Default.Send,
                    contentDescription = "전송",
                    tint = if (canSend) MaterialTheme.colorScheme.primary else Color.Gray
                )
            }
        }

        // 글자 수 표시
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.End
        ) {
            Text(
                text = "$charCount / $MESSAGE_MAX_LENGTH",
                fontSize = MaterialTheme.typography.labelSmall.fontSize,
                color = when {
                    isOverLimit -> Color.Red
                    isNearLimit -> Color.Magenta
                    else -> Color.Gray
                }
            )
        }
    }
}

/**
 * 음성 파이프라인 상태 배너.
 * listening, transcribing, thinking, speaking 상태를 시각적으로 표시한다.
 * idle이거나 null이면 표시하지 않는다.
 */
@Composable
fun PipelineStatusBanner(phase: String?) {
    if (phase == null || phase == "idle") return

    val iconAndText: Triple<androidx.compose.ui.graphics.vector.ImageVector, String, Color>? = when (phase) {
        "listening" -> Triple(Icons.Default.Mic, "듣는 중...", MaterialTheme.colorScheme.primary)
        "transcribing" -> Triple(Icons.Default.Mic, "음성 인식 중...", MaterialTheme.colorScheme.secondary)
        "thinking" -> Triple(Icons.Default.Refresh, "생각 중...", MaterialTheme.colorScheme.tertiary)
        "speaking" -> Triple(Icons.Default.Send, "말하는 중...", MaterialTheme.colorScheme.primary)
        else -> null
    }

    if (iconAndText == null) return

    val (icon, text, color) = iconAndText

    Surface(
        color = color.copy(alpha = 0.1f),
        modifier = Modifier.fillMaxWidth()
    ) {
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text(text, style = MaterialTheme.typography.bodySmall, color = color)
        }
    }
}

/**
 * 이전 대화 불러오기 버튼.
 * 로딩 중이면 프로그레스 인디케이터를 표시한다.
 */
@Composable
fun LoadMoreButton(isLoading: Boolean, onClick: () -> Unit) {
    Box(
        Modifier
            .fillMaxWidth()
            .padding(8.dp),
        contentAlignment = Alignment.Center
    ) {
        if (isLoading) {
            CircularProgressIndicator(Modifier.size(24.dp))
        } else {
            TextButton(onClick = onClick) {
                Text("이전 대화 불러오기")
            }
        }
    }
}
