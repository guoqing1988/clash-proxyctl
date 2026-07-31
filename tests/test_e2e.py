"""E2E 真实 API 全流程测试（需 clash 服务运行）。

select 测试选"当前节点"本身，不改变运行时状态。
"""
import subprocess
import unittest

from clash_api import (ClashAPI, ClashAPIError, api_base, find_provider,
                       find_select_group, load_clash_config)

TEST_URL = "https://www.gstatic.com/generate_204"


def service_active() -> bool:
    try:
        r = subprocess.run(["systemctl", "is-active", "clash"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "active"
    except (OSError, subprocess.TimeoutExpired):
        return False


@unittest.skipUnless(service_active(), "clash 服务未运行，跳过 E2E")
class TestE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_clash_config()
        cls.api = ClashAPI(api_base(cls.config))
        cls.group = find_select_group(cls.config)

    def test_version(self) -> None:
        self.assertIn("v1.", self.api.version())

    def test_select_link(self) -> None:
        """测速 → 选当前节点 → 确认 now 未变（完整链路）。"""
        info = self.api.get_proxies()[self.group]
        nodes = [n for n in info.get("all", []) if not str(n).startswith("(勿选)")]
        self.assertTrue(nodes, "组内无节点")
        now = str(info.get("now", ""))
        delays = [self.api.delay(n, TEST_URL) for n in nodes[:5]]
        self.assertTrue(any(d is not None for d in delays), "前 5 节点全部超时")
        self.api.select(self.group, now)  # 选回当前节点，无副作用
        new_now = str(self.api.get_proxies()[self.group].get("now", ""))
        self.assertEqual(new_now, now)

    def test_refresh_link(self) -> None:
        """真实刷新订阅并确认节点数更新（需配置含 proxy-providers）。"""
        try:
            provider = find_provider(self.config)
        except ClashAPIError as e:
            self.skipTest(f"未配置 proxy-providers：{e}")
        self.api.refresh_provider(provider)
        status = self.api.provider_status(provider)
        self.assertIn("proxies", status)
        self.assertIsInstance(status["proxies"], list)


if __name__ == "__main__":
    unittest.main()
