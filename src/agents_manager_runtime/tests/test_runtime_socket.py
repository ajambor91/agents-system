"""Startup handshake of the manager runtime with the shared runtime: bounded, never fatal."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents_manager_runtime.runtime.socket import Socket


class HandshakeTests(unittest.TestCase):
    def socket(self, exists: bool) -> Socket:
        handshake = Socket.__new__(Socket)
        handshake._can_connect = False
        handshake._socket = MagicMock()
        handshake._socket.is_connected = False
        handshake._socket.socket_exists.return_value = exists
        return handshake

    def test_missing_shared_runtime_ends_after_the_retries(self) -> None:
        handshake = self.socket(exists=False)
        with patch("agents_manager_runtime.runtime.socket.time.sleep") as sleep:
            self.assertFalse(handshake.connect())
        self.assertEqual(sleep.call_count, Socket._CONNECTION_RETRIES)
        self.assertIsNone(handshake.send())
        handshake._socket.send.assert_not_called()

    def test_connected_handshake_is_sent_once_and_closed(self) -> None:
        handshake = self.socket(exists=True)
        handshake._socket.connect.side_effect = lambda: setattr(handshake._socket, "is_connected", True)
        self.assertTrue(handshake.connect())
        handshake.send()
        handshake._socket.send.assert_called_once_with(module_name="agents_manager", method="connect_agents_runtime")
        handshake._socket.close.assert_called_once()

    def test_a_failing_handshake_does_not_stop_the_runtime(self) -> None:
        handshake = self.socket(exists=True)
        handshake._can_connect = True
        handshake._socket.is_connected = True
        handshake._socket.send.side_effect = OSError("broken pipe")
        self.assertIsNone(handshake.send())


if __name__ == "__main__":
    unittest.main()
