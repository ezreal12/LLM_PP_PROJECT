"""감성형 캐릭터 채팅 서비스 - 메인 진입점

Raspberry Pi 4에서 실행되는 메인 프로그램.
오케스트레이터를 통해 모든 모듈을 초기화하고 연결한다.
"""
import asyncio
import logging
import os
import signal
import sys
from logging.handlers import TimedRotatingFileHandler

from src.core.config import ConfigManager
from src.core.events import EventBus
from src.core.app import AppState
from src.core.orchestrator import ConversationOrchestrator
from src.core import sd_notify
from src.core.exit_codes import EXIT_CONFIG_ERROR
from src.core.watchdog import InternalWatchdog
from src.ui.dashboard import Dashboard, DashboardLogHandler
from src.wifi import WifiManager

logger = logging.getLogger("emotional-chat")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")
LOG_DIR = os.path.join(BASE_DIR, "logs")
DATA_DIR = os.path.join(BASE_DIR, "data")


def setup_logging(log_dir: str = LOG_DIR) -> None:
    """로깅 설정 (일자별 파일 롤링 - 콘솔은 대시보드가 담당)

    자정마다 새 파일로 롤링하며 30일치 보관한다.
    파일명 형식: logs/app.log (당일), logs/app.log.2026-03-03 (이전 날짜)
    """
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "app.log")

    file_handler = TimedRotatingFileHandler(
        log_file,
        when="midnight",   # 자정마다 롤링
        interval=1,        # 1일 간격
        backupCount=30,    # 30일치 보관
        encoding="utf-8",
        utc=False,         # 로컬 시간 기준
    )
    file_handler.suffix = "%Y-%m-%d"   # 이전 파일: app.log.2026-03-03
    file_handler.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)


async def run() -> None:
    """메인 실행 함수"""
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(CONFIG_DIR, exist_ok=True)

    # 핵심 컴포넌트 생성
    event_bus = EventBus()
    config = ConfigManager(CONFIG_DIR)
    config.load()
    app_state = AppState(event_bus)

    # 오디오 디바이스 자동 감지 (USB 마이크 / 잭 출력)
    from src.audio.device_detector import detect_audio_devices
    audio_cfg = config.get_section("audio")
    audio_sel = detect_audio_devices(
        config_input=audio_cfg.get("input_device", "auto"),
        config_output=audio_cfg.get("output_device", "auto"),
    )
    logger.info("[audio] 마이크: %s", audio_sel.input_card or "감지 실패")
    logger.info("[audio] 스피커: %s", audio_sel.output_card or "감지 실패")
    for note in audio_sel.notes:
        logger.info("[audio] %s", note)

    # API 키 확인
    api_keys = config.get_section("api_keys")
    if not api_keys.get("openrouter"):
        logger.error("OpenRouter API 키가 설정되지 않았습니다!")
        logger.error("설정 파일: %s/settings.json", CONFIG_DIR)
        logger.error('"api_keys" > "openrouter" 항목에 API 키를 입력하세요.')
        sys.exit(EXIT_CONFIG_ERROR)

    # 대시보드 생성 + 로깅 핸들러 추가
    dashboard = Dashboard()
    dash_handler = DashboardLogHandler(dashboard)
    dash_handler.setLevel(logging.INFO)
    logging.getLogger().addHandler(dash_handler)

    # 초기 설정 표시
    dashboard.update_settings(config.get_settings_for_bt())
    dashboard.update_status(
        character_name=config.get("character", "name") or "(미설정)",
    )

    # 종료 시그널 이벤트 (BT 실패 시 오케스트레이터가 종료를 트리거할 수 있도록 미리 생성)
    stop_event = asyncio.Event()

    # Wi-Fi Manager 생성
    wifi_manager = WifiManager()

    # 오케스트레이터 생성 및 시작
    orchestrator = ConversationOrchestrator(
        config=config,
        event_bus=event_bus,
        app_state=app_state,
        data_dir=DATA_DIR,
        dashboard=dashboard,
        stop_event=stop_event,
        wifi_manager=wifi_manager,
    )

    # 대시보드 시작
    await dashboard.start()

    try:
        await orchestrator.start()
    except Exception as e:
        logger.error("오케스트레이터 시작 실패: %s", e)
        dashboard.add_log(f"시작 오류: {e}", "ERROR")

    # sd_notify: 서비스 준비 완료
    sd_notify.ready("EmotionalChat 서버 시작 완료")

    # 내부 워치독 시작 (별도 스레드에서 헬스체크 + sd_notify 핑)
    internal_watchdog = InternalWatchdog(log_dir=LOG_DIR, data_dir=DATA_DIR)
    internal_watchdog.start()

    # 종료 시그널 처리
    def handle_signal():
        logger.info("종료 시그널 수신")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, handle_signal)

    logger.info("=== 감성형 캐릭터 채팅 서비스 시작 ===")
    logger.info("캐릭터: %s", config.get("character", "name") or "(미설정)")
    logger.info("서비스 준비 완료! 블루투스 연결을 기다립니다...")

    try:
        await stop_event.wait()
    finally:
        sd_notify.stopping()
        internal_watchdog.stop()
        await orchestrator.stop()
        await dashboard.stop()
        logger.info("=== 감성형 캐릭터 채팅 서비스 종료 ===")


def main() -> None:
    """프로그램 진입점"""
    setup_logging()
    try:
        asyncio.run(run())
    except SystemExit:
        raise  # sys.exit() 전파
    except Exception as e:
        logging.getLogger("emotional-chat").critical("치명적 오류: %s", e, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
