#!/usr/bin/env bash
# proxyctl 一键安装脚本：mihomo 内核 + systemd 服务 + proxyctl 部署
#
# 用法:
#   bash scripts/install.sh                # 只部署环境（配置稍后用 proxy init）
#   bash scripts/install.sh --url <订阅URL>  # 部署环境并生成最小配置
#
# 幂等：重复执行安全，不覆盖已有配置，.zshrc 不重复追加。
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROXYCTL_SOURCE="$PROJECT_DIR/proxy.zsh"
MIMIHO_VERSION="v1.19.13"

# ---- 参数解析 ----
SUB_URL=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --url) SUB_URL="${2:-}"; shift 2 ;;
    *) echo "未知参数: $1（支持 --url <订阅URL>）" >&2; exit 2 ;;
  esac
done

say() { echo "==> $*"; }

# ---- 1. mihomo 内核 ----
if command -v clash >/dev/null 2>&1 && clash -v 2>/dev/null | grep -qi mihomo; then
  say "mihomo 已安装: $(clash -v | head -1)"
else
  ARCH="$(uname -m)"
  case "$ARCH" in
    x86_64|amd64) MIHOMO_ARCH="amd64" ;;
    aarch64|arm64) MIHOMO_ARCH="arm64" ;;
    *) echo "不支持的架构: $ARCH（请手动安装 mihomo）" >&2; exit 1 ;;
  esac
  URL="https://github.com/MetaCubeX/mihomo/releases/download/${MIMIHO_VERSION}/mihomo-linux-${MIHOMO_ARCH}-${MIMIHO_VERSION}.gz"
  say "下载 mihomo $MIMIHO_VERSION（$ARCH）..."
  say "  来源: $URL"
  say "  国内网络慢时可用镜像: https://mirror.ghproxy.com/$URL"
  curl -fL --retry 2 -o /tmp/mihomo.gz "$URL" || { echo "下载失败，请手动安装或使用镜像前缀" >&2; exit 1; }
  gunzip -f /tmp/mihomo.gz
  sudo install -m 755 /tmp/mihomo /usr/local/bin/clash
  rm -f /tmp/mihomo
  say "mihomo 已安装到 /usr/local/bin/clash"
fi

# ---- 2. proxyctl 部署 ----
mkdir -p "$HOME/.local/bin"
ln -sf "$PROJECT_DIR/proxy.py" "$HOME/.local/bin/proxy"
# 幂等检查：匹配任何形式的 source proxy.zsh（~ 或绝对路径），避免重复追加
if grep -qE 'source .*proxy\.zsh' "$HOME/.zshrc" 2>/dev/null; then
  say "~/.zshrc 已包含 proxy.zsh 引用，跳过"
else
  echo "source $PROXYCTL_SOURCE" >> "$HOME/.zshrc"
  say "已向 ~/.zshrc 追加: source $PROXYCTL_SOURCE"
fi

# ---- 3. systemd 服务（项目托管） ----
sudo ln -sf "$PROJECT_DIR/systemd/clash.service" /etc/systemd/system/clash.service
sudo systemctl daemon-reload
sudo systemctl enable clash >/dev/null 2>&1 || true

# ---- 4. 配置生成 ----
if [[ -n "$SUB_URL" ]]; then
  if python3 "$PROJECT_DIR/proxy.py" init "$SUB_URL"; then
    say "配置已生成，启动服务..."
    sudo systemctl start clash || true
  else
    say "跳过配置生成（配置已存在时请用 scripts/migrate_config.py 迁移旧配置）"
  fi
else
  say "未提供 --url，跳过配置生成（稍后执行: proxy init <订阅URL>）"
fi

# ---- 5. 启动并验证 ----
if systemctl is-active clash >/dev/null 2>&1; then
  say "clash 服务运行中"
  curl -sf -m 3 http://127.0.0.1:9090/version && echo
else
  sudo systemctl start clash || true
  sleep 2
  if systemctl is-active clash >/dev/null 2>&1; then
    say "clash 服务已启动"
  else
    echo "警告: clash 服务未能启动，请查看: journalctl -u clash -n 30" >&2
  fi
fi

echo
echo "安装完成。使用方法："
echo "  1. 新终端生效:  source ~/.zshrc"
echo "  2. 开启代理:    proxy on"
echo "  3. 查看状态:    proxy status"
echo "  4. 选节点:      proxy select"
echo "  5. 刷新订阅:    proxy refresh"
