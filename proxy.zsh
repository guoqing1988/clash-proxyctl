# proxyctl：命令行管理 mihomo 代理（zsh 函数定义）
# 在 .zshrc 中一行引入：source ~/tools/proxyctl/proxy.zsh
# on/off 修改环境变量必须由 shell 函数执行（子进程无法影响父 shell）；
# 其余子命令委托给 proxy.py。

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
