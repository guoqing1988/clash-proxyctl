"""display 排序/过滤/渲染单元测试。"""
import unittest

from display import (filter_selectable, format_rows, sort_by_delay)


class TestFilter(unittest.TestCase):
    def test_filter_skip_nodes(self) -> None:
        nodes = ["V2-JP01", "(勿选)流量：8.432 G/100 G", "V2-SG03", "(勿选)有效期至2027-09-07"]
        self.assertEqual(filter_selectable(nodes), ["V2-JP01", "V2-SG03"])


class TestSort(unittest.TestCase):
    def test_sort_available_first_ascending(self) -> None:
        rows = [("A", None), ("B", 120), ("C", 45), ("D", 67)]
        self.assertEqual(sort_by_delay(rows), [("C", 45), ("D", 67), ("B", 120), ("A", None)])

    def test_sort_empty(self) -> None:
        self.assertEqual(sort_by_delay([]), [])


class TestFormat(unittest.TestCase):
    def test_format_rows_marks_current(self) -> None:
        rows = [("V2-JP01", 45), ("V2-SG03", None)]
        out = format_rows(rows, selected=0, current="V2-JP01")
        self.assertIn("✓当前", out)
        self.assertIn("45 ms", out)
        self.assertIn("超时", out)

    def test_format_rows_selected_highlight(self) -> None:
        out = format_rows([("V2-JP01", 45)], selected=0)
        self.assertIn("\x1b[7m", out)  # 反白高亮


if __name__ == "__main__":
    unittest.main()
