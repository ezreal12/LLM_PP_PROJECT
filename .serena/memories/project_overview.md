# LLM_PP_PROJECT - Android Emotional Chat App

## Purpose
Android companion app for an emotional chat device (RPi-based). Communicates via Bluetooth RFCOMM with a Raspberry Pi running an LLM-based conversational AI.

## Tech Stack
- Kotlin + Jetpack Compose (Material3)
- Android SDK (min 26, target 35, compile 36)
- kotlinx.serialization for JSON
- kotlinx.coroutines for async
- Gradle 9.1.0 with version catalog (libs.versions.toml)
- Testing: JUnit4, kotlinx-coroutines-test 1.9.0, Turbine (Flow testing)

## Code Structure
```
android/app/src/main/java/com/emotionalchat/
  bluetooth/          - BT service, repository, protocol, parser, reconnection
  data/model/         - Data classes (ChatMessage, DeviceStatus, Settings, BtMessage)
  data/repository/    - SettingsRepository, ChatRepository
  viewmodel/          - ChatViewModel, SettingsViewModel
  ui/                 - Compose UI (screens, components, theme)
  navigation/         - NavGraph
  MainActivity.kt     - Entry point
```

## Key Commands
- `./gradlew test -q` - Run all unit tests
- `./gradlew testDebugUnitTest --rerun` - Force rerun tests
- `./gradlew build` - Full build

## Conventions
- Korean KDoc comments
- Max 600 lines per file
- Interface-based design (IBluetoothRepository, IMessageProtocol)
- Mock implementations for testing (MockBluetoothRepository, MockMessageProtocol)
- Test file naming: [Class]Test.kt in matching test package
