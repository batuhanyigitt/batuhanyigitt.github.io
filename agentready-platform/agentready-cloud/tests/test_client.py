import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from agentready_cloud import client

URL = "https://shop.example/"
OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"


class Client(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dns = self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo"))
        self.dns.return_value = [(0, 0, 0, "", ("1.1.1.1", 443))]
        self.reader = AsyncMock()
        self.writer = MagicMock()
        self.writer.drain = AsyncMock()
        self.connect = self.enterContext(patch("asyncio.open_connection"))
        self.connect.return_value = self.reader, self.writer

    async def test_pinning(self):
        self.reader.read.return_value = OK
        self.assertEqual(await client.fetch(URL), (200, b"ok"))
        self.assertEqual(self.connect.call_args.args, ("1.1.1.1", 443))
        self.assertEqual(self.connect.call_args.kwargs["server_hostname"], "shop.example")
        self.assertIn(b"Host: shop.example", self.writer.write.call_args.args[0])

    async def test_public_timeout(self):
        self.reader.read.side_effect = TimeoutError
        self.assertEqual(await client.read_public(URL), ("timeout", b""))

    async def test_no_follow(self):
        self.reader.read.side_effect = [b"HTTP/1.1 302 Found\r\nLocation: /next\r\n\r\n"]
        self.assertEqual(await client.read_public(URL), ("http_302", b""))
        self.assertEqual(self.dns.await_count, 1)

    async def test_redirect(self):
        self.reader.read.side_effect = [b"HTTP/1.1 302 Found\r\nLocation: /next\r\n\r\n", OK]
        self.assertEqual(await client.fetch(URL), (200, b"ok"))
        self.assertEqual(self.dns.await_count, 2)
        self.assertIn(b"GET /next ", self.writer.write.call_args.args[0])

    async def test_block_redirect(self):
        self.reader.read.return_value = b"HTTP/1.1 301 Moved\r\nLocation: //127.0.0.1/\r\n\r\n"
        with self.assertRaises(client.Blocked):
            await client.fetch(URL)
        self.connect.assert_awaited_once()

    async def test_redirect_limit(self):
        self.reader.read.return_value = b"HTTP/1.1 307 Again\r\nLocation: /\r\n\r\n"
        with self.assertRaises(client.Blocked):
            await client.fetch(URL)
        self.assertEqual(self.connect.await_count, 6)

    async def test_size(self):
        self.reader.read.return_value = OK
        with patch.object(client, "MAX_BYTES", 1), self.assertRaises(client.Blocked):
            await client.fetch(URL)
        self.writer.transport.abort.assert_called_once()

    async def test_slow_stream(self):
        async def drip(size):
            await asyncio.sleep(0.01)
            return b"H"
        self.reader.read.side_effect = drip
        with patch.object(client, "TIMEOUT", 0.1), self.assertRaises(TimeoutError):
            await client.fetch(URL)
        self.writer.transport.abort.assert_called_once()
