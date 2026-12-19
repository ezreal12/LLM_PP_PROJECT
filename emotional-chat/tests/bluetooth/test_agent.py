"""D-Bus Agent1 페어링 에이전트 테스트"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.bluetooth.agent import PairingAgent, AGENT_PATH, AGENT_CAPABILITY


def test_agent_path_constant():
    """에이전트 D-Bus 경로가 올바른 형식"""
    assert AGENT_PATH.startswith("/")
    assert "agent" in AGENT_PATH.lower()


def test_agent_capability_constant():
    """에이전트 capability가 NoInputNoOutput"""
    assert AGENT_CAPABILITY == "NoInputNoOutput"


def test_agent_interface_name():
    """에이전트가 org.bluez.Agent1 인터페이스를 구현"""
    agent = PairingAgent()
    assert agent.name == "org.bluez.Agent1"


@pytest.mark.asyncio
async def test_release():
    """Release 호출 시 에러 없이 완료"""
    agent = PairingAgent()
    agent.Release()


@pytest.mark.asyncio
async def test_request_confirmation():
    """RequestConfirmation 호출 시 자동 수락 (빈 return = 수락)"""
    agent = PairingAgent()
    # NoInputNoOutput이므로 무조건 수락 — 예외 없이 return
    agent.RequestConfirmation("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF", 123456)


@pytest.mark.asyncio
async def test_authorize_service():
    """AuthorizeService 호출 시 자동 수락"""
    agent = PairingAgent()
    agent.AuthorizeService(
        "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF",
        "00001101-0000-1000-8000-00805F9B34FB",
    )


@pytest.mark.asyncio
async def test_register_and_unregister():
    """register/unregister가 올바른 D-Bus 호출을 수행"""
    agent = PairingAgent()

    # Mock bus
    mock_bus = AsyncMock()
    mock_introspection = MagicMock()
    mock_proxy = MagicMock()
    mock_agent_mgr = MagicMock()

    mock_bus.introspect = AsyncMock(return_value=mock_introspection)
    mock_bus.get_proxy_object = MagicMock(return_value=mock_proxy)
    mock_proxy.get_interface = MagicMock(return_value=mock_agent_mgr)
    mock_agent_mgr.call_register_agent = AsyncMock()
    mock_agent_mgr.call_request_default_agent = AsyncMock()
    mock_agent_mgr.call_unregister_agent = AsyncMock()

    # register
    await agent.register(mock_bus)
    mock_bus.export.assert_called_once_with(AGENT_PATH, agent)
    mock_agent_mgr.call_register_agent.assert_awaited_once_with(
        AGENT_PATH, AGENT_CAPABILITY
    )
    mock_agent_mgr.call_request_default_agent.assert_awaited_once_with(AGENT_PATH)

    # unregister
    await agent.unregister(mock_bus)
    mock_agent_mgr.call_unregister_agent.assert_awaited_once_with(AGENT_PATH)
