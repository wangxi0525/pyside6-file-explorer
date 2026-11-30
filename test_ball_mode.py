# -*- coding: utf-8 -*-
"""悬浮球模式自测

    python test_ball_mode.py

覆盖：启动只有球 / 单击弹出 / 再点收起 / 关闭按钮只收起 / 贴边与工作区约束 /
设置持久化 / 主菜单"退出"改道 / 真实桌面截图。
只读用户目录，不做任何文件写操作（设置文件除外）。
"""
from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QGuiApplication, QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QWidget  # noqa: E402

from ball_mode import (  # noqa: E402
    DEFAULTS,
    BallController,
    load_settings,
    save_settings,
    settings_path,
)
from main_window import Explorer  # noqa: E402

FAILED: list[str] = []

# 本测试断言窗口在"真实屏幕"上的位置，offscreen 平台下 screen 尺寸是假的（默认 800x600），
# 位置类断言必然失败，所以直接跳过，别让人误以为功能坏了。
if os.environ.get("QT_QPA_PLATFORM", "").startswith("offscreen"):
    print("[SKIP] 需要真实显示环境，请去掉 QT_QPA_PLATFORM=offscreen 再跑")
    sys.exit(0)


def check(name: str, ok: bool, extra: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {extra}")
    if not ok:
        FAILED.append(name)


def pump(ms: int = 200) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_until(predicate, timeout_ms: int = 4000) -> bool:
    waited = 0
    while waited < timeout_ms:
        if predicate():
            return True
        pump(100)
        waited += 100
    return predicate()


def main() -> int:
    app = QApplication([])
    app.setApplicationName("Qt 资源管理器")
    app.setFont(QFont("Microsoft YaHei UI", 9))

    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_icon.ico")
    icon = QIcon(icon_path) if os.path.isfile(icon_path) else QIcon()
    app.setWindowIcon(icon)

    # 清掉上次残留的位置/窗口尺寸：不然球停在哪、窗口多宽全凭上一轮，
    # 位置类断言会跟着飘（曾经因此偶发失败）
    try:
        if os.path.isfile(settings_path()):
            os.remove(settings_path())
    except OSError:
        pass

    win = Explorer()
    win.setWindowIcon(icon)
    ctrl = BallController(app, win, icon)
    ctrl.start()
    pump(600)

    screen = QGuiApplication.primaryScreen().availableGeometry()

    # 1. 启动只有球
    check("启动只显示悬浮球", ctrl.ball.isVisible() and not win.isVisible(),
          f"ball={ctrl.ball.isVisible()} win={win.isVisible()}")
    check("球在工作区内",
          screen.contains(ctrl.ball.frameGeometry().center()), str(ctrl.ball.geometry()))

    # 2. 单击弹出
    ctrl.ball.clicked.emit()
    pump(500)
    check("单击弹出主窗口", win.isVisible())
    ball_geo = ctrl.ball.geometry()
    win_geo = win.geometry()
    gap = min(abs(win_geo.left() - ball_geo.right()), abs(ball_geo.left() - win_geo.right()))
    check("窗口贴着球弹出", gap <= 24, f"gap={gap}px")
    check("窗口在屏幕工作区内",
          screen.contains(win_geo.topLeft()) and screen.contains(win_geo.bottomRight()),
          f"win={win_geo}")
    check("球显示激活圈", ctrl.ball._active)

    # 3. 截图（真实桌面）
    shot_dir = os.path.dirname(os.path.abspath(__file__))
    pm = QGuiApplication.primaryScreen().grabWindow(0)
    union = win_geo.united(ball_geo)
    x = max(0, union.left() - 30)
    y = max(0, union.top() - 30)
    pm.copy(x, y, min(union.width() + 60, pm.width() - x),
            min(union.height() + 60, pm.height() - y)).save(
        os.path.join(shot_dir, "shot_ball_mode.png"))
    print(f"[INFO] 截图已保存: shot_ball_mode.png")

    # 4. 再点收起
    ctrl.ball.clicked.emit()
    pump(300)
    check("再点一次收起主窗口", not win.isVisible())
    check("收起后激活圈消失", not ctrl.ball._active)

    # 5. 关闭按钮 → 只收起
    ctrl.show_window()
    pump(300)
    win.close()
    pump(300)
    check("点关闭只收回球里", not win.isVisible() and not ctrl._quitting)
    check("进程未退出（还能再弹）", wait_until(lambda: (ctrl.show_window(), win.isVisible())[1]))

    # 6. 贴边吸附 + 工作区约束
    ctrl.ball.move_to(screen.center().x() + 200, screen.center().y())
    ctrl.ball._snap_to_edge()
    check("向右侧贴边", abs(ctrl.ball.geometry().right() - screen.right()) <= 24,
          str(ctrl.ball.geometry()))
    ctrl.ball.move_to(-500, -500)
    ctrl.ball._clamp_to_screen()
    check("越界后回到工作区", screen.contains(ctrl.ball.frameGeometry().center()))

    # 7. 尺寸与设置持久化
    ctrl.ball.set_ball_size(84)
    pump(100)
    check("尺寸写入设置", ctrl.settings.get("size") == 84, str(ctrl.settings.get("size")))
    ctrl._save()
    disk = load_settings()
    check("设置落盘", disk.get("size") == 84 and os.path.isfile(settings_path()),
          str(settings_path()))
    save_settings({**disk, "autohide": True})
    check("设置读回", load_settings().get("autohide") is True)
    save_settings({**disk, "autohide": False})

    # 8. 主菜单"退出"改道
    probe = QMenu(win)
    called = []
    real_quit = ctrl.quit
    ctrl.quit = lambda: called.append(True)
    act = probe.addAction("退出", lambda: called.append(False))
    ctrl._rewire_quit_actions(probe)
    act.trigger()
    ctrl.quit = real_quit
    check("主菜单退出改道到真正退出", called == [True], str(called))

    # 9. 托盘菜单项存在
    tray_menu = ctrl._build_tray_menu()
    labels = [a.text() for a in tray_menu.actions() if a.text()]
    check("托盘菜单完整", "打开资源管理器" in labels and "退出" in labels, str(labels))

    # 10. 重复启动唤起（真实 IPC：另起一个进程发消息给本进程的球）
    ctrl.hide_window()
    pump(300)
    child = (
        "import sys; sys.path.insert(0, r'{d}');"
        "from ball_mode import activate_running_instance;"
        "print('posted=', activate_running_instance())"
    ).format(d=os.path.dirname(os.path.abspath(__file__)))
    try:
        out = subprocess.run([sys.executable, "-c", child],
                             capture_output=True, text=True, timeout=60)
        detail = (out.stdout or out.stderr).strip().splitlines()[-1:] or [""]
    except Exception as exc:                      # noqa: BLE001
        detail = [str(exc)]
    woken = wait_until(lambda: win.isVisible(), 4000)
    check("重复启动能唤起主窗口", woken, str(detail))

    # 收尾：把设置恢复成默认（下次启动仍是靠右居中的默认位置）
    save_settings(dict(DEFAULTS))

    ctrl.quit()
    # ---------- 神灯吸附动画 ----------
    ctrl.show_window()
    pump(600)
    ctrl.hide_window()
    pump(60)
    check("收起时播放神灯动画", ctrl._genie is not None and ctrl._genie.isVisible())
    check("收起时窗口已隐藏", not ctrl.win.isVisible())
    pump(900)
    check("动画结束后自动清理", ctrl._genie is None)

    ctrl.show_window()          # 展开时应反向播一次
    pump(80)
    check("展开时也播放动画", ctrl._genie is not None)
    pump(700)

    # ---------- 点球时"不在最上层就先提到最上层" ----------
    ctrl.show_window()
    pump(400)
    check("弹出后窗口在最上层", ctrl.is_window_on_top())

    # 造一个别的窗口把主窗口盖住
    other = QWidget()
    other.setWindowTitle("干扰窗口")
    other.resize(400, 300)
    other.show()
    other.raise_()
    other.activateWindow()
    pump(500)
    check("被别的窗口盖住时不算最上层", not ctrl.is_window_on_top(),
          f"foreground match={ctrl.is_window_on_top()}")

    ctrl.toggle_window()          # 这时点球：应提到最前，而不是收起
    pump(500)
    check("点球后窗口仍可见（没被收起）", ctrl.win.isVisible())
    check("点球后已回到最上层", ctrl.is_window_on_top())

    ctrl.toggle_window()          # 已经在最上层，这一下才收起
    pump(400)
    check("在最上层时点球才收起", not ctrl.win.isVisible())
    other.close()

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
