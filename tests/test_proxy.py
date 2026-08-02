"""proxy.py CLI 单元测试（mock API，不连真实服务）。"""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import yaml

import proxy


class TestInit(unittest.TestCase):
    def _tmp(self) -> Path:
        return Path(tempfile.mkdtemp()) / "config.yaml"

    def test_gen_config_creates_minimal(self) -> None:
        path = self._tmp()
        proxy._gen_config("https://sub.example.com/clash", path)
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.assertEqual(data["external-controller"], "127.0.0.1:9090")
        self.assertEqual(data["proxy-providers"]["airport"]["url"],
                         "https://sub.example.com/clash")
        self.assertEqual(data["proxy-groups"][0]["use"], ["airport"])
        self.assertEqual(data["rules"], ["MATCH,CroLAX"])
        self.assertTrue((path.parent / "providers").is_dir())

    def test_gen_config_refuses_existing(self) -> None:
        path = self._tmp()
        path.write_text("已有配置", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            proxy._gen_config("https://sub.example.com/clash", path)
        self.assertEqual(path.read_text(encoding="utf-8"), "已有配置")  # 未覆盖

    def test_cmd_init_ok(self) -> None:
        path = self._tmp()
        with patch("proxy._gen_config", return_value=path) as gen:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_init(type("A", (), {"url": "https://x"})())
        self.assertEqual(rc, 0)
        gen.assert_called_once_with("https://x")
        self.assertIn("已生成", buf.getvalue())

    def test_cmd_init_existing_config(self) -> None:
        with patch("proxy._gen_config",
                   side_effect=FileExistsError("配置已存在")):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_init(type("A", (), {"url": "https://x"})())
        self.assertEqual(rc, 1)
        self.assertIn("配置已存在", buf.getvalue())


class TestRelativeTime(unittest.TestCase):
    def _iso(self, delta: timedelta) -> str:
        return (datetime.now() - delta).isoformat()

    def test_just_now(self) -> None:
        self.assertEqual(proxy._relative_time(self._iso(timedelta(seconds=30))), "刚刚")

    def test_minutes(self) -> None:
        self.assertEqual(proxy._relative_time(self._iso(timedelta(minutes=5))), "5 分钟前")

    def test_hours(self) -> None:
        self.assertEqual(proxy._relative_time(self._iso(timedelta(hours=3))), "3 小时前")

    def test_days(self) -> None:
        self.assertEqual(proxy._relative_time(self._iso(timedelta(days=2))), "2 天前")

    def test_empty(self) -> None:
        self.assertEqual(proxy._relative_time(""), "-")
        self.assertEqual(proxy._relative_time(None), "-")

    def test_invalid(self) -> None:
        self.assertEqual(proxy._relative_time("not-a-date"), "-")


class TestStatus(unittest.TestCase):
    def test_status_output(self) -> None:
        fake_cfg = {"external-controller": "127.0.0.1:9090",
                    "proxy-groups": [{"name": "CroLAX", "type": "select"}],
                    "proxy-providers": {"airport": {"type": "http"}}}
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api, \
             patch("proxy._service_active", return_value=True), \
             patch("os.environ", {}, create=True):
            inst = mock_api.return_value
            inst.get_config.return_value = {"mode": "Rule"}
            inst.get_proxies.return_value = {"CroLAX": {"now": "V2-JP01"}}
            inst.provider_status.return_value = {"updatedAt": "2026-08-02T18:00:00+08:00"}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_status(None)  # type: ignore[arg-type]
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("CroLAX", out)
        self.assertIn("V2-JP01", out)
        self.assertIn("订阅刷新", out)
        self.assertIn("未开启", out)

    def test_status_output_without_provider(self) -> None:
        """未配置 proxy-providers 时订阅刷新显示 -。"""
        fake_cfg = {"external-controller": "127.0.0.1:9090",
                    "proxy-groups": [{"name": "CroLAX", "type": "select"}]}
        with patch("proxy.load_clash_config", return_value=fake_cfg), \
             patch("proxy.ClashAPI") as mock_api, \
             patch("proxy._service_active", return_value=True):
            inst = mock_api.return_value
            inst.get_config.return_value = {"mode": "Rule"}
            inst.get_proxies.return_value = {"CroLAX": {"now": "V2-JP01"}}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = proxy.cmd_status(None)  # type: ignore[arg-type]
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("订阅刷新: -", out)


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
