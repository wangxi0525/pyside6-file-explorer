# -*- coding: utf-8 -*-
"""「记住上次的位置与显示模式」测试

    python test_state.py

覆盖：导航/切视图/排序后写盘、重启恢复、目录被删回主目录、
状态文件损坏不崩、路径参数仍能覆盖记忆值。
"""
from __future__ import annotations

import json
import os
import shutil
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


def pump(ms: int = 150) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    app = QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 9))

    sandbox = tempfile.mkdtemp(prefix="qtstate_")
    # 把 APPDATA 指到临时目录：测试不能动用户真实的 state.json
    os.environ["APPDATA"] = sandbox
    state_file = os.path.join(sandbox, "QtExplorer", "state.json")

    from main_window import Explorer, load_state  # noqa: E402  (要在设置 APPDATA 之后导入)

    try:
        alpha = os.path.join(sandbox, "alpha")
        beta = os.path.join(sandbox, "beta")
        os.makedirs(alpha)
        os.makedirs(beta)
        # 放个文件：空目录会走"空文件夹"占位页，验不出详情表有没有生效
        with open(os.path.join(alpha, "示例.txt"), "w", encoding="utf-8") as f:
            f.write("x")

        check("首次启动没有状态文件", not os.path.isfile(state_file))

        # ---------- 写盘 ----------
        w1 = Explorer()
        w1.resize(1000, 700)
        pump(300)
        check("首次启动落在主目录",
              os.path.normcase(w1.cwd) == os.path.normcase(os.path.expanduser("~")),
              w1.cwd)

        w1.navigate(alpha)
        w1.set_view(w1.VIEW_DETAIL)
        pump(300)

        st = load_state()
        check("状态文件已写入", os.path.isfile(state_file))
        check("记下了目录", os.path.normcase(st.get("cwd", "")) == os.path.normcase(alpha),
              str(st.get("cwd")))
        check("记下了显示模式", st.get("view_mode") == w1.VIEW_DETAIL, str(st.get("view_mode")))

        w1.set_sort("size", True)
        pump(200)
        st = load_state()
        check("记下了排序", st.get("sort_key") == "size" and st.get("sort_desc") is True,
              f"{st.get('sort_key')}/{st.get('sort_desc')}")
        w1.close()
        pump(200)

        # ---------- 重启恢复 ----------
        w2 = Explorer()
        w2.resize(1000, 700)
        pump(400)
        check("重启后回到上次的目录",
              os.path.normcase(w2.cwd) == os.path.normcase(alpha), w2.cwd)
        check("重启后仍是上次的显示模式", w2.view_mode == w2.VIEW_DETAIL, str(w2.view_mode))
        check("显示模式真的生效（当前页是详情表）",
              w2.stack.currentWidget() is w2.list_table)
        check("重启后排序也恢复",
              w2.sort_key == "size" and w2.sort_desc is True,
              f"{w2.sort_key}/{w2.sort_desc}")

        # 路径参数仍然优先（run.py 启动后调 navigate）
        w2.navigate(beta)
        pump(200)
        check("外部传入路径可覆盖记忆值",
              os.path.normcase(w2.cwd) == os.path.normcase(beta), w2.cwd)
        w2.close()
        pump(200)

        # ---------- 目录没了 ----------
        shutil.rmtree(beta, ignore_errors=True)
        w3 = Explorer()
        pump(300)
        check("目录不存在时回主目录",
              os.path.normcase(w3.cwd) == os.path.normcase(os.path.expanduser("~")),
              w3.cwd)
        w3.close()
        pump(200)

        # ---------- 状态文件损坏 ----------
        with open(state_file, "w", encoding="utf-8") as f:
            f.write("{ 这不是 json")
        w4 = Explorer()
        pump(300)
        check("状态文件损坏也能正常启动", w4.cwd and os.path.isdir(w4.cwd), w4.cwd)
        w4.close()
        pump(150)

        # 恢复成合法内容，确认能继续写
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump({"cwd": alpha, "view_mode": 1}, f)
        w5 = Explorer()
        pump(300)
        check("损坏后能重新写回", os.path.isfile(state_file))
        check("仍能恢复到合法目录",
              os.path.normcase(w5.cwd) == os.path.normcase(alpha), w5.cwd)
        w5.close()
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
