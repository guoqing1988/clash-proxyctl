# proxyctl：命令行 Clash 代理管理工具 — 设计文档

- 日期：2026-07-31
- 状态：已批准（用户确认方案 A，含两项调整：删除 `setproxy` 别名、测速列表按延时排序）

## 背景与目标

用户使用 mihomo (Clash Meta v1.19.13) 作为代理，systemd 服务 `clash.service` 常驻，但命令行体验不佳：

1. 开关代理依赖手写 `setproxy` 别名，只有开启没有关闭
2. 切节点必须进图形界面（配置是 Clash for Windows 生成的静态展开格式）
3. 订阅刷新无依托（配置中无订阅 URL，节点静态写死）

目标：一条 `proxy` 命令完成开关、测速选节点（立即生效）、手动刷新订阅。

## 环境事实（2026-07-31 调研）

| 项 | 值 |
|---|---|
| 内核 | `/usr/local/bin/clash` = Mihomo Meta v1.19.13 |
| 配置目录 | `~/.config/clash/config.yaml`（服务启动参数 `-d`） |
| API | `external-controller: 127.0.0.1:9090`，secret 为空 |
| 代理端口 | mixed 7890 / socks 7891 |
| 代理组 | 唯一 selector 组 `CroLAX`，rules 全部指向它 |
| 节点 | 31 个静态 vmess/vless + 3 个 `(勿选)` 信息节点 |
| 订阅 | 无 proxy-providers，无 URL 记录 |
| shell | zsh，`.zshrc:109` 有 `setproxy` 别名（export 三变量） |
| 依赖 | 无 fzf/dialog/gum；Python 3.13.2 |

## 用户确认的需求决策

1. **订阅**：用户有 Clash 格式订阅 URL → 迁移到 mihomo 原生 proxy-providers，刷新走 API 免重启
2. **开关语义**：只切当前终端环境变量，clash 服务常驻（systemd 管理）
3. **交互实现**：Python 标准库自实现上下键列表（ANSI），零新依赖
4. **生效范围**：仅当前终端（不写 .zshrc 持久化）
5. **调整 1**：删除 `.zshrc` 中的 `setproxy` 别名（被 proxy 函数取代）
6. **调整 2**：select 列表按延时升序排列（可用在前、超时垫底）

## 架构

```
用户终端 (zsh)
  │  proxy on/off           → zsh 函数（export/unset，当前终端生效）
  │  proxy status/select/refresh
  │         │ 委托
  ▼         ▼
~/.local/bin/proxy  →  symlink →  ~/tools/proxyctl/proxy.py（Python 标准库）
  │  RESTful API
  ▼
mihomo 127.0.0.1:9090（external-controller，无 secret）
  │
  ▼
~/.config/clash/config.yaml（含 proxy-providers）
```

## 组件 1：一次性配置迁移

`~/.config/clash/config.yaml`：

```yaml
# 删除 31 个静态 proxies 条目，替换为：
proxy-providers:
  airport:
    type: http
    url: <订阅URL>            # 占位符，用户填写
    path: ./providers/airport.yaml
    interval: 0               # 不自动更新，仅手动刷新
    health-check:
      enable: false           # 测速由 select 手动做

proxy-groups:
  - name: CroLAX
    type: select
    proxies: [airport]        # 引用 provider，节点自动展开
```

- rules 不变，仍指向 CroLAX
- provider 中可能仍含 `(勿选)` 信息节点，由 select 过滤
- 迁移前备份原文件为 `config.yaml.bak`

## 组件 2：zsh 函数与命令接口

`.zshrc` 中删除 `setproxy` 别名（109 行），追加：

```zsh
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

| 命令 | 行为 | 实现 |
|---|---|---|
| `proxy on/off` | 环境变量开关 | zsh 函数 |
| `proxy status` | 服务状态（systemctl is-active）、模式、CroLAX 当前节点、环境变量状态 | Python |
| `proxy select` | 测速 → 上下键选择 → PUT 生效 | Python |
| `proxy refresh` | 刷新订阅 | Python |

## 组件 3：proxy select 流程

1. `GET /proxies` → 取 CroLAX 组节点列表，过滤 `(勿选)` 前缀
2. 并发测速：ThreadPoolExecutor 10 并发，`GET /proxies/{name}/delay?url=<测速URL>&timeout=3000`
3. 进度显示：`[12/31] 测速中...`
4. 渲染列表（按延时升序，可用在前、超时垫底，当前选中节点标 ✓）：
   ```
   ── 可用节点 ──
   >  1  V2-JP01         45 ms  ✓当前
       2  V2-SG03         67 ms
       3  V2-US01(x5)    120 ms
   ── 超时/失败 ──
       4  V2-HK07(x5)    超时
   ```
5. ↑↓ / j/k 移动，回车确认，Ctrl+C 取消
6. `PUT /proxies/CroLAX {"name": 节点}` → 运行时直改立即生效
7. 输出当前新节点

## 组件 4：配置读取与错误处理

- proxy.py 启动时解析 `~/.config/clash/config.yaml`：
  - `external-controller` → API 地址
  - `mixed-port` → 端口（on 函数用）
  - 第一个 `type: select` 组名 → select 目标组（当前为 CroLAX）
  - `proxy-providers` 第一个 key → refresh 目标
- 测速 URL 默认 `https://www.gstatic.com/generate_204`，环境变量 `PROXYCTL_TEST_URL` 覆盖
- 错误处理：
  - API 连接失败 → 提示服务未运行及启动命令（`sudo systemctl start clash`）
  - 订阅刷新失败 → 显示 mihomo 返回的错误正文
  - 全部节点超时 → 提示无可用节点
  - 非零退出码：正常 0、API 失败 1、取消 130

## 组件 5：项目结构与测试

```
~/tools/proxyctl/
├── proxy.py            # 主脚本，argparse 子命令
├── tests/
│   ├── test_config.py      # 配置解析单元测试
│   ├── test_display.py     # 排序/渲染/过滤逻辑单元测试
│   └── test_api_e2e.py     # 真实 API 全流程测试（select 链路、refresh 链路）
├── CLAUDE.md
└── docs/superpowers/specs/
```

- 单元测试 mock HTTP（测试排序/解析纯逻辑）；E2E 连真实 API（真实测试优先，符合用户规范）
- 部署：`ln -s ~/tools/proxyctl/proxy.py ~/.local/bin/proxy`，chmod +x

## 范围外（不做）

- 不自动更新订阅（interval: 0，仅手动）
- 不管理 clash 服务启停（服务常驻，systemd 负责）
- 不修改 rules / 其他配置段
- 不设置 GNOME 系统代理

## 实现偏差记录（2026-07-31 实施后同步）

以下为实现过程中与本文档的差异，均已实施验证：

1. **zsh 函数独立成文件**：`proxy()` 函数定义在 `proxy.zsh`（独立文件），`.zshrc` 仅加一行 `source ~/tools/proxyctl/proxy.zsh`（用户要求，便于版本管理与后续修改）。原"组件 2：函数直接写在 .zshrc"以本记录为准。
2. **provider 引用语法**：代理组引用 provider 使用 `use: [airport]` 而非 `proxies: [airport]`——mihomo 不支持在 `proxies` 列表写 provider 名（启动报 `'airport' not found`，经真实服务验证）。原"组件 1"以本记录为准。
3. **健壮性修复**（任务审阅发现并修复）：
   - 交互列表原地重绘（重绘前光标上移 N-1 行；单节点时跳过）
   - Ctrl+C 覆盖测速阶段（返回 130，不再 traceback）
   - 单独按 Esc 不再阻塞（select 超时轮询）
   - API 畸形响应抛 `ClashAPIError` 而非裸 KeyError/TypeError
   - 节点名 URL 编码 `safe=''`（含 `/` 的节点名不破坏路径段）
   - 进度行清除改用 `\x1b[K`
4. **E2E 任务顺序**：`test_refresh_link` 依赖迁移后配置，`find_provider` 移入该测试内部、无 provider 时 skip（原计划将 Task 4 排在 Task 5 前属顺序缺陷）。
