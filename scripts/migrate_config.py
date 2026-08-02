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
    target.pop("proxies", None)  # 清除已删除静态节点的引用
    target["use"] = ["airport"]  # mihomo 用 use 字段引用 provider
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
