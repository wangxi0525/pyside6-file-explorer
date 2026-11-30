# -*- coding: utf-8 -*-
"""ball_mode.py —— 悬浮球模式

把 QtExplorer 主窗口收成一个常驻桌面的悬浮球：

    启动 ──▶ 只有一颗球（主窗口不出现）
    单击 ──▶ 主窗口贴着球弹出
    再单击 / 点窗口关闭按钮 ──▶ 主窗口收回，进程继续在球里待命
    右键球 / 托盘 ──▶ 大小、自动收起、退出

本模块不修改 main_window.py 的任何逻辑，只在外围接管「显示 / 隐藏 / 定位」。
设置写在 %APPDATA%/QtExplorer/ball.json，与主题文件同一目录，保持工程原有习惯。
"""
from __future__ import annotations

import ctypes
import json
import os
from ctypes import wintypes

import math

from PySide6.QtCore import (QEvent, QObject, QPoint, QPointF, QRect, QRectF,
                            QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QRadialGradient,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

IS_WINDOWS = os.name == "nt"

SHADOW_MARGIN = 18          # 给球体投影预留的边距
MIN_SIZE, MAX_SIZE = 44, 112
DEFAULT_SIZE = 64
SIZE_PRESETS = (("小", 48), ("中", DEFAULT_SIZE), ("大", 84))

# 与工程主体配色保持一致（light 主题 accent / accent2）
ACCENT = "#1565C0"
ACCENT2 = "#64B5F6"
BORDER = "#DDE3E9"

DEFAULTS = {
    "x": None, "y": None,        # 球的屏幕坐标（None = 首次启动靠右居中）
    "size": DEFAULT_SIZE,
    "win_w": 1180, "win_h": 720,
    "autohide": False,           # 点击窗口外部自动收起
    "ball_visible": True,
}


# --------------------------------------------------------------------- 设置读写


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "QtExplorer")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    return os.path.join(folder, "ball.json")


def load_settings() -> dict:
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data.update({k: v for k, v in loaded.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return data


def save_settings(data: dict) -> None:
    try:
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


# --------------------------------------------------------------------- 单实例唤起


_WM_SHOW = [0]


def wm_show_message() -> int:
    """注册一个自定义消息，用于唤醒已在运行的实例。"""
    if not IS_WINDOWS:
        return 0
    if not _WM_SHOW[0]:
        try:
            _WM_SHOW[0] = int(ctypes.windll.user32.RegisterWindowMessageW("QtExplorerBallShow"))
        except Exception:
            _WM_SHOW[0] = 0
    return _WM_SHOW[0]


def activate_running_instance() -> bool:
    """重复启动时，让已在运行的实例把主窗口弹出来（而不是无声退出）。"""
    if not IS_WINDOWS:
        return False
    msg = wm_show_message()
    if not msg:
        return False
    try:
        from main_window import APP_NAME
    except Exception:
        APP_NAME = "Qt 资源管理器"

    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    posted = []

    def cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        # 球窗口标题固定为 QtExplorerBall；主窗口标题里含 APP_NAME
        if "QtExplorerBall" in buf.value or APP_NAME in buf.value:
            user32.PostMessageW(hwnd, msg, 0, 0)
            posted.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return bool(posted)


def _force_foreground(widget: QWidget) -> None:
    """Windows 前台锁：从后台线程弹窗时，SetForegroundWindow 会被忽略。"""
    if not IS_WINDOWS:
        return
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = int(widget.winId())
        fg = user32.GetForegroundWindow()
        cur = kernel32.GetCurrentThreadId()
        other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        if other and other != cur:
            user32.AttachThreadInput(cur, other, True)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(cur, other, False)
        else:
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


# --------------------------------------------------------------------- 悬浮球控件


def _tab_path(rect: QRectF, r: float) -> QPainterPath:
    """文件夹标签：上圆角、下直角，长在主体上。"""
    path = QPainterPath()
    path.moveTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + r)
    path.quadTo(rect.left(), rect.top(), rect.left() + r, rect.top())
    path.lineTo(rect.right() - r, rect.top())
    path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
    path.lineTo(rect.right(), rect.bottom())
    path.closeSubpath()
    return path


class GenieAnim(QWidget):
    """神灯吸附动画（macOS 最小化那种）。

    把窗口截图切成一条条横片：越靠下的片横向压得越窄、向目标点收得越紧，
    整体就像被吸成一个漏斗钻进小球里。反向播放就是"从小球里长出来"。
    """

    finished = Signal()

    SLICES = 150   # 切片够密，边缘才不会出现台阶

    def __init__(self, pixmap: QPixmap, start: QRect, target: QPoint,
                 forward: bool = True, duration: int = 360, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._pm = pixmap
        self._forward = forward
        self._target = target
        self._t = 0.0 if forward else 1.0
        self._step = 16.0 / max(120, duration)

        screen = QGuiApplication.screenAt(target) or QGuiApplication.primaryScreen()
        geo = screen.geometry()
        self.setGeometry(geo)
        # 把窗口矩形换算成"动画窗口内部坐标"
        self._start = QRect(start)
        self._start.translate(-geo.left(), -geo.top())
        self._tx = target.x() - geo.left()
        self._ty = target.y() - geo.top()

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self.show()
        self.raise_()
        self._timer.start()

    def _tick(self) -> None:
        self._t += self._step if self._forward else -self._step
        done = self._t >= 1.0 if self._forward else self._t <= 0.0
        if done:
            self._t = 1.0 if self._forward else 0.0
            self._timer.stop()
            self.update()
            QTimer.singleShot(1, self._finish)
            return
        self.update()

    def _finish(self) -> None:
        self.finished.emit()
        self.close()
        self.deleteLater()

    @staticmethod
    def _ease(t: float) -> float:
        # 先快后慢，像被"吸"进去
        return 1 - (1 - t) ** 2.2

    def paintEvent(self, event):  # noqa: N802 (Qt API)
        if self._pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        # 进度：收起是从 0 走到 1，展开反过来
        raw = self._t if self._forward else 1.0 - self._t
        t = self._ease(raw)
        if not self._forward:
            t = 1.0 - t                      # 展开：从"吸进去"的状态还原

        r = self._start
        w = max(1.0, float(r.width()))
        h = max(1.0, float(r.height()))
        pw, ph = float(self._pm.width()), float(self._pm.height())
        cx0 = r.center().x()
        p.setOpacity(max(0.0, 1.0 - 0.9 * t) if not self._forward else 1.0)

        n = self.SLICES
        for i in range(n):
            f0 = i / n
            f1 = (i + 1) / n
            # 纵向：底边一路收到目标点，顶边只慢慢跟一点，
            # 否则整块会瞬间被压成一条线（第一版就是这样，完全看不出漏斗）
            y0 = r.top() + h * f0
            y1 = r.top() + h * f1
            k_top = t * 0.35
            y_top = y0 + (self._ty - y0) * k_top
            y_bot = y1 + (self._ty - y1) * t
            # 横向：越靠下越窄、越向目标中心靠
            wt = w * (1.0 - t * (0.15 + 0.85 * f0))
            wb = w * (1.0 - t * (0.15 + 0.85 * f1))
            ct = cx0 + (self._tx - cx0) * t * (0.20 + 0.80 * f0)
            cb = cx0 + (self._tx - cx0) * t * (0.20 + 0.80 * f1)
            left = min(ct - wt / 2, cb - wb / 2)
            right = max(ct + wt / 2, cb + wb / 2)
            dst = QRectF(left, min(y_top, y_bot),
                         max(1.0, right - left), max(1.0, abs(y_bot - y_top)))
            src = QRectF(0, ph * f0, pw, max(1.0, ph * (f1 - f0)))
            p.drawPixmap(dst, self._pm, src)
        p.end()


def _folder_paths(rect: QRectF):
    """返回 (后板路径, 前兜路径)：扁平文件夹，前兜上沿斜切。"""
    x, y, w, h = rect.left(), rect.top(), rect.width(), rect.height()
    r = w * 0.10

    back = QPainterPath()
    back.addRoundedRect(QRectF(x, y + h * 0.12, w, h * 0.88), r, r)
    back = back.united(_tab_path(QRectF(x, y, w * 0.46, h * 0.30), r * 0.8))

    front = QPainterPath()
    front.moveTo(x + r * 0.35, y + h * 0.44)
    front.quadTo(x, y + h * 0.44, x, y + h * 0.52)
    front.lineTo(x, y + h - r)
    front.quadTo(x, y + h, x + r, y + h)
    front.lineTo(x + w - r, y + h)
    front.quadTo(x + w, y + h, x + w, y + h - r)
    front.lineTo(x + w, y + h * 0.58)
    front.closeSubpath()
    return back, front


class BallWidget(QWidget):
    """圆形悬浮球：拖动移动、单击弹出、滚轮缩放、右键菜单。"""

    clicked = Signal()
    rightClicked = Signal(QPoint)
    sizeChanged = Signal(int)
    showRequested = Signal()          # 收到其它实例的「唤起」消息

    def __init__(self, icon: QIcon, size: int = DEFAULT_SIZE, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(QCursor(Qt.OpenHandCursor))
        self.setToolTip("单击打开资源管理器 · 拖动移动 · 滚轮缩放 · 右键更多")
        # 供重复启动时按标题定位（球是无边框窗口，标题不可见）
        self.setWindowTitle("QtExplorerBall")

        self._size = max(MIN_SIZE, min(MAX_SIZE, int(size)))
        self._icon = icon
        self._icon_pm = icon.pixmap(QSize(256, 256)) if not icon.isNull() else QPixmap()
        self._hover = 0.0
        self._pressed = False
        self._active = False
        self._press_pos: QPoint | None = None
        self._offset: QPoint | None = None
        self._dragging = False

        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(16)
        self._hover_timer.timeout.connect(self._step_hover)


        self._apply_size()

    # ---------------------------------------------------------- 尺寸
    def _apply_size(self) -> None:
        total = self._size + SHADOW_MARGIN * 2
        self.setFixedSize(total, total)
        self.update()

    @property
    def ball_size(self) -> int:
        return self._size

    def set_ball_size(self, size: int) -> None:
        size = max(MIN_SIZE, min(MAX_SIZE, int(size)))
        if size == self._size:
            return
        self._size = size
        self._apply_size()
        self.sizeChanged.emit(size)

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    # ---------------------------------------------------------- 动效
    def _step_hover(self) -> None:
        target = 1.0 if (self.underMouse() and not self._dragging) else 0.0
        delta = 0.12 if target > self._hover else -0.12
        self._hover += delta
        if abs(target - self._hover) < 0.02:
            self._hover = target
            self._hover_timer.stop()
        self.update()

    def enterEvent(self, event):  # noqa: N802
        if not self._hover_timer.isActive():
            self._hover_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._pressed = False
        super().leaveEvent(event)

    # ---------------------------------------------------------- 绘制
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setPen(Qt.NoPen)

        # 柔和投影：多层同心椭圆（比 QGraphicsDropShadowEffect 在透明窗口上更稳）
        cx = self.width() / 2
        cy = self.height() / 2 + max(2.0, self._size * 0.06)
        radius = self._size / 2
        layers = 12
        for i in range(layers):
            t = i / (layers - 1)
            grow = radius * (1 + 0.36 * t)
            alpha = int(32 * (1 - t) ** 1.7)
            if alpha <= 0:
                continue
            p.setBrush(QColor(20, 30, 55, alpha))
            p.drawEllipse(QRectF(cx - grow, cy - grow, grow * 2, grow * 2))

        puck = QRectF(cx - radius, cy - radius - max(2.0, self._size * 0.06),
                      radius * 2, radius * 2)

        # 圆底 + 扁平黄色文件夹（悬停放大、按下缩小）
        scale = 1.0 + 0.05 * self._hover
        if self._pressed:
            scale *= 0.96
        r = radius * scale
        pcx = puck.center().x()
        pcy = puck.center().y()
        disc = QRectF(pcx - r, pcy - r, r * 2, r * 2)

        grad = QLinearGradient(disc.topLeft(), disc.bottomLeft())
        grad.setColorAt(0.0, QColor(43, 60, 86))
        grad.setColorAt(1.0, QColor(29, 41, 60))
        if self._pressed:
            grad.setColorAt(0.0, QColor(36, 51, 74))
            grad.setColorAt(1.0, QColor(24, 34, 51))
        p.setBrush(QColor(41, 57, 82))          # 实色兜底
        p.drawEllipse(disc)
        p.setBrush(QBrush(grad))
        p.drawEllipse(disc)

        # 一圈极淡的亮边：深色背景上也能看出"这是个圆"
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), max(1.0, r * 0.035)))
        p.drawEllipse(disc.adjusted(0.5, 0.5, -0.5, -0.5))
        p.setPen(Qt.NoPen)

        # 文件夹：后板深黄 + 前兜浅黄，前兜上沿是斜的
        fw = r * 1.32
        fh = fw * 0.78
        fx = pcx - fw / 2
        fy = pcy - fh / 2 + r * 0.02
        back, front = _folder_paths(QRectF(fx, fy, fw, fh))

        lift = int(10 * self._hover)
        back_c = QColor(232, 172, 52).lighter(100 + lift)
        front_c = QColor(248, 201, 74).lighter(100 + lift)
        if self._pressed:
            back_c = back_c.darker(106)
            front_c = front_c.darker(106)
        p.setBrush(back_c)
        p.drawPath(back)
        p.setBrush(front_c)
        p.drawPath(front)

        # 主窗口已弹出时，圆底内侧亮一圈
        if self._active:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 150), max(1.2, r * 0.04)))
            inset = r * 0.055
            p.drawEllipse(disc.adjusted(inset, inset, -inset, -inset))
        p.setPen(Qt.NoPen)

    # ---------------------------------------------------------- 鼠标
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._offset = self._press_pos - self.frameGeometry().topLeft()
            self._dragging = False
            self._pressed = True
            self.setCursor(QCursor(Qt.ClosedHandCursor))
            self.update()
            event.accept()
        elif event.button() == Qt.RightButton:
            self.rightClicked.emit(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._press_pos is None or self._offset is None:
            return
        gp = event.globalPosition().toPoint()
        if not self._dragging and (gp - self._press_pos).manhattanLength() > 6:
            self._dragging = True
        if self._dragging:
            self.move(gp - self._offset)
            self._clamp_to_screen()
        event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        self._pressed = False
        self.setCursor(QCursor(Qt.OpenHandCursor))
        was_dragging = self._dragging
        self._press_pos = None
        self._offset = None
        self._dragging = False
        self.update()
        if was_dragging:
            self._snap_to_edge()
        else:
            self.clicked.emit()            # 单击 —— 弹出 / 收起
        event.accept()

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        event.accept()                     # 双击不额外弹菜单，避免抖动

    def wheelEvent(self, event):  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            self.set_ball_size(self._size + (4 if delta > 0 else -4))
            event.accept()

    # ---------------------------------------------------------- 原生消息
    def nativeEvent(self, event_type, message):  # noqa: N802
        """接收其它实例 PostMessage 过来的「唤起」消息。"""
        if IS_WINDOWS:
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message and msg.message == wm_show_message():
                    self.showRequested.emit()
                    return True, 0
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    # ---------------------------------------------------------- 位置
    def _screen_rect(self):
        center = self.geometry().center()
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _clamp_to_screen(self) -> None:
        avail = self._screen_rect()
        x = min(max(self.x(), avail.left() - SHADOW_MARGIN),
                avail.right() - self.width() + SHADOW_MARGIN)
        y = min(max(self.y(), avail.top() - SHADOW_MARGIN),
                avail.bottom() - self.height() + SHADOW_MARGIN)
        self.move(x, y)

    def _snap_to_edge(self) -> None:
        avail = self._screen_rect()
        margin = 4
        if self.x() + self.width() / 2 < avail.center().x():
            self.move(avail.left() - SHADOW_MARGIN + margin, self.y())
        else:
            self.move(avail.right() - self.width() + SHADOW_MARGIN - margin, self.y())
        self._clamp_to_screen()

    def move_to(self, x: int, y: int) -> None:
        self.move(int(x), int(y))
        self._clamp_to_screen()

    def place_default(self) -> None:
        """首次启动：靠屏幕右侧、垂直居中。"""
        avail = self._screen_rect()
        self.move_to(avail.right() - self.width() + SHADOW_MARGIN - 4,
                     avail.center().y() - self.height() // 2)


# --------------------------------------------------------------------- 控制器


class BallController(QObject):
    """把主窗口托在悬浮球后面：只负责显示 / 隐藏 / 定位 / 退出。"""

    def __init__(self, app: QApplication, window: QWidget, icon: QIcon):
        super().__init__()
        self.app = app
        self.win = window
        self.icon = icon
        self.settings = load_settings()
        self._quitting = False

        app.setQuitOnLastWindowClosed(False)

        self.ball = BallWidget(icon, int(self.settings.get("size") or DEFAULT_SIZE))
        self._genie: "GenieAnim | None" = None       # 正在播的神灯动画
        self._last_pm: QPixmap | None = None         # 上次收起时的截图（反向动画用）
        self.ball.clicked.connect(self.toggle_window)
        self.ball.rightClicked.connect(self.show_ball_menu)
        self.ball.sizeChanged.connect(self._on_ball_resized)
        self.ball.showRequested.connect(self.show_window)

        self.win.installEventFilter(self)
        app.installEventFilter(self)      # 还要看 QMenu 的 Show（主菜单里的"退出"要改道）
        app.focusChanged.connect(self._on_focus_changed)

        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("Qt 资源管理器 · 悬浮球")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.setContextMenu(self._build_tray_menu())
        self.tray.show()

    # ---------------------------------------------------------- 启动
    def start(self) -> None:
        # 先定位再显示，避免球在 (0,0) 闪一下
        x, y = self.settings.get("x"), self.settings.get("y")
        if isinstance(x, int) and isinstance(y, int):
            self.ball.move_to(x, y)
        else:
            self.ball.place_default()
        if not self.settings.get("ball_visible", True):
            self.ball.hide()
        else:
            self.ball.show()
            self.ball.raise_()
        self.win.hide()
        self.ball.set_active(False)

    # ---------------------------------------------------------- 显示 / 收起
    def is_window_on_top(self) -> bool:
        """主窗口现在是不是"最上层"（前台窗口）。

        被别的窗口盖住、或者已最小化，都算不在最上层——这时点球应该把它
        提到前面，而不是当成"再点一次收起"直接藏起来。
        """
        if not self.win.isVisible() or self.win.isMinimized():
            return False
        if IS_WINDOWS:
            try:
                return (ctypes.windll.user32.GetForegroundWindow()
                        == int(self.win.winId()))
            except Exception:
                pass
        return self.win.isActiveWindow()

    def raise_window(self) -> None:
        """把已经开着的窗口提到最前，但**不改位置**（不是重新贴球弹出）。"""
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()
        _force_foreground(self.win)
        self.ball.set_active(True)

    def toggle_window(self) -> None:
        """点球：没开就贴球弹出；开着但在后面就提到最前；在最前才收起。"""
        if not self.win.isVisible():
            self.show_window()
        elif not self.is_window_on_top():
            self.raise_window()
        else:
            self.hide_window()

    def _play_genie(self, pixmap: QPixmap, forward: bool) -> None:
        """播放神灯动画：forward=True 收进球里，False 从球里长出来。"""
        if pixmap is None or pixmap.isNull():
            return
        if self._genie is not None:
            try:
                self._genie.close()
            except RuntimeError:
                pass
            self._genie = None
        anim = GenieAnim(pixmap, self.win.geometry(),
                         self.ball.geometry().center(), forward=forward)
        anim.finished.connect(self._on_genie_done)
        self._genie = anim
        anim.start()

    def _on_genie_done(self) -> None:
        self._genie = None

    def show_window(self) -> None:
        if self.win.isMinimized():
            self.win.showNormal()
        elif not self.win.isMaximized():
            self._position_window()
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()
        _force_foreground(self.win)
        self.ball.set_active(True)
        # 反向神灯：窗口已经显示，把"从球里长出来"的那几帧叠在最上面
        self._play_genie(self._last_pm, forward=False)

    def hide_window(self) -> None:
        self._remember_window_size()
        # 收起来之前抓一张截图，用它播"被吸进球里"的动画
        try:
            pm = self.win.grab()
        except RuntimeError:
            pm = None
        if pm is not None and not pm.isNull():
            self._last_pm = pm
        self._play_genie(pm, forward=True)
        self.win.hide()
        self.ball.set_active(False)
        self._save()

    def _position_window(self) -> None:
        """贴着球弹出：球在右半屏就摆在左侧，反之摆在右侧，并全程夹在工作区内。"""
        screen = QGuiApplication.screenAt(self.ball.geometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()

        want_w = int(self.settings.get("win_w") or 1180)
        want_h = int(self.settings.get("win_h") or 720)
        self.win.resize(min(want_w, avail.width() - 24), min(want_h, avail.height() - 24))
        size = self.win.size()
        if size.width() > avail.width() or size.height() > avail.height():
            self.win.resize(min(size.width(), avail.width() - 8),
                            min(size.height(), avail.height() - 8))
            size = self.win.size()

        ball = self.ball.geometry()
        gap = 10
        if ball.center().x() < avail.center().x():
            x = ball.right() + gap
        else:
            x = ball.left() - size.width() - gap
        x = max(avail.left() + 8, min(x, avail.right() - size.width() - 8))

        y = ball.center().y() - int(size.height() * 0.28)
        y = max(avail.top() + 8, min(y, avail.bottom() - size.height() - 8))
        self.win.move(x, y)

    def _remember_window_size(self) -> None:
        if self.win.isMaximized() or not self.win.isVisible():
            return
        self.settings["win_w"] = self.win.width()
        self.settings["win_h"] = self.win.height()

    # ---------------------------------------------------------- 关闭拦截
    def eventFilter(self, obj, event):  # noqa: N802
        try:
            etype = event.type()
            if obj is self.win:
                if etype == QEvent.Close and not self._quitting:
                    # 点关闭按钮 = 收回球里，不退出进程，后台线程保持存活
                    event.ignore()
                    self.hide_window()
                    return True
            elif etype == QEvent.Show and isinstance(obj, QMenu) and obj.parent() is self.win:
                # 主菜单里的"退出"原本连的是 self.close（现在等于"收回球里"），
                # 菜单是每次临时新建的，只能在弹出时改道到真正的退出。
                self._rewire_quit_actions(obj)
        except RuntimeError:
            # 过滤器期间控件可能已被销毁
            return False
        return super().eventFilter(obj, event)

    def _rewire_quit_actions(self, menu: QMenu) -> None:
        for act in menu.actions():
            if act.text().replace("&", "").strip() != "退出":
                continue
            if act.property("_ball_rewired"):
                continue
            act.setProperty("_ball_rewired", True)
            try:
                act.triggered.disconnect()
            except (RuntimeError, TypeError):
                pass
            act.triggered.connect(self.quit)

    # ---------------------------------------------------------- 自动收起（可选）
    def _on_focus_changed(self, _old, _new) -> None:
        if not self.settings.get("autohide") or not self.win.isVisible():
            return
        QTimer.singleShot(150, self._maybe_autohide)

    def _maybe_autohide(self) -> None:
        if self._quitting or not self.win.isVisible():
            return
        if self.app.activeModalWidget() is not None:
            return
        widget = self.app.focusWidget()
        current = widget.window() if widget else self.app.activeWindow()
        if current is None or current is self.win:
            return
        if isinstance(current, (QMenu, QDialog)):
            return
        self.hide_window()

    # ---------------------------------------------------------- 托盘
    def _build_tray_menu(self) -> QMenu:
        menu = QMenu()
        menu.addAction("打开资源管理器", self.show_window)
        menu.addAction("隐藏悬浮球", self.toggle_ball_visible)
        self._act_autohide = menu.addAction("点击外部自动收起")
        self._act_autohide.setCheckable(True)
        self._act_autohide.setChecked(bool(self.settings.get("autohide")))
        self._act_autohide.triggered.connect(self._toggle_autohide)
        menu.addSeparator()
        menu.addAction("退出", self.quit)
        return menu

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.toggle_window()

    def toggle_ball_visible(self) -> None:
        visible = not self.ball.isVisible()
        self.settings["ball_visible"] = visible
        if visible:
            self.ball.show()
            self.ball.raise_()
        else:
            self.ball.hide()
        self._save()

    def _toggle_autohide(self, checked: bool) -> None:
        self.settings["autohide"] = bool(checked)
        if hasattr(self, "_act_autohide"):
            self._act_autohide.setChecked(bool(checked))
        self._save()

    # ---------------------------------------------------------- 球的右键菜单
    def show_ball_menu(self, global_pos: QPoint) -> None:
        menu = QMenu()
        menu.addAction("打开资源管理器", self.show_window)

        size_menu = menu.addMenu("悬浮球大小")
        for label, value in SIZE_PRESETS:
            act = size_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(self.ball.ball_size - value) <= 3)
            act.triggered.connect(lambda _c=False, v=value: self.ball.set_ball_size(v))

        act_auto = menu.addAction("点击外部自动收起")
        act_auto.setCheckable(True)
        act_auto.setChecked(bool(self.settings.get("autohide")))
        act_auto.triggered.connect(self._toggle_autohide)

        menu.addAction("重置悬浮球位置", lambda: (self.ball.place_default(), self._save()))
        menu.addSeparator()
        menu.addAction("隐藏悬浮球（托盘可找回）", self.toggle_ball_visible)
        menu.addAction("退出", self.quit)
        menu.exec(global_pos)

    # ---------------------------------------------------------- 设置 / 退出
    def _on_ball_resized(self, size: int) -> None:
        self.settings["size"] = int(size)
        self._save()

    def _save(self) -> None:
        self.settings["x"] = self.ball.x()
        self.settings["y"] = self.ball.y()
        self.settings["size"] = self.ball.ball_size
        self._remember_window_size()
        save_settings(self.settings)

    def quit(self) -> None:
        self._quitting = True
        self._save()
        try:
            self.tray.hide()
        except Exception:
            pass
        try:
            self.win.close()        # 真正关闭：让 closeEvent 停掉后台线程
        except Exception:
            pass
        self.ball.hide()
        self.app.quit()
