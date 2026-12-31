"""Connection settings: held as given, checked before a connection is opened."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from lib.unix_socket import SocketConfiguration
from lib.unix_socket.transport import UnixSocketTransport


class SocketConfigurationTests(unittest.TestCase):
    def test_every_setting_is_required_and_read_only(self):
        settings = SocketConfiguration(Path('/tmp/app.sock'), 0.25, None, 1024)
        self.assertEqual((settings.socket_path, settings.connect_timeout, settings.request_timeout,
                          settings.maximum_response_bytes), (Path('/tmp/app.sock'), 0.25, None, 1024))
        with self.assertRaises(TypeError):
            SocketConfiguration(Path('/tmp/app.sock'))
        with self.assertRaises(AttributeError):
            settings.socket_path = Path('/tmp/other.sock')

    def test_impossible_settings_are_refused_before_connecting(self):
        for connect, request, limit in ((1, 1, 0), (1, 1, -5), (-1, 1, 10), (1, -0.1, 10)):
            with self.subTest(connect=connect, request=request, limit=limit), self.assertRaises(ValueError):
                UnixSocketTransport().connect(SocketConfiguration('/nonexistent/app.sock', connect, request, limit))


if __name__ == '__main__':
    unittest.main()
