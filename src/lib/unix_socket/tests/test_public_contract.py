"""Public builder flow and real socket exchange tests."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.client import UnixSocketClient
from lib.unix_socket.codec import MessageCodec
from lib.unix_socket.exceptions import (
    ClientNotConfiguredException, UnixSocketConnectionException, UnixSocketProtocolException,
    UnixSocketSerializationException, UnixSocketTimeoutException,
)
from lib.unix_socket.models import Request
from lib.unix_socket.transport import UnixSocketTransport


def configuration(path, limit=1024, timeout=1.0):
    return SocketConfiguration(Path(path), 1.0, timeout, limit)


class PublicContractTests(unittest.TestCase):
    def test_configuration_required_and_get_requires_create(self):
        builder = SocketClientBuilder.configure()
        with self.assertRaises(ClientNotConfiguredException):
            builder.get()
        for value in (None, object(), {}):
            with self.assertRaises(TypeError):
                SocketClientBuilder.create(value)
        with self.assertRaises(TypeError):
            SocketClientBuilder.create()

    def test_defaults_and_independent_builders(self):
        settings = configuration('/tmp/example.sock')
        first = SocketClientBuilder.create(settings).get()
        second = SocketClientBuilder.create(configuration=settings).get()
        self.assertIsInstance(first, SocketClient)
        self.assertIsInstance(first._client, UnixSocketClient)
        self.assertIsNot(first, second)
        self.assertIsNot(first._client.transport, second._client.transport)
        self.assertFalse(first.is_connected)

    def test_an_unconnected_client_can_be_replaced(self):
        builder = SocketClientBuilder()
        first = builder.create(configuration('/tmp/one.sock')).get()
        self.assertIsNot(builder.create(configuration('/tmp/two.sock')).get(), first)

    def test_custom_components_and_facade_delegation(self):
        class Transport(UnixSocketTransport):
            def connect(self, configuration):
                self.configuration = configuration
                self.opened = True
            @property
            def is_connected(self):
                return getattr(self, 'opened', False)
            def exchange(self, frame, *, timeout=None):
                self.last_frame, self.last_timeout = frame, timeout
                return b'{"request_id":"one","successful":true,"result":42}\n'
            def close(self):
                self.opened = False
        class Client(UnixSocketClient):
            pass
        class Codec(MessageCodec):
            pass
        builder = SocketClientBuilder.configure(client=Client, codec=Codec, transport=Transport)
        settings = configuration('/tmp/example.sock')
        facade = builder.create(settings).get()
        self.assertIs(facade.connect(), facade)
        transport = facade._client.transport
        self.assertIs(transport.configuration, settings)
        self.assertEqual(facade.send('module', 'ping', {'a': 1}, timeout=0.5).result, 42)
        self.assertEqual(transport.last_timeout, 0.5)
        self.assertEqual(json.loads(transport.last_frame)['payload'],
                         {'module_name': 'module', 'method': 'ping', 'kwargs': {'a': 1}})
        with self.assertRaises(RuntimeError):
            builder.create(settings)
        facade.close()
        self.assertFalse(facade.is_connected)
        with self.assertRaises(TypeError):
            SocketClientBuilder.configure(client=object)

    def test_codec_rejects_invalid_frames_and_data(self):
        codec = MessageCodec()
        for frame in (b'{}', b'{}\n{}\n', b'{}\n', b'{"request_id":"x","successful":false}\n'):
            with self.assertRaises(UnixSocketProtocolException):
                codec.decode_response(frame)
        with self.assertRaises(UnixSocketSerializationException):
            codec.encode_request(Request('ping', {'value': float('nan')}))

    def test_real_socket_partial_reads_and_repeated_messages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.sock'
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(server.close)
            server.settimeout(2.0)
            server.bind(str(path))
            server.listen(1)
            failures = []
            def serve():
                try:
                    connection, _ = server.accept()
                    with connection, connection.makefile('rb') as stream:
                        for _ in range(2):
                            request = json.loads(stream.readline())
                            response = json.dumps({'request_id': request['request_id'], 'successful': True, 'result': request['payload']}).encode() + b'\n'
                            connection.sendall(response[:5])
                            connection.sendall(response[5:])
                except Exception as exc:
                    failures.append(exc)
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            facade = SocketClientBuilder.create(configuration(path)).get()
            try:
                facade.connect()
                for number in range(2):
                    self.assertEqual(facade.send('echo', 'say', {'number': number}).result['kwargs'], {'number': number})
            finally:
                facade.close()
                server.close()
                thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(failures, [])

    def test_response_size_limit(self):
        transport = UnixSocketTransport()
        transport._socket = Mock()
        transport._socket.recv.return_value = b'12345\n'
        transport._configuration = configuration('/tmp/example.sock', limit=5)
        with self.assertRaises(UnixSocketProtocolException):
            transport.exchange(b'ping\n')
        transport.close()

    def test_a_silent_or_closed_server_is_an_error_and_drops_the_connection(self):
        for answer, timeout, error in ((None, 0.1, UnixSocketTimeoutException), (b'', 1.0, UnixSocketProtocolException),
                                       (b'{"half', 1.0, UnixSocketProtocolException)):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'test.sock'
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                    server.bind(str(path))
                    server.listen(1)
                    facade = SocketClientBuilder.create(configuration(path, timeout=timeout)).get().connect()
                    connection, _ = server.accept()
                    if answer is not None:
                        connection.sendall(answer)
                        connection.shutdown(socket.SHUT_WR)
                    with self.assertRaises(error):
                        facade.send('module', 'ping')
                    self.assertFalse(facade.is_connected)
                    with self.assertRaises(UnixSocketConnectionException):
                        facade.send('module', 'ping')
                    connection.close()


if __name__ == '__main__':
    unittest.main()
