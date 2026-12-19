"""서버 종료 코드 상수 정의

systemd ExecStopPost 스크립트에서 $EXIT_STATUS로 종료 원인을 구분한다.
"""

EXIT_NORMAL = 0
EXIT_BT_FAILURE = 10
EXIT_BT_FIRMWARE = 11
EXIT_NETWORK_FAILURE = 20
EXIT_CONFIG_ERROR = 40
