# proxyctl

命令行管理 mihomo (Clash) 代理的小工具：开关代理、测速选节点、刷新订阅。

## 功能

| 命令 | 作用 |
|---|---|
| `proxy on` | 开启当前终端代理（http_proxy / https_proxy / all_proxy / no_proxy） |
| `proxy off` | 关闭当前终端代理 |
| `proxy status` | 查看 clash 服务、模式、当前节点、代理环境变量状态 |
| `proxy select` | 并发测速全部节点 → 上下键选择 → 回车立即生效 |
| `proxy refresh` | 手动刷新订阅（免重启） |

## 部署

前置条件：mihomo (clash) 以 systemd 服务常驻运行，配置已含 `proxy-providers`（迁移方法见下）。

```bash
# 1. 项目文件位于 ~/tools/proxyctl/（本仓库）

# 2. .zshrc 加一行（提供 proxy on/off 函数）
echo 'source ~/tools/proxyctl/proxy.zsh' >> ~/.zshrc

# 3. 建符号链接（提供 proxy status/select/refresh）
ln -sf ~/tools/proxyctl/proxy.py ~/.local/bin/proxy
```

> 为什么 on/off 是 zsh 函数而不是脚本：环境变量只能影响当前 shell，脚本是子进程无法修改父 shell 环境。其余子命令委托给 `proxy.py`，通过 mihomo RESTful API 操作。

### 一次性配置迁移（静态节点 → proxy-providers）

若 config.yaml 是静态展开的节点（无 `proxy-providers`），先迁移：

```bash
python3 ~/tools/proxyctl/scripts/migrate_config.py <订阅URL>
sudo systemctl restart clash
```

- 自动备份原配置为 `config.yaml.bak`，幂等可重复执行
- 迁移后刷新订阅走 API，秒级生效、不再断流

## 使用示例

```bash
$ proxy on
代理已开启
$ proxy status
clash 服务: 运行中
模式: Rule
当前节点（CroLAX）: V2-US01
订阅刷新: 3 分钟前
环境变量代理: 已开启
$ proxy select        # 并发测速 → 按延时排序 → 上下键选择 → 回车
已切换到 V2-SG03（立即生效）
$ proxy refresh
刷新完成，当前 22 个节点
$ proxy off
代理已关闭
```

`proxy select` 列表按延时升序排列（可用节点在前、超时垫底），过滤 `(勿选)` 信息节点，当前节点标 `✓`；↑↓ / jk 移动，回车确认，Ctrl+C 取消。

## 架构

```
proxy on/off            → zsh 函数（proxy.zsh）: 环境变量切换
proxy status/select/refresh → proxy.py: mihomo RESTful API（127.0.0.1:9090）
```

- 配置读取：API 地址、端口、select 组名、provider 名自动从 `~/.config/clash/config.yaml` 解析（PyYAML）
- 测速：10 线程并发 `GET /proxies/:name/delay`，超时 3s，失败/超时显示"超时"并垫底
- 切节点：`PUT /proxies/<组>`，运行时直改、立即生效
- 刷新订阅：`PUT /providers/proxies/<provider>`，免重启
- 交互界面用 ANSI 转义序列自实现，零第三方依赖

## 测试

```bash
python3 -m unittest discover -s tests -v
```

33 项测试，含 3 项真实 API E2E（需 clash 服务运行）：`test_version` / `test_select_link`（测速→切换链路）/ `test_refresh_link`（订阅刷新链路）。

## 目录结构

```
proxyctl/
├── proxy.py                 # CLI 主脚本（status/select/refresh）
├── proxy.zsh                # zsh 函数（on/off 环境变量切换）
├── clash_api.py             # mihomo RESTful API 客户端 + 配置加载
├── display.py               # 排序/过滤/渲染/交互选择
├── scripts/
│   └── migrate_config.py    # 一次性迁移：静态节点 → proxy-providers
├── tests/                   # unittest 测试（含真实 API E2E）
├── docs/superpowers/        # 设计文档与实施计划
└── CLAUDE.md                # 项目规范
```
