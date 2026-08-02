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
        except json.JSONDecodeError as e:
            raise ClashAPIError(f"API 响应解析失败（{path}）：{e}") from e

    def version(self) -> str:
        resp = self._request("GET", "/version")
        if not isinstance(resp, dict) or "version" not in resp:
            raise ClashAPIError("API 响应缺少字段：version")
        return str(resp["version"])

    def get_config(self) -> dict[str, object]:
        """GET /configs：mode、端口等运行时配置。"""
        resp = self._request("GET", "/configs")
        return dict(resp)  # type: ignore[arg-type]

    def get_proxies(self) -> dict[str, dict[str, object]]:
        """GET /proxies：全部代理（组与节点）。"""
        resp = self._request("GET", "/proxies")
        if not isinstance(resp, dict) or "proxies" not in resp:
            raise ClashAPIError("API 响应缺少字段：proxies")
        proxies = resp["proxies"]
        return {k: dict(v) for k, v in proxies.items()}  # type: ignore[union-attr]

    def delay(self, name: str, url: str, timeout_ms: int = 3000) -> int | None:
        """测速节点，返回毫秒延时；失败/超时返回 None。"""
        query = urllib.parse.urlencode({"url": url, "timeout": str(timeout_ms)})
        path = f"/proxies/{urllib.parse.quote(name, safe='')}/delay?{query}"
        try:
            resp = self._request("GET", path, timeout=timeout_ms / 1000 + 2)
        except ClashAPIError:
            return None
        if isinstance(resp, dict) and "delay" in resp:
            return int(resp["delay"])
        return None

    def select(self, group: str, name: str) -> None:
        """为 select 组选择节点，运行时直改，立即生效。"""
        self._request("PUT", f"/proxies/{urllib.parse.quote(group, safe='')}", {"name": name})

    def refresh_provider(self, name: str) -> None:
        """手动刷新订阅 provider（拉取最新订阅）。"""
        self._request("PUT", f"/providers/proxies/{urllib.parse.quote(name, safe='')}",
                      timeout=120)

    def provider_status(self, name: str) -> dict[str, object]:
        """GET provider 状态（节点数、更新时间）。"""
        resp = self._request("GET", f"/providers/proxies/{urllib.parse.quote(name, safe='')}")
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
