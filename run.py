"""
run.py —— 程序入口

用法:
    python run.py                 # 悬浮球模式（默认）：只有一颗球，单击弹出主窗口
    python run.py --window        # 传统窗口模式（--no-ball 同义）
    python run.py D:\\some\\path   # 启动后直接打开指定目录

同时也是 PyInstaller 打包的入口脚本。
"""
import os
import sys

# 打包成 exe 后 __file__ 指向解包目录，源码目录需要单独处理
if getattr(sys, "frozen", False):
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

# ---------------------------------------------------------------------------
# 抑制启动瞬间的控制台黑框
#
# 两种来源：
#   1) 用 python.exe 跑源码（或双击 start.bat 由 cmd 拉起 python.exe）时，
#      Windows 会给进程配一个控制台窗口 —— 就是用户看到的"一闪而过的小窗"。
#   2) 打包成 exe（--windowed）时本就没有控制台，这里就是空操作。
#
# 关键点：必须先 ShowWindow(SW_HIDE) 立刻把窗口藏起来。
# 只调 FreeConsole 是不够的 —— 从 start.bat 启动时控制台被 cmd.exe 和
# python.exe 共享，GetConsoleProcessList 返回 2，此时 FreeConsole 不能调
#（会影响父进程），结果窗口一直留在屏幕上。
# ---------------------------------------------------------------------------
def _install_crash_log():
    """把未捕获异常写到 %APPDATA%\\QtExplorer\\crash.log。

    打包成 exe（--windowed）后没有控制台，出错时什么都看不到，
    只能看"窗口闪一下没了"。有了这个日志才查得动。
    """
    import traceback

    def hook(exc_type, exc, tb):
        try:
            base = os.path.join(
                os.environ.get("APPDATA") or os.path.expanduser("~"), "QtExplorer")
            os.makedirs(base, exist_ok=True)
            with open(os.path.join(base, "crash.log"), "a", encoding="utf-8") as f:
                import datetime
                f.write(f"\n===== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
                traceback.print_exception(exc_type, exc, tb, file=f)
        except Exception:
            pass
        traceback.print_exception(exc_type, exc, tb)

    sys.excepthook = hook


def _has_visible_main_window() -> bool:
    """Windows 上找一下有没有已经显示的主窗口（标题里带程序名）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            if not u32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(512)
            u32.GetWindowTextW(hwnd, buf, 512)
            if "资源管理器" in buf.value:
                found.append(True)
                return False
            return True

        u32.EnumWindows(cb, 0)
        return bool(found)
    except Exception:
        return False


def _suppress_console():
    if os.name != "nt":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        u32 = ctypes.windll.user32
        hwnd = k32.GetConsoleWindow()
        if hwnd:
            u32.ShowWindow(hwnd, 0)          # SW_HIDE：立刻不可见
        try:
            n = k32.GetConsoleProcessList(None, 0)
        except Exception:
            n = 0
        # 只有独占控制台（自己就是那个窗口的主人）时才彻底摘掉它，
        # 避免把调用方的终端一起关掉。
        if n == 1 and not getattr(sys, "frozen", False):
            k32.FreeConsole()
    except Exception:
        pass


_suppress_console()

import ctypes  # noqa: E402,F401  （供 enable_dpi_awareness 等后续使用）

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from main_window import APP_NAME, Explorer

ICON_NAME = "app_icon.ico"


def resource_path(*parts) -> str:
    """定位随包携带的资源，兼容源码运行与打包两种情况。"""
    return os.path.join(APP_DIR, *parts)


def enable_dpi_awareness():
    """高分屏下不糊。Qt6 默认开启，这里保留兼容处理。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def acquire_single_instance():
    """
    单实例保护：同一时间只允许一个主窗口。

    用命名互斥体实现。若已有实例，则激活它并退出，
    避免出现多个窗口同时被误触发出现在任务栏。
    """
    if sys.platform != "win32":
        return None

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32

    # 名字里带上当前用户的会话 id，避免不同用户互相影响
    sid = wintypes.DWORD()
    kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(),
                                 ctypes.byref(sid))
    name = f"Local\\QtExplorer_{APP_NAME}_{sid.value}".replace(" ", "_")

    handle = kernel32.CreateMutexW(None, True, name)
    if not handle:
        return None          # 拿不到互斥体就不拦，让程序照常跑

    already = kernel32.GetLastError() == 183   # ERROR_ALREADY_EXISTS
    if already:
        # 找已有窗口并激活它
        WNDENUMPROC = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        found = []

        def cb(hwnd, _):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if APP_NAME in buf.value and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        for hwnd in found:
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        kernel32.CloseHandle(handle)
        return False

    return handle            # 首个实例，句柄要留着直到进程结束


def want_ball_mode() -> bool:
    """
    默认就是悬浮球模式：启动后只有一颗球，单击才弹出主窗口。

    想用回原来的「开机就是一个窗口」，加 --window（或 --no-ball）。
    """
    return not any(flag in sys.argv for flag in ("--window", "--no-ball", "--normal"))


def main():
    _install_crash_log()
    enable_dpi_awareness()

    ball_mode = want_ball_mode()

    mutex = acquire_single_instance()
    if mutex is False:
        # 已有实例在跑。普通窗口模式下上面的代码已经把它激活了；
        # 悬浮球模式没有「可见窗口」可激活，改发自定义消息让那颗球把主窗口弹出来。
        if ball_mode:
            try:
                from ball_mode import activate_running_instance
                activate_running_instance()
                import time as _t
                _t.sleep(0.4)          # 等对方把窗口弹出来
            except Exception:
                pass
        # 没看到窗口就给句人话：不然新进程秒退，用户只会看到"闪一下就没了"
        if not _has_visible_main_window():
            try:
                # 必须用别名导入：在函数里直接 import QApplication 会让它变成
                # 局部变量，后面 226 行的 QApplication(sys.argv) 就 UnboundLocalError
                from PySide6.QtWidgets import QApplication as _App
                from PySide6.QtWidgets import QMessageBox as _MB
                _app = _App(sys.argv)
                _MB.information(
                    None, "Qt 资源管理器",
                    "程序已经在运行了。\n\n请到右下角托盘图标、或者点悬浮球打开主窗口。")
            except Exception:
                pass
        return              # 本进程退出

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("QtExplorer")
    app.setFont(QFont("Microsoft YaHei UI", 9))

    icon_file = resource_path(ICON_NAME)
    app_icon = QIcon(icon_file) if os.path.isfile(icon_file) else QIcon()
    app.setWindowIcon(app_icon)

    win = Explorer()
    win.setWindowIcon(app_icon)

    # 支持"拖到 exe 图标上打开"：命令行给的是目录
    for arg in sys.argv[1:]:
        if os.path.exists(arg):
            win.navigate(arg)
            break

    if ball_mode:
        # 主窗口先建好但不出场，全部交互交给悬浮球
        from ball_mode import BallController

        controller = BallController(app, win, app_icon)
        controller.start()
        app._ball_controller = controller      # 持有引用，避免被回收
        sys.exit(app.exec())

    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()