# -*- coding: utf-8 -*-
"""级联视图列宽分配测试

    python test_cascade_width.py

规则：空间不够时**从最左边开始压**，右边（当前正在看的那一级）保持自然宽度；
点击某一列后它成为活动列，宽度恢复。以前是让最后一列被裁掉，文件名看不全。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from main_window import Explorer  # noqa: E402

FAILED: list[str] = []

LONG = "很长的文件夹名字用来把列撑宽一些" * 3      # 足够长，列宽会顶到上限


def check(name: str, ok: bool, extra: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {extra}")
    if not ok:
        FAILED.append(name)


def pump(ms: int = 200) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    app = QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 9))

    root = tempfile.mkdtemp(prefix="qtcasc_")
    try:
        # 三层目录，每层都有长名字，保证自然宽度够大
        d1 = os.path.join(root, f"{LONG}一")
        d2 = os.path.join(d1, f"{LONG}二")
        os.makedirs(d2)
        with open(os.path.join(root, "第一列里的文件.bin"), "w", encoding="utf-8") as f:
            f.write("x")
        for i in range(3):
            with open(os.path.join(d1, f"{LONG}文件{i}.mp4"), "w", encoding="utf-8") as f:
                f.write("x")
            with open(os.path.join(d2, f"{LONG}深层{i}.mp4"), "w", encoding="utf-8") as f:
                f.write("x")

        win = Explorer()
        win.setMinimumSize(700, 560)     # 放开最小宽度，模拟窄窗口
        win.resize(1000, 700)
        win.show()
        pump(500)
        win.navigate(root)
        pump(500)
        win.set_view(win.VIEW_CASCADE)
        pump(600)

        cas = win.cascade
        check("级联初始只有一列", len(cas._cols) == 1, str(len(cas._cols)))

        # 展开两层，凑三列
        cas._expand(0, d1)
        pump(400)
        cas._expand(1, d2)
        pump(500)
        check("展开成三列", len(cas._cols) == 3, str(len(cas._cols)))

        avail = cas._scroll.viewport().width()
        widths = [b.width() for b in cas._boxes]
        naturals = [int(b.property("natural_w")) for b in cas._boxes]
        print(f"   viewport={avail} widths={widths} naturals={naturals}")

        # 前面都压到下限后仍不够时允许横向滚动，但绝不能切掉活动列
        check("总宽最多只超出活动列的自然宽度",
              sum(widths) - avail <= naturals[-1] - cas.COL_MIN + 4,
              f"sum={sum(widths)} avail={avail}")
        check("最后一列没被压（保持自然宽度）", widths[-1] == naturals[-1],
              f"{widths[-1]} vs {naturals[-1]}")
        check("压缩的是前面的列", widths[0] < naturals[0] or widths[1] < naturals[1],
              f"{widths} vs {naturals}")
        check("被压的列不小于下限", all(w >= cas.COL_MIN for w in widths), str(widths))

        # 点击第一列里的文件 -> 该列成为活动列，宽度恢复
        col0 = cas._cols[0]
        target_row = None
        for r in range(col0.count()):
            it = col0.item(r)
            if it.data(Qt.ItemDataRole.UserRole + 1) is False:   # 文件
                target_row = r
                break
        check("第一列里有文件可点", target_row is not None)
        if target_row is not None:
            cas._on_click(col0, col0.item(target_row))
            pump(500)
            widths2 = [b.width() for b in cas._boxes]
            print(f"   点击第一列后 widths={widths2}")
            check("点击后第一列宽度恢复", widths2[0] == naturals[0],
                  f"{widths2[0]} vs {naturals[0]}")
            check("活动列不被切掉", widths2[0] == naturals[0], f"{widths2[0]}")

        # 打开预览把级联挤窄：滚动条应自动到最右，最后一列完整可见
        win.resize(1000, 700)
        pump(500)
        win.preview_enabled = False
        win.toggle_preview()          # 打开预览
        pump(900)
        bar = cas._scroll.horizontalScrollBar()
        view_w = cas._scroll.viewport().width()
        last = cas._boxes[-1]
        right_edge = last.mapTo(cas._scroll.viewport(),
                                QPoint(last.width(), 0)).x()
        print(f"   预览打开后 viewport={view_w} 滚动={bar.value()}/{bar.maximum()} "
              f"最后一列右边界={right_edge}")
        check("滚动条自动移到最右", bar.value() == bar.maximum(),
              f"{bar.value()}/{bar.maximum()}")
        check("最后一列完整露出（右边界不超出视口）",
              right_edge <= view_w + 2, f"{right_edge} vs {view_w}")
        if win.preview_enabled:
            win.toggle_preview()
            pump(400)

        # 窗口变宽 -> 所有列回到自然宽度
        win.resize(2100, 800)
        pump(700)
        widths3 = [b.width() for b in cas._boxes]
        naturals3 = [int(b.property("natural_w")) for b in cas._boxes]
        print(f"   放宽后 widths={widths3} naturals={naturals3}")
        check("窗口够宽时全部用自然宽度", widths3 == naturals3,
              f"{widths3} vs {naturals3}")

        win.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
