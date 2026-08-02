"""列表排序、渲染与终端交互（ANSI 转义，仅标准库）。"""
import os
import select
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
        """返回按键动作：up / down / enter / other。

        用 os.read 直读底层 fd：sys.stdin 的预读缓冲会吞掉方向键
        剩余字节，使 select 误判超时（方向键识别为 other）。
        """
        ch = os.read(self.fd, 1).decode()
        if ch == "\x1b":
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if not r:
                return "other"
            ch2 = os.read(self.fd, 1).decode()
            if ch2 != "[":
                return "other"
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if not r:
                return "other"
            ch3 = os.read(self.fd, 1).decode()
            if ch3 == "A":
                return "up"
            if ch3 == "B":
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
        first = True
        while True:
            if not first and len(ordered) > 1:
                print(f"\x1b[{len(ordered) - 1}A", end="")
            print(format_rows(ordered, idx, current), end="", flush=True)
            first = False
            action = reader.read()
            if action == "up":
                idx = (idx - 1) % len(ordered)
            elif action == "down":
                idx = (idx + 1) % len(ordered)
            elif action == "enter":
                return ordered[idx][0]
