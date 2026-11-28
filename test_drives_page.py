# -*- coding: utf-8 -*-
"""「此电脑」盘符页测试

    python test_drives_page.py

盘符根再往上应该是选盘符的页面（左右两栏都要），而不是停住不动。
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

    root = tempfile.mkdtemp(prefix="qtdrive_")
    drive_root = os.path.splitdrive(os.path.abspath(root))[0] + "\\"

    try:
        win = Explorer()
        win.resize(1180, 720)
        win.show()
        pump(400)
        win.navigate(root)
        pump(500)

        # ---------- 左栏 ----------
        win.navigate(drive_root)
        pump(400)
        check("左栏到达盘符根", os.path.normcase(win.cwd) == os.path.normcase(drive_root),
              win.cwd)
        check("盘符根上 ↑ 按钮可用", win.btn_up.isEnabled())

        win.go_up()
        pump(500)
        check("左栏 ↑ 进入盘符页", win.stack.currentWidget() is win.computer)
        check("左栏路径栏显示此电脑", win.path_edit.text() == "此电脑", win.path_edit.text())
        check("盘符页列出了分区", win.computer.row_count() >= 1,
              f"rows={win.computer.row_count()}")
        check("盘符页 ↑ 已禁用", not win.btn_up.isEnabled())

        # 在盘符页点分区 -> 进入
        win.computer.driveActivated.emit(drive_root)
        pump(500)
        check("盘符页单击分区能进入",
              os.path.normcase(win.cwd) == os.path.normcase(drive_root), win.cwd)
        check("进入后回到文件列表", win.stack.currentWidget() is not win.computer)

        # 后退能回到盘符页（历史里存了哨兵）
        win.go_up()
        pump(400)
        check("再次进入盘符页", win.stack.currentWidget() is win.computer)
        win.go_back()
        pump(500)
        check("后退可回到盘符根",
              os.path.normcase(win.cwd) == os.path.normcase(drive_root)
              and win.stack.currentWidget() is not win.computer, win.cwd)

        # ---------- 右栏（双栏） ----------
        win.set_dual(True)
        pump(500)
        dual = win.dual
        dual.set_path(drive_root)
        pump(400)
        check("右栏到达盘符根", os.path.normcase(dual.cwd) == os.path.normcase(drive_root),
              dual.cwd)
        check("右栏根目录 ↑ 可用", dual.btn_up.isEnabled())

        dual.go_up()
        pump(400)
        check("右栏 ↑ 进入盘符页", dual._at_drives and dual.body.currentWidget() is dual.computer)
        check("右栏路径栏显示此电脑", dual.path_edit.text() == "此电脑", dual.path_edit.text())
        check("右栏盘符页有分区", dual.computer.row_count() >= 1,
              f"rows={dual.computer.row_count()}")
        check("右栏盘符页 ↑ 禁用", not dual.btn_up.isEnabled())

        dual.go_up()
        pump(200)
        check("盘符页再按 ↑ 不动", dual._at_drives)

        dual.computer.driveActivated.emit(drive_root)
        pump(400)
        check("右栏盘符页单击能进入",
              os.path.normcase(dual.cwd) == os.path.normcase(drive_root)
              and not dual._at_drives, dual.cwd)

        # 普通目录仍然逐级向上，不会直接跳盘符页
        deep = os.path.join(root, "a", "b")
        os.makedirs(deep, exist_ok=True)
        dual.set_path(deep)
        pump(300)
        dual.go_up()
        pump(300)
        check("普通目录只退一级",
              os.path.normcase(dual.cwd) == os.path.normcase(os.path.join(root, "a")),
              dual.cwd)
        check("没跳盘符页", not dual._at_drives)

        # 盘符 root 必须规范（曾经多补一个分隔符变成 "C:////////"，
        # 导航能凑合，但 Shell 取不到图标，侧栏盘符全变空白）
        import core as _core
        drives = [d for d in _core.list_drives() if d.kind != "home"]
        bad = [d.root for d in drives if d.root.endswith("\\\\")]
        check("盘符 root 没有重复分隔符", not bad, str(bad))
        check("盘符路径可用", all(os.path.isdir(d.root) for d in drives),
              str([d.root for d in drives if not os.path.isdir(d.root)]))
        no_icon = [d.root for d in drives
                   if _core.drive_system_icon(d.root).pixmap(44, 44).isNull()]
        check("每个盘符都能取到系统图标", not no_icon, str(no_icon))

        win.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
