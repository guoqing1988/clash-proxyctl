"""clash_api 单元测试（mock HTTP，不连真实 API）。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clash_api import (ClashAPI, ClashAPIError, api_base, find_provider,
                       find_select_group, load_clash_config)


class FakeResp:
    """模拟 urllib response。"""

    def __init__(self, data: bytes = b"") -> None:
        self._data = data

    def __enter__(self) -> "FakeResp":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._data


class TestDelay(unittest.TestCase):
    def setUp(self) -> None:
        self.api = ClashAPI("http://127.0.0.1:9090")

    @patch("clash_api.urllib.request.urlopen")
    def test_delay_ok(self, mock_open) -> None:
        mock_open.return_value = FakeResp(json.dumps({"delay": 45}).encode())
        self.assertEqual(self.api.delay("V2-JP01", "https://x/generate_204"), 45)

    @patch("clash_api.urllib.request.urlopen")
    def test_delay_timeout_message(self, mock_open) -> None:
        mock_open.return_value = FakeResp(json.dumps({"message": "timeout"}).encode())
        self.assertIsNone(self.api.delay("V2-JP01", "https://x/generate_204"))

    @patch("clash_api.urllib.request.urlopen")
    def test_delay_connection_error(self, mock_open) -> None:
        mock_open.side_effect = OSError("connection refused")
        self.assertIsNone(self.api.delay("V2-JP01", "https://x/generate_204"))

    @patch("clash_api.urllib.request.urlopen")
    def test_select_sends_put_with_body(self, mock_open) -> None:
        mock_open.return_value = FakeResp()
        self.api.select("CroLAX", "V2-JP01")
        req = mock_open.call_args[0][0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertTrue(req.full_url.endswith("/proxies/CroLAX"))
        self.assertEqual(json.loads(req.data), {"name": "V2-JP01"})

    @patch("clash_api.urllib.request.urlopen")
    def test_select_quotes_node_name(self, mock_open) -> None:
        mock_open.return_value = FakeResp()
        self.api.select("CroLAX", "V2-JP01(x5)")
        req = mock_open.call_args[0][0]
        self.assertIn("/proxies/CroLAX", req.full_url)
        self.assertIn("V2-JP01(x5)", json.loads(req.data)["name"])

    @patch("clash_api.urllib.request.urlopen")
    def test_refresh_provider(self, mock_open) -> None:
        mock_open.return_value = FakeResp()
        self.api.refresh_provider("airport")
        req = mock_open.call_args[0][0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertTrue(req.full_url.endswith("/providers/proxies/airport"))

    @patch("clash_api.urllib.request.urlopen")
    def test_version_ok(self, mock_open) -> None:
        mock_open.return_value = FakeResp(json.dumps({"version": "v1.19.13"}).encode())
        self.assertEqual(self.api.version(), "v1.19.13")

    def test_connection_error_raises(self) -> None:
        with patch("clash_api.urllib.request.urlopen",
                   side_effect=OSError("refused")):
            with self.assertRaises(ClashAPIError):
                self.api.version()


class TestConfig(unittest.TestCase):
    def _write(self, text: str) -> Path:
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        tmp.write(text)
        tmp.close()
        return Path(tmp.name)

    def test_load_config(self) -> None:
        p = self._write("external-controller: 127.0.0.1:9090\nmixed-port: 7890\n")
        try:
            cfg = load_clash_config(p)
            self.assertEqual(cfg["external-controller"], "127.0.0.1:9090")
            self.assertEqual(cfg["mixed-port"], 7890)
        finally:
            p.unlink()

    def test_load_config_missing_file(self) -> None:
        with self.assertRaises(ClashAPIError):
            load_clash_config(Path("/nonexistent/config.yaml"))

    def test_api_base_default(self) -> None:
        self.assertEqual(api_base({}), "http://127.0.0.1:9090")

    def test_api_base_with_controller(self) -> None:
        cfg = {"external-controller": "127.0.0.1:9091"}
        self.assertEqual(api_base(cfg), "http://127.0.0.1:9091")

    def test_find_select_group(self) -> None:
        cfg = {"proxy-groups": [
            {"name": "G1", "type": "url-test"},
            {"name": "CroLAX", "type": "select"},
        ]}
        self.assertEqual(find_select_group(cfg), "CroLAX")

    def test_find_select_group_missing(self) -> None:
        with self.assertRaises(ClashAPIError):
            find_select_group({"proxy-groups": []})

    def test_find_provider(self) -> None:
        cfg = {"proxy-providers": {"airport": {"type": "http"}}}
        self.assertEqual(find_provider(cfg), "airport")

    def test_find_provider_missing(self) -> None:
        with self.assertRaises(ClashAPIError):
            find_provider({})


if __name__ == "__main__":
    unittest.main()
