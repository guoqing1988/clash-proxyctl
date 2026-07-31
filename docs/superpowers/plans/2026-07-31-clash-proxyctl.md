# proxyctl 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现 `proxy` 命令：on/off 切环境变量、select 测速选节点（立即生效）、refresh 刷新订阅。

**Architecture:** Python 标准库 CLI（proxy.py）通过 mihomo RESTful API（127.0.0.1:9090）操作代理；一次性迁移 config.yaml 为 proxy-providers；环境变量切换由 .zshrc 中的 zsh 函数完成（Python 无法改父 shell 环境变量）。

**Tech Stack:** Python 3.13 + 标准库（urllib/argparse/unittest/termios）+ 系统已装 PyYAML 6.0.3（配置解析）；测试用 unittest（无 pytest）。

## Global Constraints

- 仅 Python 标准库 + 系统已装 PyYAML，**禁止引入任何新依赖**
- Python 3.12+ 现代类型注解（`X | None`、内置泛型、`collections.abc`），**不写** `from __future__ import annotations`
- 代码中的提示与注释使用中文
- 测试框架为 unittest（`python3 -m unittest discover -s tests -v`）
- 真实测试优先：E2E 连真实 mihomo API，仅单测 mock HTTP
- 不修改 rules 段、不管理 clash 服务启停、不设 GNOME 系统代理
- 涉及 `~/.config/clash/config.yaml` 与 `~/.zshrc` 的修改**必须先备份**
- Commit 格式 `<type>: <描述>`（feat/fix/refactor/docs/test/chore）

---

### Task 1: clash_api.py（API 客户端 + 配置加载）

**Files:**
- Create: `~/tools/proxyctl/clash_api.py`
- Test: `~/tools/proxyctl/tests/test_clash_api.py`
- Modify: `~/tools/proxyctl/CLAUDE.md`（技术约束补充 PyYAML）

**Interfaces:**
- Produces: `ClashAPI(base: str, timeout: float = 5.0)`，方法 `version() -> str`、`get_config() -> dict[str, object]`、`get_proxies() -> dict[str, dict[str, object]]`、`delay(name, url, timeout_ms=3000) -> int | None`、`select(group, name) -> None`、`refresh_provider(name) -> None`、`provider_status(name) -> dict[str, object]`；`ClashAPIError` 异常；`load_clash_config(path=DEFAULT_CONFIG) -> dict[str, object]`、`api_base(config) -> str`、`find_select_group(config) -> str`、`find_provider(config) -> str`

- [ ] **Step 1: 更新 CLAUDE.md 技术约束（约束先行，先改文档）**

`~/tools/proxyctl/CLAUDE.md` 中"仅标准库（不引入第三方依赖）"改为"Python 标准库 + 系统已安装的 PyYAML（仅用于 config.yaml 解析），禁止引入其他新依赖"。

- [ ] **Step 2: 写失败测试 `tests/test_clash_api.py`**

```python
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
        self.assertIn("V2-JP01%28x5%29", req.full_url)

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
```

- [ ] **Step 3: 运行确认失败**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_clash_api -v 2>&1 | tail -3`
Expected: FAIL（`ModuleNotFoundError: No module named 'clash_api'`）

- [ ] **Step 4: 实现 `clash_api.py`**

```python
"""mihomo RESTful API 客户端与配置加载。

网络请求用标准库 urllib；config.yaml 解析用系统已装 PyYAML。
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path.home() / ".config/clash/config.yaml"


class ClashAPIError(Exception):
    """mihomo API 调用或配置读取失败。"""


class ClashAPI:
    """封装 mihomo external-controller RESTful API。"""

    def __init__(self, base: str, timeout: float = 5.0) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, body: object | None = None,
                 timeout: float | None = None) -> object:
        """发请求并解析 JSON 响应；无响应体返回 None。"""
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ClashAPIError(f"无法连接 mihomo API（{self.base}）：{e}") from e
        except (json.JSONDecodeError, KeyError) as e:
            raise ClashAPIError(f"API 响应解析失败（{path}）：{e}") from e

    def version(self) -> str:
        resp = self._request("GET", "/version")
        return str(resp["version"])  # type: ignore[index]

    def get_config(self) -> dict[str, object]:
        """GET /configs：mode、端口等运行时配置。"""
        resp = self._request("GET", "/configs")
        return dict(resp)  # type: ignore[arg-type]

    def get_proxies(self) -> dict[str, dict[str, object]]:
        """GET /proxies：全部代理（组与节点）。"""
        resp = self._request("GET", "/proxies")
        proxies = resp["proxies"]  # type: ignore[index]
        return {k: dict(v) for k, v in proxies.items()}  # type: ignore[union-attr]

    def delay(self, name: str, url: str, timeout_ms: int = 3000) -> int | None:
        """测速节点，返回毫秒延时；失败/超时返回 None。"""
        query = urllib.parse.urlencode({"url": url, "timeout": str(timeout_ms)})
        path = f"/proxies/{urllib.parse.quote(name)}/delay?{query}"
        try:
            resp = self._request("GET", path, timeout=timeout_ms / 1000 + 2)
        except ClashAPIError:
            return None
        if isinstance(resp, dict) and "delay" in resp:
            return int(resp["delay"])
        return None

    def select(self, group: str, name: str) -> None:
        """为 select 组选择节点，运行时直改，立即生效。"""
        self._request("PUT", f"/proxies/{urllib.parse.quote(group)}", {"name": name})

    def refresh_provider(self, name: str) -> None:
        """手动刷新订阅 provider（拉取最新订阅）。"""
        self._request("PUT", f"/providers/proxies/{urllib.parse.quote(name)}",
                      timeout=120)

    def provider_status(self, name: str) -> dict[str, object]:
        """GET provider 状态（节点数、更新时间）。"""
        resp = self._request("GET", f"/providers/proxies/{urllib.parse.quote(name)}")
        return dict(resp)  # type: ignore[arg-type]


def load_clash_config(path: Path = DEFAULT_CONFIG) -> dict[str, object]:
    """读取 clash 配置，返回顶层映射。"""
    try:
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except OSError as e:
        raise ClashAPIError(f"无法读取配置 {path}：{e}") from e
    except yaml.YAMLError as e:
        raise ClashAPIError(f"配置解析失败 {path}：{e}") from e
    if not isinstance(data, dict):
        raise ClashAPIError(f"配置格式错误：{path} 顶层不是映射")
    return data


def api_base(config: dict[str, object]) -> str:
    """从 external-controller 构造 API 地址（缺省 127.0.0.1:9090）。"""
    ec = config.get("external-controller")
    if not isinstance(ec, str):
        return "http://127.0.0.1:9090"
    return ec if ec.startswith("http") else f"http://{ec}"


def find_select_group(config: dict[str, object]) -> str:
    """返回第一个 type: select 组名。"""
    groups = config.get("proxy-groups")
    if isinstance(groups, list):
        for g in groups:
            if isinstance(g, dict) and g.get("type") == "select" and g.get("name"):
                return str(g["name"])
    raise ClashAPIError("配置中未找到 type: select 的代理组")


def find_provider(config: dict[str, object]) -> str:
    """返回第一个 proxy-providers 的 provider 名。"""
    providers = config.get("proxy-providers")
    if isinstance(providers, dict) and providers:
        return next(iter(providers))
    raise ClashAPIError("配置中未找到 proxy-providers")
```

- [ ] **Step 5: 运行确认通过**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_clash_api -v 2>&1 | tail -3`
Expected: `OK`

- [ ] **Step 6: Commit**

```bash
cd ~/tools/proxyctl && git add CLAUDE.md clash_api.py tests/test_clash_api.py
git commit -m "feat: 添加 mihomo API 客户端与配置加载"
```

---

### Task 2: display.py（排序 / 过滤 / 渲染 / 交互选择）

**Files:**
- Create: `~/tools/proxyctl/display.py`
- Test: `~/tools/proxyctl/tests/test_display.py`

**Interfaces:**
- Consumes: 无（纯逻辑）
- Produces: `filter_selectable(nodes: Sequence[str]) -> list[str]`、`sort_by_delay(rows: Sequence[tuple[str, int | None]]) -> list[tuple[str, int | None]]`、`format_rows(rows, selected: int, current: str | None = None) -> str`、`interactive_select(rows, current: str | None = None) -> str`

- [ ] **Step 1: 写失败测试 `tests/test_display.py`**

```python
"""display 排序/过滤/渲染单元测试。"""
import unittest

from display import (filter_selectable, format_rows, sort_by_delay)


class TestFilter(unittest.TestCase):
    def test_filter_skip_nodes(self) -> None:
        nodes = ["V2-JP01", "(勿选)流量：8.432 G/100 G", "V2-SG03", "(勿选)有效期至2027-09-07"]
        self.assertEqual(filter_selectable(nodes), ["V2-JP01", "V2-SG03"])


class TestSort(unittest.TestCase):
    def test_sort_available_first_ascending(self) -> None:
        rows = [("A", None), ("B", 120), ("C", 45), ("D", 67)]
        self.assertEqual(sort_by_delay(rows), [("C", 45), ("D", 67), ("B", 120), ("A", None)])

    def test_sort_empty(self) -> None:
        self.assertEqual(sort_by_delay([]), [])


class TestFormat(unittest.TestCase):
    def test_format_rows_marks_current(self) -> None:
        rows = [("V2-JP01", 45), ("V2-SG03", None)]
        out = format_rows(rows, selected=0, current="V2-JP01")
        self.assertIn("✓当前", out)
        self.assertIn("45 ms", out)
        self.assertIn("超时", out)

    def test_format_rows_selected_highlight(self) -> None:
        out = format_rows([("V2-JP01", 45)], selected=0)
        self.assertIn("\x1b[7m", out)  # 反白高亮


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 运行确认失败**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_display -v 2>&1 | tail -3`
Expected: FAIL（`ModuleNotFoundError: No module named 'display'`）

- [ ] **Step 3: 实现 `display.py`**

```python
"""列表排序、渲染与终端交互（ANSI 转义，仅标准库）。"""
import sys
import termios
import tty
from collections.abc import Sequence

KEY_CTRL_C = "\x03"


def filter_selectable(nodes: Sequence[str]) -> list[str]:
    """过滤 (勿选) 前缀的信息节点。"""
    return [n for n in nodes if not n.startswith("(勿选)")]


def sort_by_delay(rows: Sequence[tuple[str, int | None]]) -> list[tuple[str, int | None]]:
    """按延时升序：可用在前（低延时优先），不可用（None）垫底。"""
    def key(row: tuple[str, int | None]) -> tuple[int, int]:
        delay = row[1]
        return (0, delay) if delay is not None else (1, 0)
    return sorted(rows, key=key)


def format_rows(rows: Sequence[tuple[str, int | None]], selected: int,
                current: str | None = None) -> str:
    """渲染选择列表；selected 为光标行（反白），current 为当前节点（标 ✓当前）。"""
    lines = []
    for i, (name, delay) in enumerate(rows):
        marker = ">" if i == selected else " "
        delay_s = f"{delay} ms" if delay is not None else "超时"
        current_s = "  ✓当前" if name == current else ""
        line = f"{marker} {i + 1:<3} {name:<24} {delay_s:>8}{current_s}"
        lines.append(f"\x1b[7m{line}\x1b[0m" if i == selected else line)
    return "\r\x1b[2K" + "\r\n".join(lines) + "\r"


class KeyReader:
    """cbreak 模式读取单个按键（方向键/字符）。"""

    def __enter__(self) -> "KeyReader":
        self.fd = sys.stdin.fileno()
        self._old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        return self

    def __exit__(self, *exc: object) -> None:
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self._old)
        print()

    def read(self) -> str:
        """返回按键动作：up / down / enter / other。"""
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            seq = sys.stdin.read(2)
            if seq == "[A":
                return "up"
            if seq == "[B":
                return "down"
            return "other"
        if ch in ("j", "J"):
            return "down"
        if ch in ("k", "K"):
            return "up"
        if ch in ("\r", "\n"):
            return "enter"
        if ch == KEY_CTRL_C:
            raise KeyboardInterrupt
        return "other"


def interactive_select(rows: Sequence[tuple[str, int | None]],
                       current: str | None = None) -> str:
    """上下键选择节点，回车返回节点名；Ctrl+C 抛 KeyboardInterrupt。"""
    ordered = sort_by_delay(list(rows))
    if not ordered:
        raise ValueError("没有可选节点")
    print("上下键选择节点，回车确认，Ctrl+C 取消：")
    with KeyReader() as reader:
        idx = 0
        while True:
            print(format_rows(ordered, idx, current), end="", flush=True)
            action = reader.read()
            if action == "up":
                idx = (idx - 1) % len(ordered)
            elif action == "down":
                idx = (idx + 1) % len(ordered)
            elif action == "enter":
                return ordered[idx][0]
```

- [ ] **Step 4: 运行确认通过**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_display -v 2>&1 | tail -3`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
cd ~/tools/proxyctl && git add display.py tests/test_display.py
git commit -m "feat: 添加测速列表排序与交互选择"
```

---

### Task 3: proxy.py（CLI：status / select / refresh）

**Files:**
- Create: `~/tools/proxyctl/proxy.py`（chmod +x）
- Test: `~/tools/proxyctl/tests/test_proxy.py`

**Interfaces:**
- Consumes: Task 1 的 `ClashAPI`/`ClashAPIError`/`load_clash_config`/`api_base`/`find_select_group`/`find_provider`；Task 2 的 `filter_selectable`/`interactive_select`/`sort_by_delay`
- Produces: `main(argv: list[str] | None = None) -> int`（退出码 0/1/130）

- [ ] **Step 1: 写失败测试 `tests/test_proxy.py`**

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_proxy -v 2>&1 | tail -3`
Expected: FAIL（`ModuleNotFoundError: No module named 'proxy'`）

- [ ] **Step 3: 实现 `proxy.py` 并设为可执行**

```python
#!/usr/bin/env python3
"""proxyctl：命令行管理 mihomo 代理（status / select / refresh）。

on/off 由 .zshrc 中的 proxy() 函数处理（Python 无法修改父 shell 环境变量），
本脚本负责其余子命令。
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys
from collections.abc import Sequence

from clash_api import (ClashAPI, ClashAPIError, api_base, find_provider,
                       find_select_group, load_clash_config)
from display import filter_selectable, interactive_select, sort_by_delay

TEST_URL = os.environ.get("PROXYCTL_TEST_URL",
                          "https://www.gstatic.com/generate_204")
TEST_TIMEOUT_MS = 3000
DELAY_WORKERS = 10


def _service_active() -> bool:
    """检查 clash systemd 服务是否在运行（只读，无需 sudo）。"""
    try:
        r = subprocess.run(["systemctl", "is-active", "clash"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "active"
    except (OSError, subprocess.TimeoutExpired):
        return False


def cmd_status(_args: argparse.Namespace) -> int:
    """显示服务/模式/当前节点/环境变量代理状态。"""
    config = load_clash_config()
    api = ClashAPI(api_base(config))
    group = find_select_group(config)
    service = "运行中" if _service_active() else "未运行"
    mode, now = "-", "-"
    try:
        mode = str(api.get_config().get("mode", "-"))
        group_info = api.get_proxies().get(group, {})
        now = str(group_info.get("now", "-")) if group_info else "-"
    except ClashAPIError as e:
        print(f"（API 不可用：{e}）")
    env_state = "已开启" if os.environ.get("http_proxy") else "未开启"
    print(f"clash 服务: {service}")
    print(f"模式: {mode}")
    print(f"当前节点（{group}）: {now}")
    print(f"环境变量代理: {env_state}")
    return 0


def cmd_select(_args: argparse.Namespace) -> int:
    """并发测速 → 排序 → 上下键选择 → 立即生效。"""
    config = load_clash_config()
    api = ClashAPI(api_base(config))
    group = find_select_group(config)
    group_info = api.get_proxies().get(group, {})
    nodes = filter_selectable([str(n) for n in group_info.get("all", [])])
    if not nodes:
        print(f"组 {group} 无可用节点")
        return 1
    current = str(group_info.get("now", "")) if group_info else ""
    rows: list[tuple[str, int | None]] = []
    print(f"测速中（{len(nodes)} 个节点，延时上限 {TEST_TIMEOUT_MS}ms）...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=DELAY_WORKERS) as ex:
        futures = {ex.submit(api.delay, n, TEST_URL, TEST_TIMEOUT_MS): n
                   for n in nodes}
        for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
            name = futures[fut]
            rows.append((name, fut.result()))
            print(f"\r进度 [{i}/{len(nodes)}] {name}", end="", flush=True)
    print("\r" + " " * 60 + "\r", end="")
    rows = sort_by_delay(rows)
    try:
        picked = interactive_select(rows, current)
    except KeyboardInterrupt:
        print("已取消")
        return 130
    api.select(group, picked)
    print(f"已切换到 {picked}（立即生效）")
    return 0


def cmd_refresh(_args: argparse.Namespace) -> int:
    """手动刷新订阅 provider。"""
    config = load_clash_config()
    api = ClashAPI(api_base(config))
    provider = find_provider(config)
    print(f"正在刷新订阅 {provider} ...")
    try:
        api.refresh_provider(provider)
    except ClashAPIError as e:
        print(f"刷新失败：{e}")
        return 1
    status = api.provider_status(provider)
    proxies = status.get("proxies", [])
    count = len(proxies) if isinstance(proxies, list) else 0
    print(f"刷新完成，当前 {count} 个节点")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="proxyctl：命令行管理 mihomo 代理")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="查看服务/节点/代理状态")
    sub.add_parser("select", help="测速并选择节点（立即生效）")
    sub.add_parser("refresh", help="手动刷新订阅")
    args = parser.parse_args(argv)
    handlers = {"status": cmd_status, "select": cmd_select,
                "refresh": cmd_refresh}
    try:
        return handlers[args.command](args)
    except ClashAPIError as e:
        print(f"错误：{e}")
        if "无法连接" in str(e):
            print("提示：请先启动 clash 服务：sudo systemctl start clash")
        return 1


if __name__ == "__main__":
    sys.exit(main())
```

Run: `chmod +x ~/tools/proxyctl/proxy.py`

- [ ] **Step 4: 运行确认通过**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_proxy -v 2>&1 | tail -3`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
cd ~/tools/proxyctl && git add proxy.py tests/test_proxy.py
git commit -m "feat: 添加 proxy CLI（status/select/refresh）"
```

---

### Task 4: E2E 真实 API 测试

**Files:**
- Create: `~/tools/proxyctl/tests/test_e2e.py`

**Interfaces:**
- Consumes: Task 1 的 `ClashAPI`、`load_clash_config`、`api_base`、`find_select_group`、`find_provider`
- Produces: 真实 API 全流程验证（select 链路、refresh 链路）

**前置条件：** clash 服务必须运行（`systemctl is-active clash`）。若未运行，先执行 `sudo systemctl start clash`（Bash 执行 sudo 若失败，请用户用 `! sudo systemctl start clash` 启动）。

- [ ] **Step 1: 启动 clash 服务**

Run: `systemctl is-active clash || sudo systemctl start clash && sleep 2 && curl -s -m 3 http://127.0.0.1:9090/version`
Expected: `{"version":"v1.19.13"}` 之类 JSON

- [ ] **Step 2: 写 `tests/test_e2e.py`**

```python
"""E2E 真实 API 全流程测试（需 clash 服务运行）。

select 测试选"当前节点"本身，不改变运行时状态。
"""
import subprocess
import unittest

from clash_api import (ClashAPI, api_base, find_provider, find_select_group,
                       load_clash_config)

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
        cls.provider = find_provider(cls.config)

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
        """真实刷新订阅并确认节点数更新。"""
        self.api.refresh_provider(self.provider)
        status = self.api.provider_status(self.provider)
        self.assertIn("proxies", status)
        self.assertIsInstance(status["proxies"], list)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: 运行 E2E**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_e2e -v`
Expected: 3 个测试 PASS（服务未运行时显示 SKIP 说明）

- [ ] **Step 4: Commit**

```bash
cd ~/tools/proxyctl && git add tests/test_e2e.py
git commit -m "test: 添加真实 API E2E 测试"
```

---

### Task 5: 配置迁移（静态节点 → proxy-providers）

**Files:**
- Create: `~/tools/proxyctl/scripts/migrate_config.py`
- Modify: `~/.config/clash/config.yaml`（一次性迁移，先备份）
- Test: `~/tools/proxyctl/tests/test_migrate.py`

**Interfaces:**
- Consumes: 用户提供的订阅 URL（执行时若用户未提供则提示并暂停）
- Produces: config.yaml 含 `proxy-providers: {airport: {...}}`，CroLAX 组 `proxies: [airport]`

- [ ] **Step 1: 写失败测试 `tests/test_migrate.py`**

```python
"""迁移脚本单元测试（临时配置，不碰真实配置）。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        self.assertEqual(data["proxy-groups"][0]["proxies"], ["airport"])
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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_migrate -v 2>&1 | tail -3`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 `scripts/migrate_config.py`**

```python
#!/usr/bin/env python3
"""一次性迁移：静态节点 → proxy-providers（先备份，幂等）。"""
import shutil
import sys
from pathlib import Path

import yaml


def migrate(config_path: Path, sub_url: str) -> dict:
    """执行迁移，返回新配置 dict；备份写到 <name>.yaml.bak。"""
    with config_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"配置格式错误：{config_path} 顶层不是映射")
    if "proxy-providers" in data:
        return data  # 幂等：已迁移过
    groups = data.get("proxy-groups", [])
    target = next((g for g in groups
                   if isinstance(g, dict) and g.get("type") == "select"), None)
    if target is None:
        raise ValueError("配置中未找到 type: select 的代理组，不执行迁移")
    shutil.copy2(config_path, config_path.with_suffix(".yaml.bak"))
    data.pop("proxies", None)
    data["proxy-providers"] = {
        "airport": {
            "type": "http",
            "url": sub_url,
            "path": "./providers/airport.yaml",
            "interval": 0,
            "health-check": {"enable": False},
        }
    }
    target["proxies"] = ["airport"]
    with config_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    return data


def main() -> None:
    if len(sys.argv) != 2:
        print("用法: python3 scripts/migrate_config.py <订阅URL>")
        sys.exit(1)
    config = Path.home() / ".config/clash/config.yaml"
    try:
        data = migrate(config, sys.argv[1])
    except (ValueError, OSError) as e:
        print(f"迁移失败：{e}")
        sys.exit(1)
    print(f"迁移完成（备份: {config.with_suffix('.yaml.bak')}）")
    print(f"provider: {next(iter(data['proxy-providers']))}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 运行确认通过**

Run: `cd ~/tools/proxyctl && python3 -m unittest tests.test_migrate -v 2>&1 | tail -3`
Expected: `OK`

- [ ] **Step 5: 向用户索取订阅 URL 并执行迁移**

向用户提问（AskUserQuestion）：请提供 Clash 格式订阅 URL（将写入 config.yaml 的 proxy-providers，仅本机使用）。
用户提供后：

Run: `cd ~/tools/proxyctl && python3 scripts/migrate_config.py '<订阅URL>'`
Expected: `迁移完成（备份: /home/liu/.config/clash/config.yaml.bak）`

- [ ] **Step 6: 重启服务并验证 provider 加载**

Run: `sudo systemctl restart clash && sleep 3 && curl -s -m 5 http://127.0.0.1:9090/providers/proxies/airport | head -c 300`
Expected: JSON 含 `"vehicleType": "HTTP"` 与节点列表（首次启动自动拉取订阅）

- [ ] **Step 7: Commit**

```bash
cd ~/tools/proxyctl && git add scripts/migrate_config.py tests/test_migrate.py
git commit -m "feat: 添加配置迁移脚本（静态节点 → proxy-providers）"
```

---

### Task 6: 部署（.zshrc + symlink）+ 全流程验证

**Files:**
- Modify: `~/.zshrc`（备份后：删除 setproxy 别名行，追加 proxy() 函数）
- Create: symlink `~/.local/bin/proxy` → `~/tools/proxyctl/proxy.py`

**Interfaces:**
- Consumes: Task 3 的 proxy.py 全部命令
- Produces: `proxy on/off`（zsh 函数）、`proxy status/select/refresh`（脚本）

- [ ] **Step 1: 备份 .zshrc**

Run: `cp ~/.zshrc ~/.zshrc.bak.$(date +%Y%m%d)`

- [ ] **Step 2: 删除 setproxy 别名行**

Run: `grep -n 'setproxy' ~/.zshrc` 找到行号（当前为 109），用 Edit 工具删除该行。

- [ ] **Step 3: 追加 proxy() 函数到 .zshrc 末尾**

用 Edit 工具在 `~/.zshrc` 末尾追加：

```zsh
# proxyctl：命令行管理 mihomo 代理
proxy() {
  case "$1" in
    on)   export http_proxy=http://127.0.0.1:7890
          export https_proxy=http://127.0.0.1:7890
          export all_proxy=socks5://127.0.0.1:7891
          export no_proxy=localhost,127.0.0.1,::1
          echo "代理已开启" ;;
    off)  unset http_proxy https_proxy all_proxy no_proxy
          echo "代理已关闭" ;;
    *)    command python3 ~/tools/proxyctl/proxy.py "$@" ;;
  esac
}
```

- [ ] **Step 4: 创建 symlink**

Run: `ln -sf ~/tools/proxyctl/proxy.py ~/.local/bin/proxy && ls -l ~/.local/bin/proxy`

- [ ] **Step 5: 验证 on/off（新 zsh 会话）**

Run: `zsh -ic 'proxy on; echo "http_proxy=$http_proxy"; proxy off; echo "http_proxy=[$http_proxy]"'`
Expected: `http_proxy=http://127.0.0.1:7890` 后 `http_proxy=[]`
（若 `zsh -ic` 因 rc 其他内容报错，改在用户新终端手动验证）

- [ ] **Step 6: 验证 status / refresh**

Run: `python3 ~/tools/proxyctl/proxy.py status` 与 `python3 ~/tools/proxyctl/proxy.py refresh`
Expected: status 显示服务/模式/当前节点/环境变量状态；refresh 输出 `刷新完成，当前 N 个节点`

- [ ] **Step 7: 验证 select 交互（人工）**

Run: `python3 ~/tools/proxyctl/proxy.py select`
Expected: 测速进度 → 延时排序列表 → 上下键选择 → `已切换到 X（立即生效）`；再 `proxy status` 确认 now 已变。
（此步骤需用户在真实终端执行，交互体验人工确认。）

- [ ] **Step 8: Commit**

```bash
cd ~/tools/proxyctl && git add -A
git commit -m "chore: 部署 zsh 函数与 symlink（部署说明见 commit 描述）" 2>/dev/null || true
```

（.zshrc 与 symlink 属用户环境，不强制入库；项目内仅保留脚本本身。）

---

### Task 7: 全量回归与收尾

**Files:**
- Modify: `~/tools/proxyctl/CLAUDE.md`（如有必要）

- [ ] **Step 1: 全量测试**

Run: `cd ~/tools/proxyctl && python3 -m unittest discover -s tests -v 2>&1 | tail -5`
Expected: 全部 PASS（含 E2E 3 项；服务未运行则 E2E SKIP）

- [ ] **Step 2: 语法与导入自检**

Run: `cd ~/tools/proxyctl && python3 -m py_compile clash_api.py display.py proxy.py scripts/migrate_config.py && python3 proxy.py --help`
Expected: 无报错；usage 输出正常

- [ ] **Step 3: 更新 CLAUDE.md（如测试命令等约定）**

确认 CLAUDE.md 中测试规范与实际一致（unittest 命令），不一致则修正。

- [ ] **Step 4: 最终 Commit**

```bash
cd ~/tools/proxyctl && git add -A && git commit -m "chore: 收尾（全量回归通过）" 2>/dev/null || true
```

---

## Self-Review 记录

- **Spec 覆盖**：设计文档全部组件均有对应任务（组件 1 配置迁移→Task 5；组件 2 zsh 函数/命令→Task 3/6；组件 3 select 流程→Task 3；组件 4 配置读取/错误处理→Task 1/3；组件 5 结构与测试→Task 1-4、7）。范围外项（不自动更新、不管服务启停、不动 rules、不设 GNOME 代理）在 Global Constraints 与代码中均未实现。
- **占位符扫描**：无 TBD；订阅 URL 是用户输入（Task 5 Step 5 明确向用户索取）。
- **类型一致性**：`ClashAPI.delay` 返回 `int | None` 在 Task 2 排序、Task 3 测速中一致；`interactive_select` 返回节点名 str 与 Task 3 使用一致；`find_select_group`/`find_provider` 签名三处使用一致。
- **环境注意**：mihomo 迁移后节点名保持订阅原名（provider 默认无前缀），CroLAX 组名不变，rules 引用不受影响。
