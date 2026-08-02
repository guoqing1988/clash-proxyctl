"""KeyReader 按键识别回归测试（pty 模拟终端发送按键）。

修复回归：sys.stdin.read 的预读缓冲会吞掉方向键剩余字节，
导致 select 误判超时（方向键识别为 other）。
"""
import os
import pty
import select
import sys
import time
import unittest

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHILD = """
import sys
sys.path.insert(0, {proj!r})
from display import KeyReader
with KeyReader() as r:
    sys.stdout.write(r.read())
    sys.stdout.flush()
"""


def press(key_bytes: bytes) -> str:
    """伪终端中运行 KeyReader 读一次按键，返回识别结果。"""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, "-u", "-c",
                                   CHILD.format(proj=PROJECT)])
    try:
        time.sleep(0.4)  # 等子进程进入 cbreak
        os.write(fd, key_bytes)
        time.sleep(0.4)
        r, _, _ = select.select([fd], [], [], 3)
        if not r:
            return "<无输出>"
        return os.read(fd, 64).decode().strip()
    finally:
        os.waitpid(pid, 0)


class TestKeyReader(unittest.TestCase):
    def test_arrow_up(self) -> None:
        self.assertEqual(press(b"\x1b[A"), "up")

    def test_arrow_down(self) -> None:
        self.assertEqual(press(b"\x1b[B"), "down")

    def test_j(self) -> None:
        self.assertEqual(press(b"j"), "down")

    def test_k(self) -> None:
        self.assertEqual(press(b"k"), "up")

    def test_enter(self) -> None:
        self.assertEqual(press(b"\r"), "enter")

    def test_lone_esc(self) -> None:
        self.assertEqual(press(b"\x1b"), "other")


if __name__ == "__main__":
    unittest.main()
