package com.emotionalchat

import android.app.Application
import com.emotionalchat.util.AppLogger

/**
 * 앱 진입점. AppLogger를 가장 먼저 초기화해 라이브러리 초기화 단계의 로그까지 캡처한다.
 */
class EmotionalChatApplication : Application() {

    override fun onCreate() {
        super.onCreate()
        AppLogger.start(
            context = this,
            versionName = BuildConfig.VERSION_NAME,
            buildType = BuildConfig.BUILD_TYPE
        )
    }
}
