# proxyctl 项目规范

命令行管理 mihomo (Clash) 代理的小工具：开关代理、测速选节点、刷新订阅、初始化配置。

## 技术约束

- Python 3.12+，Python 标准库 + 系统已安装的 PyYAML（仅用于 config.yaml 解析），禁止引入其他新依赖
- 交互界面用 ANSI 转义序列自实现，不依赖 fzf 等外部工具

## 目录结构

```
proxyctl/
├── proxy.py          # CLI 主脚本（status/select/refresh/init）
├── proxy.zsh         # zsh 函数（on/off 环境变量切换，.zshrc source 一行引入）
├── clash_api.py      # mihomo RESTful API 客户端 + 配置加载
├── display.py        # 排序/过滤/渲染/交互选择（KeyReader 按键读取）
├── scripts/
│   ├── migrate_config.py   # 一次性迁移：静态节点 → proxy-providers
│   └── install.sh          # 一键安装（mihomo + systemd + proxyctl，幂等）
├── systemd/
│   └── clash.service # clash systemd 服务（系统以 symlink 引用本项目文件）
├── tests/            # unittest 测试（真实 API 测试优先 + pty 按键回归）
├── README.md         # 安装/使用/架构说明（含 clash 安装过程）
├── CLAUDE.md
└── docs/
    └── superpowers/specs/   # 设计文档
```

## 设计要点

- **API 唯一数据源**：所有操作走 mihomo RESTful API（127.0.0.1:9090，从 config.yaml 读取）；proxy.py 只读配置，从不写用户配置
- **环境变量切换必须用 zsh 函数**：Python 无法修改父 shell 环境变量，`proxy on/off` 由 `proxy.zsh` 的函数处理，其余子命令委托给 proxy.py
- **`proxy init <URL>` 生成最小配置**：`_gen_config` 写模板到 `CONFIG_PATH`（默认 `~/.config/clash/config.yaml`，可用环境变量 `PROXYCTL_CONFIG` 覆盖用于测试）；已存在时抛 `FileExistsError` 拒绝覆盖
- **mihomo 语法**：代理组引用 provider 用 `use: [provider名]` 字段（不是 `proxies:` 列表）
- 测速列表按延时升序排列：可用节点在前（低延时优先），超时/失败垫底；过滤 `(勿选)` 开头的信息节点
- **KeyReader 按键读取**：必须用 `os.read(fd, 1)` 直读底层 fd——`sys.stdin` 的预读缓冲会吞掉方向键转义序列剩余字节（回归测试 tests/test_keys.py 钉住）
- 只做被要求的事：不擅自改 rules、不动其他配置

## 测试规范

- 真实测试优先：连真实 mihomo API 全流程测试（select 链路、refresh 链路、E2E 需要 clash 服务运行）
- 单元测试覆盖：配置解析、列表排序/渲染逻辑、相对时间、init 生成、输出格式化
- pty 按键回归测试（tests/test_keys.py）：方向键/jk/回车/Esc 识别，跑 `python3 -m unittest discover -s tests -v`

## Git 规范

- Commit 格式：`<type>: <描述>`（feat / fix / refactor / docs / test / chore）
- 分支命名：`<type>/<简短描述>`
