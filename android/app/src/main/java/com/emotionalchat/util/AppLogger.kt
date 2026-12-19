package com.emotionalchat.util

import android.content.Context
import android.os.Build
import android.os.Process
import android.util.Log
import java.io.BufferedWriter
import java.io.File
import java.io.FileWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * 앱 전체 로그(android.util.Log.x) 및 미처리 예외를 폰의 외부 파일로 기록.
 *
 * 캡처 방식: 별도 thread에서 `logcat -v threadtime --pid=<myPid>` ProcessBuilder를 실행해
 * stdout을 BufferedWriter로 파일에 추기. 자기 PID 필터이므로 READ_LOGS 권한 불필요.
 *
 * 호출부 변경 없이 자동 캡처 — 기존 Log.v/d/i/w/e 호출은 그대로 두면 됨.
 *
 * 저장 위치: context.getExternalFilesDir("logs")/app-YYYYMMDD-HHMMSS.log
 * 로테이션: 5MB 초과 시 새 파일, 5개 초과 시 가장 오래된 파일 삭제.
 */
object AppLogger {

    private const val TAG = "AppLogger"
    private const val LOG_DIR = "logs"
    private const val MAX_FILE_SIZE_BYTES = 5L * 1024L * 1024L // 5MB
    private const val MAX_FILE_COUNT = 5
    private const val ROTATION_CHECK_INTERVAL_LINES = 200

    @Volatile private var started = false
    @Volatile private var logcatProcess: java.lang.Process? = null
    @Volatile private var captureThread: Thread? = null
    @Volatile private var logDir: File? = null
    @Volatile private var currentFile: File? = null
    @Volatile private var writer: BufferedWriter? = null

    private val fileNameFormat = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).apply {
        timeZone = TimeZone.getTimeZone("Asia/Seoul")
    }
    private val tsFormat = SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US).apply {
        timeZone = TimeZone.getTimeZone("Asia/Seoul")
    }

    /**
     * Application.onCreate에서 호출. 두 번 호출되어도 안전(idempotent).
     */
    @Synchronized
    fun start(context: Context, versionName: String?, buildType: String?) {
        if (started) return
        try {
            val baseDir = context.getExternalFilesDir(LOG_DIR)
                ?: context.filesDir.resolve(LOG_DIR).also { it.mkdirs() }
            if (!baseDir.exists()) baseDir.mkdirs()
            logDir = baseDir

            rotateIfNeeded(force = true)
            writeSessionHeader(versionName, buildType)
            installCrashHandler()
            startLogcatCapture()

            started = true
            Log.i(TAG, "AppLogger started. dir=${baseDir.absolutePath}")
        } catch (t: Throwable) {
            Log.e(TAG, "AppLogger start failed", t)
        }
    }

    /**
     * 외부에서 현재 로그 디렉토리 조회용 (FileProvider 공유 등).
     */
    fun getLogDir(): File? = logDir

    private fun writeSessionHeader(versionName: String?, buildType: String?) {
        val tz = TimeZone.getDefault()
        val header = buildString {
            appendLine("==================== SESSION START ====================")
            appendLine("time         : ${tsFormat.format(Date())} (${tz.id} offset=${tz.rawOffset / 3600000}h)")
            appendLine("pid          : ${Process.myPid()}")
            appendLine("buildType    : ${buildType ?: "unknown"}")
            appendLine("versionName  : ${versionName ?: "unknown"}")
            appendLine("manufacturer : ${Build.MANUFACTURER}")
            appendLine("model        : ${Build.MODEL}")
            appendLine("device       : ${Build.DEVICE}")
            appendLine("sdkInt       : ${Build.VERSION.SDK_INT} (${Build.VERSION.RELEASE})")
            appendLine("abi          : ${Build.SUPPORTED_ABIS.joinToString(",")}")
            appendLine("=========================================================")
        }
        appendRaw(header)
    }

    private fun startLogcatCapture() {
        // 기존 logcat 버퍼를 새 파일에서 깨끗이 시작하도록 (자기 PID 필터로만 한정)
        val pid = Process.myPid().toString()
        val thread = Thread({
            try {
                // 먼저 기존 logcat 버퍼를 한 번 비워서 다른 프로세스 잔재 노이즈를 줄임
                // (자기 PID 필터를 쓰므로 -c 없어도 무방하지만 안전하게 우리 PID 라인만 캡처)
                val pb = ProcessBuilder(
                    "logcat",
                    "-v", "threadtime",
                    "--pid=$pid"
                )
                pb.redirectErrorStream(true)
                val proc = pb.start()
                logcatProcess = proc
                val reader = proc.inputStream.bufferedReader()
                var lineCount = 0
                while (!Thread.currentThread().isInterrupted) {
                    val line = reader.readLine() ?: break
                    appendRaw(line + "\n")
                    lineCount++
                    if (lineCount % ROTATION_CHECK_INTERVAL_LINES == 0) {
                        rotateIfNeeded(force = false)
                    }
                }
            } catch (t: Throwable) {
                Log.e(TAG, "logcat capture thread crashed", t)
            }
        }, "AppLogger-Capture")
        thread.isDaemon = true
        thread.start()
        captureThread = thread
    }

    private fun installCrashHandler() {
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            try {
                val sb = StringBuilder()
                sb.appendLine("==================== UNCAUGHT EXCEPTION ====================")
                sb.appendLine("time   : ${tsFormat.format(Date())}")
                sb.appendLine("thread : ${thread.name} (id=${thread.id})")
                sb.appendLine("message: ${throwable.message}")
                sb.appendLine(Log.getStackTraceString(throwable))
                sb.appendLine("============================================================")
                appendRaw(sb.toString())
                flushQuietly()
            } catch (_: Throwable) {
                // ignore — 크래시 도중 추가 예외는 무시
            }
            // 기본 핸들러로 위임 (앱 크래시 동작 보존)
            previous?.uncaughtException(thread, throwable)
        }
    }

    @Synchronized
    private fun appendRaw(s: String) {
        try {
            val w = writer ?: openWriterForCurrent() ?: return
            w.write(s)
        } catch (t: Throwable) {
            // 파일 쓰기 실패 시 다음 라인에서 재시도하도록 writer 무효화
            try { writer?.close() } catch (_: Throwable) {}
            writer = null
        }
    }

    @Synchronized
    private fun flushQuietly() {
        try { writer?.flush() } catch (_: Throwable) {}
    }

    @Synchronized
    private fun rotateIfNeeded(force: Boolean) {
        val dir = logDir ?: return
        val cur = currentFile
        val needNew = force || cur == null || !cur.exists() || cur.length() >= MAX_FILE_SIZE_BYTES
        if (!needNew) return

        try { writer?.flush(); writer?.close() } catch (_: Throwable) {}
        writer = null

        val newFile = File(dir, "app-${fileNameFormat.format(Date())}.log")
        currentFile = newFile
        openWriterForCurrent()
        pruneOldFiles(dir)
    }

    @Synchronized
    private fun openWriterForCurrent(): BufferedWriter? {
        val f = currentFile ?: return null
        return try {
            val w = BufferedWriter(FileWriter(f, true))
            writer = w
            w
        } catch (t: Throwable) {
            Log.e(TAG, "openWriter failed: ${f.absolutePath}", t)
            null
        }
    }

    private fun pruneOldFiles(dir: File) {
        try {
            val files = dir.listFiles { _, name -> name.startsWith("app-") && name.endsWith(".log") }
                ?: return
            if (files.size <= MAX_FILE_COUNT) return
            files.sortBy { it.lastModified() }
            val toDelete = files.size - MAX_FILE_COUNT
            for (i in 0 until toDelete) {
                try { files[i].delete() } catch (_: Throwable) {}
            }
        } catch (_: Throwable) {
            // ignore
        }
    }
}
