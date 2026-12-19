"""Wi-Fi 관리 모듈

nmcli CLI를 asyncio subprocess로 래핑하여 Wi-Fi 스캔, 연결, 상태 조회를 제공한다.
S3 팀(Orchestrator)에서 WifiManager를 임포트하여 사용한다.

사용 예시:
    from src.wifi import WifiManager

    wifi = WifiManager()
    info = await wifi.get_device_info()
    networks = await wifi.scan()
    await wifi.connect("HomeNetwork", "password123", my_callback)
"""

from src.wifi.manager import WifiManager

__all__ = ["WifiManager"]
