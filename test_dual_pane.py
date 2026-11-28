# -*- coding: utf-8 -*-
"""双栏模式测试

    python test_dual_pane.py

覆盖：开关双栏、预览让位与恢复、右栏独立浏览（返回/上级）、
两栏互拷（复制/移动）、拖放搬运、预览宽度 1/3 规则在四栏下仍成立。
全部写操作都在临时目录内完成。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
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


def wait_until(predicate, timeout_ms: int = 8000) -> bool:
    waited = 0
    while waited < timeout_ms:
        if predicate():
            return True
        pump(100)
        waited += 100
    return predicate()


def main() -> int:
    app = QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 9))

    root = tempfile.mkdtemp(prefix="qtdual_")
    src = os.path.join(root, "src")
    dst = os.path.join(root, "dst")
    os.makedirs(src)
    os.makedirs(os.path.join(src, "sub"))
    os.makedirs(dst)
    for i in range(3):
        with open(os.path.join(src, f"文件{i}.txt"), "w", encoding="utf-8") as f:
            f.write("x" * (i + 1) * 100)

    try:
        win = Explorer()
        win.resize(1180, 720)
        win.show()
        pump(500)
        win.navigate(src)
        pump(500)

        dual = win.dual
        check("默认不显示右栏", not dual.isVisible())

        # 1. 开启双栏
        win.toggle_dual()
        pump(400)
        check("开启后右栏可见", dual.isVisible())
        check("预览让位", not win.preview.isVisible() and not win.preview_enabled)
        sizes = win.splitter.sizes()
        check("四栏布局且右栏有宽度", len(sizes) == 4 and sizes[3] > 200, f"sizes={sizes}")
        check("两栏不同目录（自动避开同级）",
              os.path.normcase(dual.cwd) != os.path.normcase(win.cwd),
              f"left={win.cwd} right={dual.cwd}")
        check("工具栏按钮高亮", win.btn_dual.isChecked())

        # 2. 右栏独立浏览
        dual.set_path(src)
        pump(300)
        rows = dual.table.rowCount()
        check("右栏列出条目", rows == 4, f"rows={rows}（3 文件 + 1 文件夹）")
        dual.go_up()
        pump(300)
        check("右栏能回上一级", os.path.normcase(dual.cwd) == os.path.normcase(root),
              dual.cwd)

        # 3. 选中 + 复制到左栏
        dual.set_path(dst)
        pump(300)
        with open(os.path.join(src, "复制我.txt"), "w", encoding="utf-8") as f:
            f.write("copy me")
        win._start_transfer([os.path.join(src, "复制我.txt")], dual.cwd, False)
        ok = wait_until(lambda: os.path.isfile(os.path.join(dst, "复制我.txt")))
        check("复制到右栏目录", ok)
        check("复制后右栏刷新到了新文件",
              wait_until(lambda: dual.table.rowCount() >= 1))

        # 4. 移动
        with open(os.path.join(src, "移动我.txt"), "w", encoding="utf-8") as f:
            f.write("move me")
        win._start_transfer([os.path.join(src, "移动我.txt")], dst, True)
        ok = wait_until(lambda: os.path.isfile(os.path.join(dst, "移动我.txt"))
                        and not os.path.exists(os.path.join(src, "移动我.txt")))
        check("移动到右栏目录", ok)

        # 5. 右栏 -> 左栏（信号路径：目标由主窗口决定）
        dual.set_path(src)
        pump(300)
        # 选中"文件0.txt"
        target_row = None
        for r in range(dual.table.rowCount()):
            if dual.table.item(r, 0).text() == "文件0.txt":
                target_row = r
                break
        check("右栏能选中条目", target_row is not None)
        if target_row is not None:
            dual.table.selectRow(target_row)
            pump(150)
            paths = dual.selected_paths()
            check("右栏选中路径正确", len(paths) == 1 and paths[0].endswith("文件0.txt"),
                  str(paths))
            dst_left = os.path.join(root, "left_target")
            os.makedirs(dst_left, exist_ok=True)
            win.navigate(dst_left)
            pump(300)
            dual.copyToLeft.emit(paths, False)
            ok = wait_until(lambda: os.path.isfile(os.path.join(dst_left, "文件0.txt")))
            check("右栏复制到左栏当前目录", ok)

        # 6. 拖放搬运（模拟从外部拖入右栏）
        with open(os.path.join(root, "拖进来.txt"), "w", encoding="utf-8") as f:
            f.write("drag")
        dual.set_path(dst)
        pump(300)
        dual.table.dropped.emit([os.path.join(root, "拖进来.txt")], False)
        ok = wait_until(lambda: os.path.isfile(os.path.join(dst, "拖进来.txt")))
        check("拖入右栏即复制", ok)

        # 7. 关闭双栏，预览恢复
        win.set_dual(False)
        pump(400)
        check("关闭后右栏隐藏", not dual.isVisible())
        check("预览恢复", win.preview_enabled and win.preview.isVisible())
        check("按钮取消高亮", not win.btn_dual.isChecked())

        # 8. 四栏布局下预览 1/3 规则仍生效
        win._fit_preview_width()
        pump(200)
        sizes = win.splitter.sizes()
        cap = win.width() // 3
        check("预览宽度仍不超过 1/3", sizes[2] <= cap + 8,
              f"preview={sizes[2]} cap={cap} sizes={sizes}")

        # 9. 双栏开着时 F12 先收双栏
        win.set_dual(True)
        pump(300)
        win.toggle_preview()
        pump(300)
        check("双栏下按 F12 先退出双栏", not dual.isVisible())

        # 10. 快捷键 Ctrl+Shift+D
        win.set_dual(False)
        pump(300)
        # 快捷键要求窗口是活动窗口，测试环境里先显式激活
        win.raise_()
        win.activateWindow()
        pump(250)
        QTest.keySequence(win, QKeySequence("Ctrl+Shift+D"))
        pump(400)
        check("快捷键 Ctrl+Shift+D 打开双栏", dual.isVisible())
        QTest.keySequence(win, QKeySequence("Ctrl+Shift+D"))
        pump(400)
        check("再按一次关闭双栏", not dual.isVisible())

        # 11. 工具栏按钮（clicked 也带 checked 参数，同样不能被误读）
        win.btn_dual.click()
        pump(400)
        check("工具栏按钮打开双栏", dual.isVisible())
        win.btn_dual.click()
        pump(400)
        check("再点按钮关闭双栏", not dual.isVisible())

        # 12. 地址栏可编辑
        win.set_dual(True)
        pump(400)
        dual.set_path(src)
        pump(250)
        dual.path_edit.setText(dst)
        dual.path_edit.returnPressed.emit()
        pump(300)
        check("地址栏输入路径可跳转",
              os.path.normcase(dual.cwd) == os.path.normcase(dst), dual.cwd)

        # 13. Esc 还原
        dual.path_edit.setText("C:/这个目录不存在")
        dual.path_edit.escaped.emit()
        pump(200)
        check("Esc 还原成当前目录",
              os.path.normcase(dual.path_edit.text()) == os.path.normcase(dual.cwd),
              dual.path_edit.text())

        # 14. 相对路径按本栏目录解析（不是进程工作目录）
        dual.set_path(root)
        pump(250)
        dual.path_edit.setText("src")
        dual.path_edit.returnPressed.emit()
        pump(300)
        check("相对路径按本栏目录解析",
              os.path.normcase(dual.cwd) == os.path.normcase(src), dual.cwd)

        # 15. 粘贴带引号的路径
        dual.path_edit.setText(f'"{dst}"')
        dual.path_edit.returnPressed.emit()
        pump(300)
        check("带引号的路径也能跳",
              os.path.normcase(dual.cwd) == os.path.normcase(dst), dual.cwd)

        # 16. 盘符根目录点 ↑ 不能乱跳
        drive_root = os.path.splitdrive(root)[0] + "\\"
        dual.set_path(drive_root)
        pump(300)
        before = dual.cwd
        dual.go_up()
        pump(250)
        check("盘符根目录 ↑ 原地不动",
              os.path.normcase(dual.cwd) == os.path.normcase(before), dual.cwd)
        check("根目录时 ↑ 置灰", not dual.btn_up.isEnabled())

        # 17. 普通目录 ↑ 正常回父级
        dual.set_path(os.path.join(src, "sub"))
        pump(250)
        dual.go_up()
        pump(250)
        check("普通目录 ↑ 回到父级",
              os.path.normcase(dual.cwd) == os.path.normcase(src), dual.cwd)
        check("有父级时 ↑ 可用", dual.btn_up.isEnabled())

        # 18. 左栏的 ↑ 在盘符根同样不能乱跳（旧版会去 C://C: 并弹"路径不存在"）
        warnings = []
        win.show_message = lambda title, text: warnings.append((title, text))
        win.navigate(drive_root)
        pump(300)
        before = win.cwd
        win.go_up()
        pump(300)
        check("左栏盘符根 ↑ 原地不动",
              os.path.normcase(win.cwd) == os.path.normcase(before), win.cwd)
        check("左栏根目录 ↑ 不弹错误", not warnings, str(warnings))

        # 19. 左栏普通目录 ↑ 正常
        win.navigate(os.path.join(src, "sub"))
        pump(300)
        win.go_up()
        pump(300)
        check("左栏 ↑ 回到父级", os.path.normcase(win.cwd) == os.path.normcase(src), win.cwd)

        win.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
