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
from datetime import datetime
from pathlib import Path

from clash_api import (ClashAPI, ClashAPIError, DEFAULT_CONFIG, api_base,
                       find_provider, find_select_group, load_clash_config)
from display import filter_selectable, interactive_select, sort_by_delay

CONFIG_PATH = Path(os.environ.get("PROXYCTL_CONFIG",
                                  str(DEFAULT_CONFIG)))

TEST_URL = os.environ.get("PROXYCTL_TEST_URL",
                          "https://www.gstatic.com/generate_204")
TEST_TIMEOUT_MS = 3000
DELAY_WORKERS = 10


def _gen_config(sub_url: str, config_path: Path = CONFIG_PATH) -> Path:
    """生成最小 config.yaml（已存在则抛 FileExistsError；不覆盖）。"""
    if config_path.exists():
        raise FileExistsError(f"配置已存在：{config_path}（如需迁移旧配置请用 scripts/migrate_config.py）")
    config_path.parent.mkdir(parents=True, exist_ok=True)
    (config_path.parent / "providers").mkdir(exist_ok=True)
    template = f"""mixed-port: 7890
socks-port: 7891
allow-lan: false
mode: Rule
log-level: info
external-controller: 127.0.0.1:9090
proxy-providers:
  airport:
    type: http
    url: {sub_url}
    path: ./providers/airport.yaml
    interval: 0
    health-check:
      enable: false
proxy-groups:
  - name: CroLAX
    type: select
    use:
      - airport
rules:
  - MATCH,CroLAX
"""
    config_path.write_text(template, encoding="utf-8")
    return config_path


def cmd_init(args: argparse.Namespace) -> int:
    """生成最小 config.yaml（需提供订阅 URL）。"""
    try:
        path = _gen_config(args.url)
    except FileExistsError as e:
        print(f"错误：{e}")
        return 1
    print(f"已生成 {path}")
    print("下一步：安装 systemd 服务并启动，然后 proxy refresh 拉取订阅")
    return 0


def _relative_time(iso_str: str | None) -> str:
    """ISO 8601 时间 → 相对时间（刚刚 / N 分钟前 / N 小时前 / N 天前）。"""
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
    except ValueError:
        return "-"
    now = datetime.now(tz=dt.tzinfo) if dt.tzinfo else datetime.now()
    seconds = int((now - dt).total_seconds())
    if seconds < 60:
        return "刚刚"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} 分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} 小时前"
    days = hours // 24
    if days < 30:
        return f"{days} 天前"
    return dt.strftime("%Y-%m-%d")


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
    refresh_s = "-"
    try:
        provider = find_provider(config)
        pstatus = api.provider_status(provider)
        refresh_s = _relative_time(str(pstatus.get("updatedAt", "")))
    except ClashAPIError:
        pass
    env_state = "已开启" if os.environ.get("http_proxy") else "未开启"
    print(f"clash 服务: {service}")
    print(f"模式: {mode}")
    print(f"当前节点（{group}）: {now}")
    print(f"订阅刷新: {refresh_s}")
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
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=DELAY_WORKERS) as ex:
            futures = {ex.submit(api.delay, n, TEST_URL, TEST_TIMEOUT_MS): n
                       for n in nodes}
            for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                name = futures[fut]
                rows.append((name, fut.result()))
                print(f"\r进度 [{i}/{len(nodes)}] {name}", end="", flush=True)
    except KeyboardInterrupt:
        print("\n已取消")
        return 130
    print("\r\x1b[K", end="")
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
    p_init = sub.add_parser("init", help="生成最小 config.yaml")
    p_init.add_argument("url", help="Clash 格式订阅 URL")
    args = parser.parse_args(argv)
    handlers = {"status": cmd_status, "select": cmd_select,
                "refresh": cmd_refresh, "init": cmd_init}
    try:
        return handlers[args.command](args)
    except ClashAPIError as e:
        print(f"错误：{e}")
        if "无法连接" in str(e):
            print("提示：请先启动 clash 服务：sudo systemctl start clash")
        return 1


if __name__ == "__main__":
    sys.exit(main())
