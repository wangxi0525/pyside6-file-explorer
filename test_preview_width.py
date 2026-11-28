# -*- coding: utf-8 -*-
"""预览窗格宽度约束测试

    python test_preview_width.py

规则：自适应宽度 220~520px，并且**不超过窗口宽度的 1/3**；
窗口变窄时自动收紧；用户手动拖过分隔条后不再干预。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from main_window import Explorer  # noqa: E402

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

    tmp = tempfile.mkdtemp(prefix="qtpv_")
    try:
        # 超长文件名，逼出自适应宽度的上界
        for i in range(3):
            name = (f"{i}-" + "超长文件名用来把预览窗格撑宽" * 5 + ".txt")[:180]
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write("x")

        win = Explorer()
        win.resize(1180, 720)
        win.show()
        pump(500)

        win.navigate(tmp)
        pump(600)
        win._fit_preview_width()
        pump(250)

        sizes = win.splitter.sizes()
        cap1180 = win.width() // 3
        check("1180 宽下不超过 1/3", sizes[2] <= cap1180 + 8,
              f"preview={sizes[2]} cap={cap1180} sizes={sizes}")
        check("不窄于最小宽度", sizes[2] >= win.PREVIEW_MIN_W - 8, f"preview={sizes[2]}")
        check("文件列表仍有足够空间", sizes[1] >= 200, f"content={sizes[1]}")

        # 窗口缩小 -> 预览按 1/3 自动收紧
        win.resize(760, 620)
        pump(500)
        sizes = win.splitter.sizes()
        cap760 = win.width() // 3
        check("缩窗后自动收紧到 1/3", sizes[2] <= cap760 + 8,
              f"preview={sizes[2]} cap={cap760} sizes={sizes}")

        # 关掉再打开预览，仍然守着 1/3
        win.toggle_preview()
        pump(300)
        win.toggle_preview()
        pump(500)
        sizes = win.splitter.sizes()
        cap = win.width() // 3
        check("重新打开预览不超过 1/3", sizes[2] <= cap + 8,
              f"preview={sizes[2]} cap={cap}")

        # 手动拖过之后，程序不再改宽度
        win._preview_manual = True
        before = win.splitter.sizes()[2]
        win.resize(560, 560)
        pump(400)
        after = win.splitter.sizes()[2]
        check("手动模式不被强制压缩", abs(after - before) <= 8,
              f"before={before} after={after}")

        # ---------- 媒体 / 文本预览：自动占满 ----------
        win._preview_manual = False
        win.resize(1180, 720)
        pump(500)

        txt = os.path.join(tmp, "readme.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write("文本预览内容\n第二行\n")
        img = os.path.join(tmp, "pic.png")
        with open(img, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

        win.preview.path = None
        win._dispatch_preview(txt)
        pump(400)
        sizes = win.splitter.sizes()
        width_now = win.width()
        check("文本预览自动占满", sizes[2] >= int(width_now * 0.40),
              f"preview={sizes[2]} win={width_now} sizes={sizes}")
        check("文件列表仍留够宽度", sizes[1] >= 370, f"content={sizes[1]}")

        audio = os.path.join(tmp, "sample.mp3")
        with open(audio, "wb") as f:
            f.write(b"ID3" + b"\x00" * 64)
        win.preview.path = None
        win._dispatch_preview(audio)
        pump(400)
        sizes = win.splitter.sizes()
        check("音频预览也占满", sizes[2] >= int(win.width() * 0.40),
              f"preview={sizes[2]} sizes={sizes}")

        # 换成图片：回到 1/3 以内的窄窗格
        win.preview.path = None
        win._dispatch_preview(img)
        pump(400)
        sizes = win.splitter.sizes()
        check("图片预览回落到 1/3 以内",
              sizes[2] <= win.width() // 3 + 8, f"preview={sizes[2]} sizes={sizes}")

        # 窗口变大 / 变小，宽预览要跟着变
        win.preview.path = None
        win._dispatch_preview(audio)
        pump(400)
        base_w = win.splitter.sizes()[2]
        win.resize(1500, 760)
        pump(700)
        big_w = win.splitter.sizes()[2]
        check("窗口放大后预览跟着变宽", big_w > base_w + 20,
              f"{base_w} -> {big_w}")
        win.resize(1000, 700)
        pump(700)
        small_w = win.splitter.sizes()[2]
        check("窗口缩小后预览跟着变窄", small_w < big_w - 20,
              f"{big_w} -> {small_w}")
        win.resize(1240, 720)
        pump(600)

        # 连续点同类型文件：宽度一点都不该再动（曾经的毛病是每点一次挪一下）
        win.preview.path = None
        win._dispatch_preview(txt)
        pump(350)
        wide_w = win.splitter.sizes()[2]
        for _ in range(3):
            win.preview.path = None
            win._dispatch_preview(audio)
            pump(250)
            win.preview.path = None
            win._dispatch_preview(txt)
            pump(250)
        check("连续点文件不再重排宽度", win.splitter.sizes()[2] == wide_w,
              f"{wide_w} -> {win.splitter.sizes()[2]}")

        # 宽预览状态下改变窗口大小，也不该被 1/3 规则收回去
        win._dispatch_preview(txt)
        pump(300)
        before_wide = win.splitter.sizes()[2]
        win.resize(1100, 700)
        pump(500)
        check("宽预览不被 1/3 规则回收",
              win.splitter.sizes()[2] >= int(before_wide * 0.6),
              f"before={before_wide} after={win.splitter.sizes()[2]}")

        # 手动拖过分隔条后：换文件一律不动
        win._preview_manual = True
        manual_w = win.splitter.sizes()[2]
        win._dispatch_preview(os.path.join(tmp, "sample.mp3"))
        pump(300)
        check("手动调整后音频不重排", abs(win.splitter.sizes()[2] - manual_w) <= 8,
              f"{manual_w} -> {win.splitter.sizes()[2]}")
        win._dispatch_preview(img)
        pump(300)
        check("手动调整后图片也不重排", abs(win.splitter.sizes()[2] - manual_w) <= 8,
              f"{manual_w} -> {win.splitter.sizes()[2]}")

        # ---------- 级联模式：同样的宽度策略 ----------
        win._preview_manual = False
        win.set_view(win.VIEW_CASCADE)
        pump(600)
        check("进级联默认收起预览", not win.preview_enabled,
              f"enabled={win.preview_enabled}")

        # 级联里选中音频：应自动打开预览并且是宽窗格
        win.preview.path = None
        win.cascade.selection_changed.emit(audio)
        pump(600)
        check("级联选中音频自动打开预览",
              win.preview_enabled and win.preview.isVisible())
        sizes = win.splitter.sizes()
        check("级联里同样是宽预览", sizes[2] >= int(win.width() * 0.40),
              f"preview={sizes[2]} win={win.width()} sizes={sizes}")

        # 级联里换成文本：保持宽
        win.preview.path = None
        win.cascade.selection_changed.emit(txt)
        pump(500)
        check("级联里文本也占满", win.splitter.sizes()[2] >= int(win.width() * 0.40),
              f"preview={win.splitter.sizes()[2]}")

        # 级联里手动拖过后，再选下一个文件不重排
        win._preview_manual = True
        manual = win.splitter.sizes()[2]
        win.cascade.selection_changed.emit(audio)
        pump(400)
        check("级联里手动调整后不重排",
              abs(win.splitter.sizes()[2] - manual) <= 8,
              f"{manual} -> {win.splitter.sizes()[2]}")

        win.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
