"""proxy.py CLI 单元测试（mock API，不连真实服务）。"""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import proxy


class TestStatus(unittest.TestCase):
    def test_status_output(self) -> None:
        fake_cfg = {"external-controller": "127.0.0.1:9090",
                    "proxy-groups": [{"name": "CroLAX", "type": "select"}]}
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api, \
             patch("proxy._service_active", return_value=True), \
             patch("os.environ", {}, create=True):
            inst = mock_api.return_value
            inst.get_config.return_value = {"mode": "Rule"}
            inst.get_proxies.return_value = {"CroLAX": {"now": "V2-JP01"}}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_status(None)  # type: ignore[arg-type]
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("CroLAX", out)
        self.assertIn("V2-JP01", out)
        self.assertIn("未开启", out)


class TestSelect(unittest.TestCase):
    def _fake_cfg(self) -> dict:
        return {"external-controller": "127.0.0.1:9090",
                "proxy-groups": [{"name": "CroLAX", "type": "select"}]}

    def test_select_flow(self) -> None:
        fake_cfg = self._fake_cfg()
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api, \
             patch("proxy.interactive_select", return_value="V2-JP01"):
            inst = mock_api.return_value
            inst.get_proxies.return_value = {
                "CroLAX": {"now": "V2-SG03",
                           "all": ["V2-JP01", "(勿选)流量：1 G", "V2-SG03"]}}
            inst.delay.side_effect = [45, None]
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_select(None)  # type: ignore[arg-type]
        self.assertEqual(rc, 0)
        inst.select.assert_called_once_with("CroLAX", "V2-JP01")
        self.assertIn("已切换", buf.getvalue())

    def test_select_cancel(self) -> None:
        fake_cfg = self._fake_cfg()
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api, \
             patch("proxy.interactive_select", side_effect=KeyboardInterrupt):
            inst = mock_api.return_value
            inst.get_proxies.return_value = {
                "CroLAX": {"now": "", "all": ["V2-JP01"]}}
            inst.delay.return_value = 45
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_select(None)  # type: ignore[arg-type]
        self.assertEqual(rc, 130)
        inst.select.assert_not_called()


class TestRefresh(unittest.TestCase):
    def test_refresh_ok(self) -> None:
        fake_cfg = {"external-controller": "127.0.0.1:9090",
                    "proxy-providers": {"airport": {"type": "http"}}}
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api:
            inst = mock_api.return_value
            inst.provider_status.return_value = {"proxies": [{}] * 31}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_refresh(None)  # type: ignore[arg-type]
        self.assertEqual(rc, 0)
        inst.refresh_provider.assert_called_once_with("airport")
        self.assertIn("31", buf.getvalue())

    def test_refresh_failure(self) -> None:
        fake_cfg = {"external-controller": "127.0.0.1:9090",
                    "proxy-providers": {"airport": {"type": "http"}}}
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api:
            inst = mock_api.return_value
            inst.refresh_provider.side_effect = proxy.ClashAPIError("订阅失败")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_refresh(None)  # type: ignore[arg-type]
        self.assertEqual(rc, 1)


class TestMain(unittest.TestCase):
    def test_main_api_error_hint(self) -> None:
        with patch("proxy.cmd_status", side_effect=proxy.ClashAPIError("无法连接 mihomo API")):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.main(["status"])
        self.assertEqual(rc, 1)
        self.assertIn("sudo systemctl start clash", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
