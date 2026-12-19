"""D-Bus Profile1 서비스 테스트"""
import asyncio
import os
import socket
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, call

from src.bluetooth.profile import (
    Profile1Service,
    PROFILE_PATH,
    SPP_UUID,
    RFCOMM_CHANNEL,
)


def test_profile_path_constant():
    """프로필 D-Bus 경로가 올바른 형식"""
    assert PROFILE_PATH.startswith("/")
    assert "profile" in PROFILE_PATH.lower()


def test_spp_uuid_constant():
    """SPP UUID가 표준값"""
    assert SPP_UUID == "00001101-0000-1000-8000-00805F9B34FB"


def test_rfcomm_channel_constant():
    """RFCOMM 채널이 1 (안드로이드 reflection 호환)"""
    assert RFCOMM_CHANNEL == 1


def test_profile_interface_name():
    """프로필이 org.bluez.Profile1 인터페이스를 구현"""
    on_connect = AsyncMock()
    on_disconnect = AsyncMock()
    service = Profile1Service(on_connect=on_connect, on_disconnect=on_disconnect)
    assert service.name == "org.bluez.Profile1"


@pytest.mark.asyncio
async def test_new_connection_calls_callback():
    """NewConnection 시 on_connect 콜백이 호출됨"""
    on_connect = AsyncMock()
    on_disconnect = AsyncMock()
    service = Profile1Service(on_connect=on_connect, on_disconnect=on_disconnect)

    # 실제 소켓 페어를 만들어서 fd 전달 테스트
    sock_a, sock_b = socket.socketpair()
    try:
        fd_num = sock_a.fileno()

        # dbus-next에서 'h' 타입은 plain int (파일 디스크립터 번호)
        # NewConnection 호출
        device_path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        service.NewConnection(device_path, fd_num, {})

        # asyncio 태스크가 스케줄되도록 잠시 대기
        await asyncio.sleep(0.1)

        # on_connect 콜백이 호출되었는지 확인
        on_connect.assert_awaited_once()
        args = on_connect.call_args
        # 첫 번째 인자: socket 객체
        assert isinstance(args[0][0], socket.socket)
        # 두 번째 인자: device path
        assert args[0][1] == device_path
    finally:
        sock_b.close()


@pytest.mark.asyncio
async def test_request_disconnection_calls_callback():
    """RequestDisconnection 시 on_disconnect 콜백이 호출됨"""
    on_connect = AsyncMock()
    on_disconnect = AsyncMock()
    service = Profile1Service(on_connect=on_connect, on_disconnect=on_disconnect)

    device_path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
    service.RequestDisconnection(device_path)

    await asyncio.sleep(0.1)
    on_disconnect.assert_awaited_once_with(device_path)


def test_release():
    """Release 호출 시 에러 없이 완료"""
    service = Profile1Service(on_connect=AsyncMock(), on_disconnect=AsyncMock())
    service.Release()


@pytest.mark.asyncio
async def test_register_and_unregister():
    """register/unregister가 올바른 D-Bus 호출을 수행"""
    service = Profile1Service(on_connect=AsyncMock(), on_disconnect=AsyncMock())

    # Mock bus
    mock_bus = AsyncMock()
    mock_introspection = MagicMock()
    mock_proxy = MagicMock()
    mock_profile_mgr = MagicMock()

    mock_bus.introspect = AsyncMock(return_value=mock_introspection)
    mock_bus.get_proxy_object = MagicMock(return_value=mock_proxy)
    mock_proxy.get_interface = MagicMock(return_value=mock_profile_mgr)
    mock_profile_mgr.call_register_profile = AsyncMock()
    mock_profile_mgr.call_unregister_profile = AsyncMock()

    # register
    await service.register(mock_bus)
    mock_bus.export.assert_called_once_with(PROFILE_PATH, service)
    mock_profile_mgr.call_register_profile.assert_awaited_once()
    # 인자 확인: path, UUID, options dict
    reg_args = mock_profile_mgr.call_register_profile.call_args[0]
    assert reg_args[0] == PROFILE_PATH
    assert reg_args[1] == SPP_UUID

    # unregister
    await service.unregister(mock_bus)
    mock_profile_mgr.call_unregister_profile.assert_awaited_once_with(PROFILE_PATH)


def test_new_connection_dups_fd():
    """NewConnection이 os.dup()으로 fd를 복제하는지 검증"""
    from src.bluetooth.profile import Profile1Service

    service = Profile1Service(on_connect=AsyncMock(), on_disconnect=AsyncMock())

    r_fd, w_fd = os.pipe()
    try:
        with patch("src.bluetooth.profile.asyncio") as mock_asyncio, \
             patch("src.bluetooth.profile.socket.socket") as mock_socket, \
             patch("src.bluetooth.profile.os.dup", return_value=999) as mock_dup:
            mock_loop = MagicMock()
            mock_asyncio.get_running_loop.return_value = mock_loop

            service.NewConnection("/org/bluez/hci0/dev_AA_BB", r_fd, {})

            mock_dup.assert_called_once_with(r_fd)
            mock_socket.assert_called_once_with(fileno=999)
    finally:
        os.close(r_fd)
        os.close(w_fd)


def test_new_connection_uses_get_running_loop():
    """NewConnection이 asyncio.get_running_loop()을 사용하는지 검증"""
    from src.bluetooth.profile import Profile1Service

    service = Profile1Service(on_connect=AsyncMock(), on_disconnect=AsyncMock())

    with patch("src.bluetooth.profile.asyncio") as mock_asyncio, \
         patch("src.bluetooth.profile.socket.socket"), \
         patch("src.bluetooth.profile.os.dup", return_value=999):
        mock_loop = MagicMock()
        mock_asyncio.get_running_loop.return_value = mock_loop

        service.NewConnection("/org/bluez/hci0/dev_AA_BB", 5, {})

        mock_asyncio.get_running_loop.assert_called_once()


def test_new_connection_does_not_set_timeout():
    """NewConnection에서 settimeout을 호출하지 않는지 검증"""
    from src.bluetooth.profile import Profile1Service

    service = Profile1Service(on_connect=AsyncMock(), on_disconnect=AsyncMock())

    with patch("src.bluetooth.profile.asyncio") as mock_asyncio, \
         patch("src.bluetooth.profile.socket.socket") as mock_socket, \
         patch("src.bluetooth.profile.os.dup", return_value=999):
        mock_loop = MagicMock()
        mock_asyncio.get_running_loop.return_value = mock_loop
        mock_sock_instance = MagicMock()
        mock_socket.return_value = mock_sock_instance

        service.NewConnection("/org/bluez/hci0/dev_AA_BB", 5, {})

        mock_sock_instance.settimeout.assert_not_called()
