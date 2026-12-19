"""D-Bus Unix FD 협상 설정 검증 테스트"""
from unittest.mock import patch, AsyncMock, MagicMock
import pytest

from dbus_next import BusType


@pytest.mark.asyncio
async def test_message_bus_negotiate_unix_fd():
    """MessageBus 생성 시 negotiate_unix_fd=True가 전달되는지 검증"""
    from src.bluetooth.server import BluetoothServer

    server = BluetoothServer(
        bt_config={"device_name": "Test"},
        on_message=AsyncMock(),
    )

    mock_bus_instance = AsyncMock()
    mock_bus_instance.connect = AsyncMock(return_value=mock_bus_instance)
    mock_bus_instance.introspect = AsyncMock(return_value=MagicMock())
    mock_bus_instance.get_proxy_object = MagicMock(return_value=MagicMock())
    mock_bus_instance.export = MagicMock()
    mock_bus_instance.disconnect = MagicMock()

    with patch("src.bluetooth.server.preflight_check", return_value=(True, [])), \
         patch("src.bluetooth.server.MessageBus") as MockBus, \
         patch("src.bluetooth.server.PairingAgent") as MockAgent, \
         patch("src.bluetooth.server.Profile1Service") as MockProfile:

        MockBus.return_value = mock_bus_instance
        MockAgent.return_value.register = AsyncMock()
        MockProfile.return_value.register = AsyncMock()

        try:
            await server.start()
        except Exception:
            pass

        MockBus.assert_called_once_with(
            bus_type=BusType.SYSTEM,
            negotiate_unix_fd=True,
        )
