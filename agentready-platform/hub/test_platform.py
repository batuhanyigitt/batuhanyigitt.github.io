"""Offline checks for the two platform integration paths."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from agentready.public import scan
from agentready_cloud.client import read_public
from commerceflow.domain.normalize import normalize_payload
from commerceflow.domain.rules import evaluate
from knowledgecore.corpus import load_corpus

from hub.build import policy


class Platform(unittest.IsolatedAsyncioTestCase):
    async def test_storefront_reads(self):
        with patch("agentready_cloud.client.destination", return_value=("shop.example", "192.0.2.1", "/")), \
                patch("agentready_cloud.client._request") as request:
            request.side_effect = [(200, None, b'{"namespaces":["wc/store/v1"]}'),
                                   (404, None, b""), (200, None, b"[]")]
            self.assertEqual(await scan("shop.example", read_public),
                             {"store_api": "ok", "ucp": "http_404", "product": "empty_catalog"})

    def test_order_policy(self):
        fixture = Path("commerceflow-ai/fixtures/orders/order_1001.json")
        route = evaluate(normalize_payload(json.loads(fixture.read_text()))).route.value
        source, passage = policy(load_corpus(Path("knowledgecore-ai/corpus")), route)
        self.assertEqual(source, "oakline-shipping-policy")
        self.assertTrue(passage)
