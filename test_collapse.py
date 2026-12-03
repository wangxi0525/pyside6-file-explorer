# -*- coding: utf-8 -*-
"""列表折叠小三角测试

    python test_collapse.py

覆盖：三角按钮存在且贴在列表/预览交界、点击收起列表、再点恢复、
收起后导航不会把列表挤回来、双栏打开时三角自动隐藏。
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

FAILED: list[str] = []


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
    from main_window import Explorer  # noqa: E402

    tmp = tempfile.mkdtemp(prefix="qtcollapse_")
    for i in range(8):
        with open(os.path.join(tmp, f"{i:02d}.示例文件示例文件示例文件.flv"), "w") as f:
            f.write("x")

    win = Explorer()
    win.resize(1200, 760)
    win.show()
    pump(700)
    win.navigate(tmp)
    pump(500)

    btn = win.collapse_btn
    sizes = win.splitter.sizes()
    check("小三角存在且可见", btn.isVisible())
    check("三角贴在列表/预览交界",
          abs(btn.geometry().center().x() - (sizes[0] + sizes[1])) <= 12,
          f"btn_x={btn.geometry().center().x()} edge={sizes[0] + sizes[1]}")
    check("三角在竖直方向居中",
          abs(btn.geometry().center().y() - win.centralWidget().height() // 2) <= 20,
          f"y={btn.geometry().center().y()}")

    # 收起
    btn.click()
    pump(400)
    check("点击后列表收起", not win.stack.isVisible())
    check("收起后列表宽度为 0", win.splitter.sizes()[1] == 0, str(win.splitter.sizes()))
    check("收起后侧栏宽度不变", abs(win.splitter.sizes()[0] - sizes[0]) <= 8,
          f"{sizes[0]} -> {win.splitter.sizes()[0]}")
    check("收起后三角方向变为展开", btn._collapsed)

    # 收起状态下导航：列表不该被挤回来
    win.navigate(os.path.dirname(tmp))
    pump(400)
    check("收起状态下导航仍保持收起", not win.stack.isVisible())

    # 展开
    btn.click()
    pump(500)
    check("再次点击恢复列表", win.stack.isVisible())
    check("恢复后宽度接近收起前",
          abs(win.splitter.sizes()[1] - sizes[1]) <= 40,
          f"{sizes[1]} -> {win.splitter.sizes()[1]}")
    check("恢复后三角方向变回收起", not btn._collapsed)

    # 双栏打开时三角应该躲起来（空间给双栏）
    win.set_dual(True)
    pump(600)
    check("开双栏后三角隐藏", not btn.isVisible())
    win.set_dual(False)
    pump(600)
    check("关双栏后三角回来", btn.isVisible())

    # ---------- 级联：预览视频时把前面几级收成小三角 ----------
    sub = os.path.join(tmp, "一级")
    sub2 = os.path.join(sub, "二级")
    os.makedirs(sub2, exist_ok=True)
    mp4 = os.path.join(sub2, "演示.mp4")
    with open(mp4, "w") as f:
        f.write("fake")

    win.set_view(win.VIEW_CASCADE)
    pump(600)
    c = win.cascade
    c._expand(0, sub)
    pump(300)
    c._expand(1, sub2)
    pump(400)
    check("级联展开出 3 列", len(c._boxes) == 3, str(len(c._boxes)))
    check("展开状态下三角也在（朝左，可收起）",
          not c._parents_hidden and c._edge.isVisible()
          and not c._edge._collapsed)

    win._on_cascade_selection(mp4)      # 相当于在最后一级选中视频
    pump(1200)
    check("选中视频不会自动收起前面几级",
          not c._parents_hidden and all(b.isVisible() for b in c._boxes))

    c._edge.click()                     # 只有点三角才收起
    pump(700)
    check("点三角才收起前面几级", c._parents_hidden)
    check("只剩最后一级可见",
          c._boxes[-1].isVisible()
          and not any(b.isVisible() for b in c._boxes[:-1]))
    check("左侧出现小三角", c._edge.isVisible())
    check("小三角朝右（表示可展开）", c._edge._collapsed)
    check("收起态三角也贴在预览左边（不跳到最左）",
          c._edge.x() > 10, str(c._edge.x()))

    c._edge.click()
    pump(600)
    check("点三角后前面几级恢复",
          not c._parents_hidden and all(b.isVisible() for b in c._boxes))
    check("恢复后三角仍可点（朝左可再收起）",
          c._edge.isVisible() and not c._edge._collapsed)
    # 展开后要"所有级都露出来"：必要时压缩预览，而不是让列横向滚动
    xs = [b.x() for b in c._boxes]
    check("各列位置不重叠", all(b2 > b1 for b1, b2 in zip(xs, xs[1:])), str(xs))
    inner = c._scroll.widget()
    vp = c._scroll.viewport().width()
    check("展开后所有级都在视野内（不需要横向滚动）",
          inner.width() <= vp + 2, f"inner={inner.width()} vp={vp}")
    check("展开时预览只是被压缩、没有关掉", win.preview_enabled)

    win.set_view(win.VIEW_DETAIL)
    pump(500)
    check("切走视图后仍保持展开", not c._parents_hidden)

    win.close()
    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
