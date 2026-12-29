import asyncio
import unittest
from unittest.mock import patch

from agentready_cloud.policy import Blocked, destination


class Policy(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dns = self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo"))

    async def test_public(self):
        self.dns.return_value = [(0, 0, 0, "", ("1.1.1.1", 443))]
        self.assertEqual(await destination("https://Shop.example:443/a?q=1#x"),
                         ("shop.example", "1.1.1.1", "/a?q=1"))
        self.assertEqual(self.dns.call_args.args, ("shop.example.", 443))


def invalid_url(url):
    async def check(self):
        with self.assertRaises(Blocked):
            await destination(url)
        self.dns.assert_not_called()
    return check


for name, url in {
    "http": "http://shop.example", "file": "file:///etc",
    "credentials": "https://user@shop.example", "port": "https://shop.example:444",
    "localhost": "https://localhost", "local": "https://shop.local",
    "hex": "https://0x7f.1", "decimal": "https://2130706433",
    "loopback": "https://127.0.0.1", "ipv6": "https://[::1]",
    "metadata": "https://169.254.169.254", "space": "https://shop.example/a b",
}.items():
    setattr(Policy, "test_" + name, invalid_url(url))


def invalid_dns(ip):
    async def check(self):
        self.dns.return_value = [(0, 0, 0, "", (x, 443)) for x in ("1.1.1.1", ip)]
        with self.assertRaises(Blocked):
            await destination("https://shop.example")
    return check


for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "100.64.0.1",
           "224.0.0.1", "168.63.129.16"):
    setattr(Policy, "test_mixed_" + ip.replace(".", "_"), invalid_dns(ip))
