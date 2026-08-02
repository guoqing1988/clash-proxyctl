"""迁移脚本单元测试（临时配置，不碰真实配置）。"""
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.migrate_config import migrate

SAMPLE = """
port: 7890
mode: Rule
proxies:
  - name: V2-JP01
    type: vmess
    server: 1.2.3.4
  - name: V2-SG03
    type: vmess
    server: 5.6.7.8
proxy-groups:
  - name: CroLAX
    type: select
    proxies:
      - V2-JP01
      - V2-SG03
rules:
  - DOMAIN,example.com,CroLAX
"""


class TestMigrate(unittest.TestCase):
    def _run(self, content: str, url: str) -> dict:
        tmp = tempfile.NamedTemporaryFile(suffix=".yaml", delete=False)
        tmp.write(content.encode())
        tmp.close()
        path = Path(tmp.name)
        backup = path.with_suffix(".yaml.bak")
        try:
            migrate(path, url)
            with path.open(encoding="utf-8") as f:
                return yaml.safe_load(f)
        finally:
            path.unlink(missing_ok=True)
            backup.unlink(missing_ok=True)

    def test_migrate_creates_provider(self) -> None:
        data = self._run(SAMPLE, "https://sub.example.com/clash")
        self.assertNotIn("proxies", data)  # 静态节点已删除
        provider = data["proxy-providers"]["airport"]
        self.assertEqual(provider["url"], "https://sub.example.com/clash")
        self.assertEqual(provider["interval"], 0)
        self.assertEqual(data["proxy-groups"][0]["use"], ["airport"])
        self.assertNotIn("proxies", data["proxy-groups"][0])  # 旧静态引用已清除
        self.assertEqual(data["rules"][0], "DOMAIN,example.com,CroLAX")  # rules 不动

    def test_migrate_idempotent(self) -> None:
        data = self._run(SAMPLE, "https://sub.example.com/clash")
        self._run(yaml.safe_dump(data), "https://sub.example.com/clash")  # 不抛错

    def test_migrate_no_select_group(self) -> None:
        with self.assertRaises(ValueError):
            self._run("proxies: []\nproxy-groups: []\nrules: []\n",
                      "https://sub.example.com/clash")


if __name__ == "__main__":
    unittest.main()
