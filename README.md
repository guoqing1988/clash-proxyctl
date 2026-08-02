# proxyctl

命令行管理 mihomo (Clash) 代理的小工具：开关代理、测速选节点、刷新订阅。

## 功能

| 命令 | 作用 |
|---|---|
| `proxy on` | 开启当前终端代理（http_proxy / https_proxy / all_proxy / no_proxy） |
| `proxy off` | 关闭当前终端代理 |
| `proxy status` | 查看 clash 服务、模式、当前节点、订阅刷新时间、代理状态 |
| `proxy select` | 并发测速全部节点 → 上下键选择 → 回车立即生效 |
| `proxy refresh` | 手动刷新订阅（免重启） |
| `proxy init <订阅URL>` | 生成最小 config.yaml（已存在则拒绝，不覆盖） |

## 安装

### 一键安装（推荐）

```bash
git clone <本项目仓库> ~/tools/proxyctl   # 或复制项目到 ~/tools/proxyctl
bash ~/tools/proxyctl/scripts/install.sh --url <你的订阅URL>
```

脚本完成：安装 mihomo 内核（缺失时自动下载）→ 部署 proxyctl（symlink + .zshrc 一行）→ 安装 systemd 服务（symlink 项目托管）→ 生成最小配置 → 启动并验证。**幂等**：重复执行安全，不覆盖已有配置，.zshrc 不重复追加。

只部署环境、稍后再配订阅：

```bash
bash ~/tools/proxyctl/scripts/install.sh          # 之后执行 proxy init <订阅URL>
```

### 手动安装（分步）

**1. 安装 mihomo 内核**

```bash
# 下载 mihomo (Clash.Meta) Linux amd64 版本（GitHub Release 获取最新版）
# https://github.com/MetaCubeX/mihomo/releases
curl -L -o /tmp/mihomo.gz https://github.com/MetaCubeX/mihomo/releases/download/v1.19.13/mihomo-linux-amd64-v1.19.13.gz
gunzip -f /tmp/mihomo.gz
sudo install -m 755 /tmp/mihomo /usr/local/bin/clash
clash -v   # 验证：Mihomo Meta v1.19.13 linux amd64
```

> 国内网络下载 GitHub 慢时，可用镜像前缀：`https://mirror.ghproxy.com/https://github.com/...`

**2. 创建配置**

用 `proxy init` 自动生成最小配置（推荐，需先完成第 4 步部署 proxyctl；也可先手动创建下方模板，稍后再补）：

```bash
proxy init <你的订阅URL>
```

生成 `~/.config/clash/config.yaml` + `providers/` 目录（已存在时拒绝覆盖）。生成的内容等价于：

```yaml
mixed-port: 7890            # HTTP/SOCKS 混合端口（proxy on 的环境变量指向这里）
socks-port: 7891
allow-lan: false
mode: Rule
log-level: info
external-controller: 127.0.0.1:9090   # RESTful API（proxyctl 依赖，勿删）
proxy-providers:
  airport:
    type: http
    url: <你的订阅URL>
    path: ./providers/airport.yaml
    interval: 0              # 不自动更新，仅手动刷新（proxy refresh）
    health-check:
      enable: false
proxy-groups:
  - name: CroLAX
    type: select
    use: [airport]           # mihomo 用 use 字段引用 provider
rules:
  - MATCH,CroLAX
```

> 若已有静态展开的旧配置（无 `proxy-providers`），用本项目迁移脚本转换（见下）。

**3. 安装 systemd 服务（项目托管）**

本仓库的 `systemd/clash.service` 是唯一维护的服务定义，系统以符号链接引用它：

```bash
sudo ln -sf ~/tools/proxyctl/systemd/clash.service /etc/systemd/system/clash.service
sudo systemctl daemon-reload
sudo systemctl enable --now clash
systemctl is-active clash   # 应为 active
```

以后修改项目内 `systemd/clash.service` 后执行 `sudo systemctl daemon-reload` 即生效。

**4. 部署 proxyctl**

```bash
# 项目文件位于 ~/tools/proxyctl/（本仓库）

# .zshrc 加一行（提供 proxy on/off 函数）
echo 'source ~/tools/proxyctl/proxy.zsh' >> ~/.zshrc

# 建符号链接（提供 proxy status/select/refresh）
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
├── systemd/
│   └── clash.service        # clash systemd 服务（系统以 symlink 引用）
├── tests/                   # unittest 测试（含真实 API E2E）
├── docs/superpowers/        # 设计文档与实施计划
└── CLAUDE.md                # 项目规范
```
