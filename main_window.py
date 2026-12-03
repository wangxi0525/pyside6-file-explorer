"""
main_window.py —— 主窗口与界面逻辑
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime

from PySide6.QtCore import (Qt, QDir, QSize, QTimer, QStandardPaths,
                            QPropertyAnimation, QEasingCurve, Signal,
                            QThread, QObject, QMetaObject, Q_ARG, Slot,
                            QRectF, QUrl, QMimeData, QEvent, QPoint)
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QDesktopServices,
                           QPalette,
                           QDrag, QDragEnterEvent, QDropEvent, QFont, QFontMetrics,
                           QGuiApplication, QCursor,
                           QKeySequence, QIcon, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox,
    QCheckBox, QFileDialog, QFileSystemModel, QFrame, QHBoxLayout, QHeaderView,
    QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QProgressBar, QPushButton, QSplitter, QStackedWidget, QStatusBar,
    QScrollArea,
    QPlainTextEdit, QSlider, QStyle,
    QSizePolicy,
    QTableWidget, QTableWidgetItem, QToolBar, QToolButton, QToolTip,
    QVBoxLayout, QWidget, QAbstractItemView as AIV)

try:                                     # 预览播放依赖 QtMultimedia
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    MEDIA_OK = True
except Exception:                        # pragma: no cover - 环境缺模块时降级
    QAudioOutput = QMediaPlayer = QVideoWidget = None
    MEDIA_OK = False

from core import (DirScan, DriveInfo, PreviewInfo, Worker, drive_icon_pixmap,
                  human_size, icon_for, is_hidden, kind_of, list_drives,
                  open_in_explorer, open_terminal, scan_dir, scan_preview,
                  send2trash, unique_name, EXT_COLOR_MAP,
                  load_favorites, save_favorites, add_favorite,
                  remove_favorite, toggle_favorite, parent_dir,
                  preview_kind, read_text_preview, VIDEO_EXTS, AUDIO_EXTS,
                  drive_system_icon)
from dual_pane import DualPane
from computer_page import COMPUTER_TOKEN, ComputerPage

APP_NAME = "Qt 资源管理器"
APP_VERSION = "2.1"

# 内部拖拽的标记：带这个格式说明是窗口内自己拖自己，
# 落到文件夹上应当"移动"，而从别的程序拖进来仍然是"复制"。
INTERNAL_MIME = "application/x-qt-explorer-items"


# ---------------------------------------------------------------- 主题

def _theme_path() -> str:
    """主题配置文件：%APPDATA%/QtExplorer/theme.json"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "QtExplorer")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return os.path.join(d, "theme.json")


def _state_path() -> str:
    """界面状态文件：%APPDATA%/QtExplorer/state.json

    记的是"上次打开在哪、用哪种显示模式"，跟主题分开存，
    互不影响（改一个不会把另一个冲掉）。
    """
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "QtExplorer")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return os.path.join(d, "state.json")


def load_state() -> dict:
    """读取上次的界面状态；读不到或坏了都当成空字典。"""
    import json
    try:
        with open(_state_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    """写界面状态（与已有内容合并，避免调用方只传一半字段就丢数据）。"""
    import json
    merged = load_state()
    merged.update(state or {})
    try:
        with open(_state_path(), "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def load_theme() -> str:
    """读取主题名，默认 light。"""
    import json
    try:
        with open(_theme_path(), encoding="utf-8") as f:
            v = json.load(f)
        return v.get("theme", "light")
    except (OSError, ValueError, AttributeError):
        return "light"


def save_theme(name: str) -> None:
    """保存主题名。"""
    import json
    try:
        with open(_theme_path(), "w", encoding="utf-8") as f:
            json.dump({"theme": name}, f)
    except OSError:
        pass


# 配色表：深浅两套。新增控件只需在这里加一个键，
# 不必维护两份完整样式表。
THEMES = {
    "light": {
        "bg": "#FFFFFF", "alt_bg": "#FAFAFA", "fg": "#37474F",
        "muted": "#90A4AE", "dim": "#607D8B", "faint": "#B0BEC5",
        "border": "#DDE3E9", "grid": "#EEEEEE", "border2": "#E0E0E0",
        "accent": "#1565C0", "accent_bg": "#BBDEFB",
        "hover": "#E3F2FD", "accent2": "#64B5F6",
        "sel_fg": "#0D47A1", "bar_bg": "#E3E7EA",
        "dir_fg": "#1565C0", "file_fg": "#546E7A",
    },
    "dark": {
        "bg": "#1E2429", "alt_bg": "#232A31", "fg": "#CFD8DC",
        "muted": "#7E8B94", "dim": "#90A4AE", "faint": "#5A666E",
        "border": "#333C44", "grid": "#2A3238", "border2": "#3A444C",
        "accent": "#64B5F6", "accent_bg": "#2C4A63",
        "hover": "#2A3540", "accent2": "#1976D2",
        "sel_fg": "#90CAF9", "bar_bg": "#333C44",
        "dir_fg": "#64B5F6", "file_fg": "#B0BEC5",
    },
}


def build_qss(c: dict) -> str:
    """由配色字典生成全局样式表。"""
    return f"""
    QWidget {{ background:{c['bg']}; color:{c['fg']}; font-size:13px; }}
    QListWidget, QTableWidget {{
        background:{c['bg']}; alternate-background-color:{c['alt_bg']}; }}
    QListWidget::item {{ color:{c['fg']}; }}
    QListWidget::item:selected, QTableWidget::item:selected {{
        background:{c['accent_bg']}; color:{c['sel_fg']}; }}
    QListWidget::item:hover {{ background:{c['hover']}; }}
    QTableWidget {{ gridline-color:{c['grid']}; }}
    QHeaderView::section {{
        background:{c['alt_bg']}; color:{c['dim']}; padding:6px; border:none;
        border-bottom:1px solid {c['border2']};
        border-right:1px solid {c['grid']}; }}
    QToolButton {{ color:{c['dim']}; background:transparent; border:none;
                  border-radius:6px; font-size:15px; }}
    QToolButton:hover {{ background:{c['hover']}; color:{c['accent']}; }}
    QToolButton:disabled {{ color:{c['faint']}; }}
    QLineEdit {{ background:{c['bg']}; color:{c['fg']};
                border:1px solid {c['border']}; border-radius:6px;
                padding:5px 8px; }}
    QLineEdit:focus {{ border:1px solid {c['accent2']}; }}
    QPushButton {{ background:{c['bg']}; color:{c['fg']};
                  border:1px solid {c['border']}; border-radius:6px;
                  padding:6px 12px; }}
    QPushButton:hover {{ background:{c['hover']};
                         border-color:{c['accent_bg']}; }}
    QDialogButtonBox QPushButton {{ min-width:72px; }}
    QMenu {{ background:{c['bg']}; border:1px solid {c['border2']};
             padding:4px; }}
    QMenu::item {{ padding:7px 24px 7px 12px; border-radius:4px; }}
    QMenu::item:selected {{ background:{c['hover']}; color:{c['accent']}; }}
    QMenu::separator {{ height:1px; background:{c['grid']};
                       margin:4px 8px; }}
    QStatusBar {{ background:{c['alt_bg']}; color:{c['muted']}; }}
    QProgressBar {{ border:1px solid {c['border2']}; border-radius:4px;
                   background:{c['bg']}; text-align:center;
                   color:{c['dim']}; }}
    QProgressBar::chunk {{ background:{c['accent2']}; border-radius:3px; }}
    QScrollBar:vertical {{ background:{c['alt_bg']}; width:10px; margin:0; }}
    QScrollBar:handle:vertical {{ background:{c['border2']};
                                 border-radius:5px; min-height:30px; }}
    QScrollBar:handle:vertical:hover {{ background:{c['muted']}; }}
    QScrollBar:add-line, QScrollBar:sub-line {{ height:0; width:0; }}
    QScrollBar:horizontal {{ background:{c['alt_bg']}; height:10px; }}
    QScrollBar:handle:horizontal {{ background:{c['border2']};
                                   border-radius:5px; min-width:30px; }}
    QScrollBar:add-page, QScrollBar:sub-page {{ background:transparent; }}
    QLabel {{ background:transparent; }}
    QToolTip {{ background:{c['alt_bg']}; color:{c['fg']};
                border:1px solid {c['border2']}; padding:4px 6px; }}
    QSplitter::handle {{ background:{c['grid']}; }}
    """

# 预览面板里直接显示缩略图的图片格式
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".ico"}

# ---------------------------------------------------------------- 自定义对话框

class NewFolderDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新建文件夹")
        self.setFixedWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 14)
        t = QLabel("文件夹名称")
        f = QLineEdit()
        f.selectAll()
        tip = QLabel("不能包含 \\ / : * ? \" < > |")
        tip.setStyleSheet("color:#90A4AE;font-size:11px;")
        lay.addWidget(t)
        lay.addWidget(f)
        lay.addWidget(tip)
        lay.addSpacing(6)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.field = f
        f.returnPressed.connect(self.accept)

    def text(self):
        t = self.field.text().strip()
        return t if t and not any(c in t for c in '\\/:*?"<>|') else None


class GoToDialog(QDialog):
    """转到指定路径。"""
    def __init__(self, current: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("转到")
        self.setFixedWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 14)
        quick = QHBoxLayout()
        loc = QStandardPaths.StandardLocation
        for label, path in (("桌面", QStandardPaths.writableLocation(loc.DesktopLocation)),
                            ("文档", QStandardPaths.writableLocation(loc.DocumentsLocation)),
                            ("下载", QStandardPaths.writableLocation(loc.DownloadLocation)),
                            ("图片", QStandardPaths.writableLocation(loc.PicturesLocation)),
                            ("主页", QDir.homePath())):
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFlat(True)
            b.setStyleSheet("color:#1565C0;")
            b.clicked.connect(lambda _, p=path: self.field.setText(p))
            quick.addWidget(b)
        quick.addStretch()
        lay.addLayout(quick)

        lay.addWidget(QLabel("路径"))
        self.field = QLineEdit(current)
        self.field.returnPressed.connect(self.accept)
        lay.addWidget(self.field)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.history: list[str] = []


class RenameDialog(QDialog):
    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("重命名")
        self.setFixedWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 14)
        lay.addWidget(QLabel("新名称"))
        self.field = QLineEdit(name)
        # 只选中主文件名，扩展名保留
        self.field.setSelection(0, len(name.rsplit(".", 1)[0]) if "." in name else len(name))
        self.field.returnPressed.connect(self.accept)
        lay.addWidget(self.field)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.field.selectAll()

    def text(self):
        return self.field.text().strip()


class PropertiesDialog(QDialog):
    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("属性")
        self.setFixedWidth(430)
        path = os.path.abspath(path)
        self.setWindowTitle(f"{os.path.basename(path) or path} 的属性")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(12)

        # 图标 + 名称
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(icon_for(path, os.path.isdir(path), 64).pixmap(64, 64))
        head.addWidget(icon)
        name_box = QVBoxLayout()
        name_lbl = QLabel(os.path.basename(path) or path)
        name_lbl.setStyleSheet("font-size:15px;font-weight:600;")
        name_box.addWidget(name_lbl)
        kind = "文件夹" if os.path.isdir(path) else f"{kind_of(path)}文件"
        name_box.addWidget(QLabel(f"类型: {kind}"))
        head.addLayout(name_box, 1)
        lay.addLayout(head)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color:#ECEFF1;")
        lay.addWidget(sep)

        rows = QVBoxLayout()
        rows.setSpacing(6)

        def add_row(k: str, v: str):
            h = QHBoxLayout()
            a = QLabel(k)
            a.setFixedWidth(90)
            a.setStyleSheet("color:#607D8B;")
            b = QLabel(v)
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            h.addWidget(a)
            h.addWidget(b, 1)
            rows.addLayout(h)

        try:
            st = os.stat(path)
            add_row("位置", os.path.dirname(path))
            add_row("大小", f"{human_size(st.st_size)}  ({st.st_size:,} 字节)")
            add_row("包含", _describe_count(path, os.path.isdir(path)))
            add_row("创建时间", datetime.fromtimestamp(st.st_ctime).strftime("%Y-%m-%d %H:%M:%S"))
            add_row("修改时间", datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"))
            add_row("访问时间", datetime.fromtimestamp(st.st_atime).strftime("%Y-%m-%d %H:%M:%S"))
            if os.path.isdir(path):
                add_row("权限", "rwx" if os.access(path, os.W_OK) else "只读")
            else:
                add_row("权限", oct(st.st_mode)[-3:])
        except OSError as e:
            add_row("错误", str(e))

        lay.addLayout(rows)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


class AboutDialog(QDialog):
    """关于对话框：显示版本、技术栈与仓库地址。"""

    REPO = "https://github.com/wangxi0525/pyside6-file-explorer"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setFixedWidth(420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 16)
        lay.setSpacing(14)

        head = QHBoxLayout()
        icon = QLabel()
        ico = resource_icon(96)
        if ico:
            icon.setPixmap(ico)
        head.addWidget(icon)
        col = QVBoxLayout()
        name = QLabel(APP_NAME)
        name.setStyleSheet("font-size:18px;font-weight:600;color:#37474F;")
        ver = QLabel(f"版本 {APP_VERSION}")
        ver.setStyleSheet("color:#78909C;")
        col.addWidget(name)
        col.addWidget(ver)
        head.addLayout(col, 1)
        lay.addLayout(head)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color:#ECEFF1;")
        lay.addWidget(sep)

        rows = QVBoxLayout()
        rows.setSpacing(7)

        def add_row(k: str, v: str):
            h = QHBoxLayout()
            a = QLabel(k)
            a.setFixedWidth(72)
            a.setStyleSheet("color:#607D8B;")
            b = QLabel(v)
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            h.addWidget(a)
            h.addWidget(b, 1)
            rows.addLayout(h)

        try:
            from PySide6 import __version__ as pyside_ver
        except Exception:
            pyside_ver = "unknown"
        add_row("技术栈", "Python + PySide6 (Qt 6)")
        add_row("PySide6", pyside_ver)
        add_row("授权", "MIT License")
        lay.addLayout(rows)

        repo = QLabel(
            f'<a href="{self.REPO}" style="color:#1565C0;">{self.REPO}</a>')
        repo.setOpenExternalLinks(True)
        repo.setWordWrap(True)
        repo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(repo)

        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


def _resource_dir() -> str:
    """定位随包资源目录，兼容源码运行与 PyInstaller 打包。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def resource_icon(size: int = 96):
    """读取应用图标，返回 QPixmap；找不到返回 None。"""
    path = os.path.join(_resource_dir(), "app_icon.ico")
    if not os.path.isfile(path):
        return None
    pm = QIcon(path).pixmap(size, size)
    return None if pm.isNull() else pm


def _describe_count(path: str, is_dir: bool) -> str:
    if not is_dir:
        return "1 个文件"
    try:
        f = d = 0
        for _, _, files in os.walk(path):
            f += len(files)
            d += 1
        return f"{d:,} 个文件夹, {f:,} 个文件"
    except OSError:
        return "无法统计"


# ---------------------------------------------------------------- 列表项 widget

class FileCard(QFrame):
    """大图标模式下的单个文件卡片。"""
    def __init__(self, name: str, path: str, is_dir: bool, parent=None):
        super().__init__(parent)
        self.path = path
        self.is_dir = is_dir
        self.setFixedSize(104, 116)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "FileCard{border-radius:8px;background:transparent;}"
            "FileCard:hover{background:#E3F2FD;}"
            "FileCard:selected{background:#BBDEFB;}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 8, 4, 6)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        ic = QLabel()
        ic.setPixmap(icon_for(path, is_dir, 48).pixmap(48, 48))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ic)

        txt = QLabel(name)
        txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt.setWordWrap(False)
        txt.setStyleSheet("font-size:12px;color:#37474F;")
        txt.setToolTip(path)
        # 超长名字中间省略
        f = txt.fontMetrics()
        if f.horizontalAdvance(name) > 92:
            while f.horizontalAdvance(name + "…") > 92 and len(name) > 4:
                name = name[:-1]
            txt.setText(name + "…")
        lay.addWidget(txt)
        lay.addStretch()


# ---------------------------------------------------------------- 预览扫描线程

class _PreviewScanner(QObject):
    """
    在后台线程里扫描预览目录。

    注意：request() 由 UI 线程调用，而本对象已 moveToThread 到后台线程，
    所以必须用 QMetaObject.invokeMethod 走队列，不能直接调用槽函数——
    直接调用会被 Qt 拒绝（对象不属于当前线程）。
    """

    result = Signal(str, object)     # path, PreviewInfo

    def __init__(self, show_hidden: bool = False):
        super().__init__()
        self._show_hidden = show_hidden
        self._queue: list[str] = []
        self._busy = False

    def set_show_hidden(self, flag: bool):
        """UI 线程调用，同样要排队到后台线程。"""
        QMetaObject.invokeMethod(self, "_set_hidden",
                                 Qt.ConnectionType.QueuedConnection,
                                 Q_ARG(bool, flag))

    @Slot(bool)
    def _set_hidden(self, flag: bool):
        self._show_hidden = flag

    def request(self, path: str):
        """UI 线程调用：排队到后台线程执行。"""
        QMetaObject.invokeMethod(self, "_enqueue", Qt.ConnectionType.QueuedConnection,
                                 Q_ARG(str, path))

    def cancel(self):
        QMetaObject.invokeMethod(self, "_clear", Qt.ConnectionType.QueuedConnection)

    @Slot(str)
    def _enqueue(self, path: str):
        # 连续点击时只保留最新一个请求，前面的作废
        self._queue = [path]
        self._pump()

    @Slot()
    def _clear(self):
        self._queue.clear()

    @Slot()
    def _pump(self):
        if self._busy or not self._queue:
            return
        path = self._queue.pop(0)
        self._busy = True
        try:
            info = scan_preview(path, show_hidden=self._show_hidden)
        except Exception as e:                       # 兜底，别让线程死掉
            info = PreviewInfo(path=path, error=str(e))
        self._busy = False
        self.result.emit(path, info)
        if self._queue:                # 期间又来了新请求
            self._pump()


# ---------------------------------------------------------------- 预览面板

def _small_icon(path: str, is_dir: bool, size: int = 16) -> QPixmap:
    """
    预览面板用的小图标。先按 4 倍尺寸绘制再平滑缩下来，
    直接按目标尺寸画会丢失细节（尤其文件图标里的色块和折角）。
    """
    pm = icon_for(path, is_dir, size * 4).pixmap(size * 4, size * 4)
    if pm.isNull():
        return pm
    return pm.scaled(size, size,
                     Qt.AspectRatioMode.KeepAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)


class EntryRow(QWidget):
    """
    预览面板里的一行：图标 + 名称 + 右侧大小。

    整行都是交互区域（不只文字），行为与资源管理器一致：
    悬停显示浅蓝底，单击选中并高亮，双击才打开。
    单击就打开在浏览时会误触——手扫过列表就弹出程序，很烦人。
    """

    doubleClicked = Signal(str)
    clicked = Signal(str)

    # -- 批量 tooltip 抑制 --------------------------------------------------
    # 预览重绘时会一次性给几十个条目 setToolTip。如果鼠标正好悬在某个条目
    # 上，Qt 会认为"提示内容变了"，于是把 tooltip 窗口重建一次 —— 每个条目
    # 一个，屏幕上一连串 136x50 的小黑窗一闪而过（用户反馈的"小黑窗"）。
    # 批量改动期间先压住，整批结束后只生效一次。
    _tip_batch = 0

    @classmethod
    def begin_tip_batch(cls):
        cls._tip_batch += 1

    @classmethod
    def end_tip_batch(cls):
        cls._tip_batch = max(0, cls._tip_batch - 1)

    def __init__(self, icon: QPixmap, text: str, tail: str = "",
                 color: str = "#546E7A", size: int = 11,
                 tooltip: str = "", path: str = "", is_dir: bool = False,
                 parent=None):
        super().__init__(parent)
        self.path = path
        self.is_dir_row = is_dir
        self._hover = False
        self._selected = False
        self._loading = False
        self._pending_tip = tooltip

        h = QHBoxLayout(self)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(5)

        # 注意：三个 QLabel 必须显式以 self 为父对象。
        # 无参 QLabel() 是一个【没有父对象的顶层窗口】，此时只要调用
        # setVisible(True) 或在真正布局前被 show()，屏幕上就会闪出一个
        # 独立小窗 —— 这正是"点文件夹时闪小黑窗"的根源（预览面板一次
        # 最多铺 30 行，于是连闪 30 次）。父对象在构造时给，永绝后患。
        self.ic = QLabel(self)
        if not icon.isNull():
            self.ic.setPixmap(icon)
        self.ic.setFixedSize(16, 16)
        self.ic.setStyleSheet("background:transparent;")
        h.addWidget(self.ic, 0, Qt.AlignmentFlag.AlignVCenter)

        self.name = QLabel(text, self)
        self.name.setStyleSheet(
            f"background:transparent;color:{color};font-size:{size}px;")
        # 过长时省略而不是撑破布局
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored,
                                QSizePolicy.Policy.Preferred)
        h.addWidget(self.name, 1)

        self.tail = QLabel(tail, self)
        self.tail.setStyleSheet(
            "background:transparent;color:#B0BEC5;font-size:10px;")
        self.tail.setSizePolicy(QSizePolicy.Policy.Fixed,
                                QSizePolicy.Policy.Preferred)
        h.addWidget(self.tail, 0)
        # 有了父对象（且已入布局）之后，再决定它看不看得见
        self.tail.setVisible(bool(tail))

        if path:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        self.set_loading(True)      # 先进入加载态，扫描完成才给 tooltip

        # 记下基础字号，重绘样式时要用
        self._size = size
        self._base_color = color

    # 整行接管鼠标事件，这样文字和图标外的空白处也能响应
    def mousePressEvent(self, e):
        if self.path:
            self.clicked.emit(self.path)
            self.set_selected(True)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.path:
            self.doubleClicked.emit(self.path)
        super().mouseDoubleClickEvent(e)

    def enterEvent(self, e):
        self._hover = True
        self._restyle()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self._restyle()
        super().leaveEvent(e)

    def _bg(self) -> str:
        if self._selected:
            return "#BBDEFB"
        if self._hover:
            return "#E3F2FD"
        return "transparent"

    def _restyle(self):
        if not self.path:
            return
        bg = self._bg()
        col = "#0D47A1" if self._selected else self._base_color
        self.ic.setStyleSheet(f"background:{bg};")
        self.name.setStyleSheet(
            f"background:{bg};color:{col};font-size:{self._size}px;")
        self.tail.setStyleSheet(
            f"background:{bg};color:#90A4AE;font-size:10px;")

    def set_selected(self, on: bool):
        self._selected = on
        self._restyle()

    def set_loading(self, loading: bool):
        """
        加载态。

        扫描进行中先不给 tooltip：后台扫描一有结果就重建整组 widget，
        鼠标恰好悬在上面时 tooltip 会反复弹出/消失，看起来就是不断
        闪现的小黑框。渲染完成后再 set_loading(False) 补上。
        """
        self._loading = loading
        if loading:
            self._tip = ""
            if not EntryRow._tip_batch:
                self.setToolTip("")
        else:
            tip = getattr(self, "_pending_tip", "")
            # 批量期间不逐个下发：每次 setToolTip 都可能让 Qt 重建
            # tooltip 窗口，鼠标悬停时就是那串一闪而过的小黑窗。
            if not EntryRow._tip_batch:
                self.setToolTip(tip)

    def set_tooltip(self, tip: str):
        """记录完整 tooltip；若仍在加载态则等加载完再生效。"""
        self._pending_tip = tip
        if not getattr(self, "_loading", False) and not EntryRow._tip_batch:
            self.setToolTip(tip)

    def flush_tooltip(self):
        """批量结束后把挂起的 tooltip 一次落地。"""
        if getattr(self, "_loading", False):
            return
        self.setToolTip(getattr(self, "_pending_tip", ""))

    def apply_theme(self, c: dict):
        """按主题重刷配色（内联样式优先级高于全局 qss，必须逐个设置）。"""
        self._base_color = c["accent"] if self.is_dir_row else c["file_fg"]
        self._restyle()

    def set_active(self, on: bool):
        """兼容旧的选中联动接口。"""
        self.set_selected(on)


class FullscreenBar(QWidget):
    """全屏播放的控制条：**独立置顶窗口**。

    为什么不做成 FullscreenVideo 的子控件——QVideoWidget 在 Windows 上是原生
    视频表面，兄弟控件画上去会被盖住（widget.grab() 能看到，屏幕上看不到）。
    单独开一个置顶小窗，才能稳稳浮在画面上。
    """

    def __init__(self, fs: "FullscreenVideo"):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._fs = fs

        self.frame = QFrame(self)
        self.frame.setObjectName("fsBar")
        self.frame.setStyleSheet(
            "QFrame#fsBar{background:rgba(18,22,28,225);border-radius:12px;}"
            "QToolButton{border:none;background:transparent;color:#FFFFFF;"
            "border-radius:8px;}"
            "QToolButton:hover{background:rgba(255,255,255,38);}"
            "QLabel{color:rgba(255,255,255,230);font-size:12px;}"
            "QSlider::groove:horizontal{height:4px;background:rgba(255,255,255,70);"
            "border-radius:2px;}"
            "QSlider::sub-page:horizontal{background:#4FC3F7;border-radius:2px;}"
            "QSlider::handle:horizontal{width:12px;height:12px;margin:-4px 0;"
            "border-radius:6px;background:#FFFFFF;}")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.frame)
        row = QHBoxLayout(self.frame)
        row.setContentsMargins(12, 6, 10, 6)
        row.setSpacing(8)

        self.btn_play = QToolButton(self.frame)
        self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
        self.btn_play.setIconSize(QSize(16, 16))
        self.btn_play.setFixedSize(28, 28)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.clicked.connect(fs.toggle_play)
        row.addWidget(self.btn_play)

        self.time = QLabel("00:00 / 00:00", self.frame)
        row.addWidget(self.time)

        self.seek = QSlider(Qt.Orientation.Horizontal, self.frame)
        self.seek.setRange(0, 0)
        self.seek.setCursor(Qt.CursorShape.PointingHandCursor)
        self.seek.sliderPressed.connect(lambda: setattr(fs, "_seeking", True))
        self.seek.sliderReleased.connect(fs._on_seek_released)
        self.seek.sliderMoved.connect(fs._on_seek_moved)
        row.addWidget(self.seek, 1)

        self.btn_exit = QToolButton(self.frame)
        self.btn_exit.setIcon(self.style().standardIcon(
            QStyle.StandardPixmap.SP_TitleBarCloseButton))
        self.btn_exit.setIconSize(QSize(14, 14))
        self.btn_exit.setToolTip("退出全屏 (Esc)")
        self.btn_exit.setFixedSize(28, 28)
        self.btn_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit.clicked.connect(fs.close)
        row.addWidget(self.btn_exit)

        # 高度必须写死：不设的话顶层窗口会按默认 640x480 铺开，
        # 控制条就变成一大块黑框（之前就是漏在了 mouseMoveEvent 里没执行）
        self.BAR_H = 44
        self.setFixedHeight(self.BAR_H)
        self.frame.setFixedHeight(self.BAR_H)
        self.setMouseTracking(True)
        self.frame.setMouseTracking(True)
        self.seek.setFixedHeight(18)

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt API)
        # 鼠标在控制条上就别收起
        self._fs._hide_timer.start()
        super().mouseMoveEvent(event)


class FullscreenVideo(QWidget):
    """全屏播放窗口：视频铺满，鼠标移到下方时浮出控制条。

    控制条是独立的置顶窗口（见 FullscreenBar），带播放/暂停、进度条、
    时间和退出；鼠标静止 2.5 秒后自动收起，动一下就再出来。
    """

    closed = Signal()
    BAR_HIDE_MS = 2500
    BAR_TRIGGER = 90        # 鼠标进到屏幕底部 90px 内才浮出控制条

    def __init__(self, player=None, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("全屏播放")
        self.setStyleSheet("background:#000000;")
        self.setCursor(Qt.CursorShape.ArrowCursor)      # 指针别藏，用户会找不到
        self._player = player
        self._seeking = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.video = QVideoWidget(self)
        self.video.setStyleSheet("background:#000000;")
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Expanding)
        self.video.setMinimumSize(1, 1)
        self.video.setMouseTracking(True)
        self.video.installEventFilter(self)
        lay.addWidget(self.video, 1)

        self.bar = FullscreenBar(self)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.BAR_HIDE_MS)
        self._hide_timer.timeout.connect(self._hide_bar)

        # 直接盯着光标位置：QVideoWidget 是原生视频表面，MouseMove 事件
        # 不一定能稳定交到 Qt 手里，靠事件驱动会出现"移到底部没反应"
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(150)
        self._cursor_timer.timeout.connect(self._poll_cursor)

        # 回调存成属性：关窗口时要精确断开，不能用 disconnect() 一把抓
        # （播放器是共享的，全断会把预览窗格自己的连接也砍掉）
        self._cb_state = lambda *_: self._sync_state()
        self._cb_dur = lambda *_: self._on_position(0)
        if player is not None:
            player.playbackStateChanged.connect(self._cb_state)
            player.positionChanged.connect(self._on_position)
            player.durationChanged.connect(self._cb_dur)
        self._sync_state()

    # ------------------------------------------------------------ 控制条
    def _place_bar(self) -> None:
        g = self.geometry()
        w = max(320, min(g.width() - 36, 1000))
        # 抬高一点：全屏时任务栏仍在最上层，贴着底边会被它压住
        bh = getattr(self.bar, "BAR_H", 44)
        self.bar.setGeometry(g.left() + (g.width() - w) // 2,
                             g.top() + g.height() - bh - 64, w, bh)

    def _show_bar(self) -> None:
        self._place_bar()
        self.bar.show()
        self.bar.raise_()
        self._hide_timer.start()

    def _hide_bar(self) -> None:
        if self._seeking:
            self._hide_timer.start()
            return
        self.bar.hide()

    # ------------------------------------------------------------ 播放控制
    def toggle_play(self) -> None:
        p = self._player
        if p is None:
            return
        if p.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            p.pause()
        else:
            p.play()
        self._sync_state()
        self._show_bar()

    def _sync_state(self) -> None:
        try:
            self._sync_state_impl()
        except RuntimeError:
            pass

    def _sync_state_impl(self) -> None:
        p = self._player
        playing = (p is not None
                   and p.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        self.bar.btn_play.setIcon(self.style().standardIcon(
            QStyle.StandardPixmap.SP_MediaPause if playing
            else QStyle.StandardPixmap.SP_MediaPlay))

    def _on_position(self, pos: int) -> None:
        p = self._player
        if p is None:
            return
        dur = p.duration()
        if not self._seeking:
            self.bar.seek.setRange(0, max(0, dur))
            self.bar.seek.setValue(max(0, p.position()))
        self.bar.time.setText(f"{self._fmt(p.position())} / {self._fmt(dur)}")

    def _on_seek_moved(self, val: int) -> None:
        dur = self._player.duration() if self._player else 0
        self.bar.time.setText(f"{self._fmt(val)} / {self._fmt(dur)}")

    def _on_seek_released(self) -> None:
        self._seeking = False
        if self._player is not None:
            self._player.setPosition(self.bar.seek.value())
        self._hide_timer.start()

    @staticmethod
    def _fmt(ms: int) -> str:
        ms = max(0, int(ms or 0))
        sec, ms = divmod(ms, 1000)
        m, sec = divmod(sec, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

    # ------------------------------------------------------------ 事件
    def _poll_cursor(self) -> None:
        """每 150ms 看一次光标：贴到底边就把控制条亮出来。"""
        if self.near_bottom():
            self._show_bar()

    def near_bottom(self, global_pos=None) -> bool:
        """鼠标是不是已经移到底边附近（靠近才浮出控制条，扫过画面不打扰）。"""
        pos = global_pos if global_pos is not None else QCursor.pos()
        scr = (QGuiApplication.screenAt(pos)
               or QGuiApplication.primaryScreen())
        if scr is None:
            return False
        return (scr.geometry().bottom() - pos.y()) <= self.BAR_TRIGGER

    def eventFilter(self, obj, event):  # noqa: N802 (Qt API)
        if obj is self.video:
            if event.type() == QEvent.Type.MouseMove:
                if self.near_bottom(event.globalPosition().toPoint()):
                    self._show_bar()
            elif event.type() == QEvent.Type.MouseButtonDblClick:
                self.close()
                return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        if self.bar.isVisible():
            self._place_bar()

    def showEvent(self, event):  # noqa: N802 (Qt API)
        super().showEvent(event)
        # 进全屏先把控制条亮出来，省得用户不知道有哪些操作
        QTimer.singleShot(120, self._show_bar)
        self._cursor_timer.start()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt API)
        if self.near_bottom(event.globalPosition().toPoint()):
            self._show_bar()
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):  # noqa: N802 (Qt API)
        key = event.key()
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            self.close()
        elif key == Qt.Key.Key_Space:
            self.toggle_play()
        elif key == Qt.Key.Key_Left and self._player is not None:
            self._player.setPosition(max(0, self._player.position() - 5000))
            self._show_bar()
        elif key == Qt.Key.Key_Right and self._player is not None:
            self._player.setPosition(self._player.position() + 5000)
            self._show_bar()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):  # noqa: N802 (Qt API)
        # 播放器是共用的，窗口关掉后它还在跑，必须断开这些回调，
        # 否则会抛 "Internal C++ object (FullscreenVideo) already deleted"
        p = self._player
        if p is not None:
            for sig, slot in ((p.playbackStateChanged, getattr(self, "_cb_state", None)),
                              (p.positionChanged, self._on_position),
                              (p.durationChanged, getattr(self, "_cb_dur", None))):
                try:
                    if slot is not None:
                        sig.disconnect(slot)
                except Exception:
                    pass
        self._cursor_timer.stop()
        self.bar.close()
        self.unsetCursor()
        self.closed.emit()
        super().closeEvent(event)


class EdgeTriangle(QToolButton):
    """列表与预览之间的折叠把手：一个小三角。

    列表被预览挤窄时，点它可以整块收起来（只剩这条三角），再点又展开。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("收起 / 展开文件列表")
        self._collapsed = False
        self._hover = False
        self.setStyleSheet("QToolButton{border:none;background:transparent;}")

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed != self._collapsed:
            self._collapsed = collapsed
            self.setToolTip("展开文件列表" if collapsed else "收起文件列表")
            self.update()

    def enterEvent(self, event):  # noqa: N802 (Qt API)
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802 (Qt API)
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.rect()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(90, 104, 130, 70 if self._hover else 40))
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 6, 6)

        # 三角形：收起时朝右(展开)，展开时朝左(收起)
        cy = r.center().y()
        s = 5.0
        path = QPainterPath()
        if self._collapsed:
            path.moveTo(r.center().x() - s * 0.6, cy - s)
            path.lineTo(r.center().x() + s * 0.9, cy)
            path.lineTo(r.center().x() - s * 0.6, cy + s)
        else:
            path.moveTo(r.center().x() + s * 0.6, cy - s)
            path.lineTo(r.center().x() - s * 0.9, cy)
            path.lineTo(r.center().x() + s * 0.6, cy + s)
        path.closeSubpath()
        # 三角本身要够深：浅色主题下浅灰几乎看不见
        p.setBrush(QColor(58, 72, 96, 245 if self._hover else 215))
        p.drawPath(path)
        p.end()


class PreviewPane(QFrame):
    fullscreen_changed = Signal(bool)     # 进出全屏，给悬浮球躲一躲
    """
    预览窗格：选中文件夹时在右侧显示其下级内容。
    选中文件时则显示文件的基本信息。
    """

    # 预览面板里点击子文件夹 -> 主窗口导航过去
    _open_requested = Signal(str)
    # 媒体播完 -> 主窗口决定要不要自动播下一个
    mediaEnded = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("preview")
        self.setMinimumWidth(190)
        self.setStyleSheet(
            "QFrame#preview{background:#FAFAFA;border-left:1px solid #E0E0E0;}"
            "QLabel{background:transparent;}")

        self.path = None
        self._last_rendered = None     # 上次渲染的指纹，用于跳过重复渲染
        self._pending = None
        # 大目录扫描放后台线程，避免点一下就卡住
        self._busy = False

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # 顶部：标题 + 刷新按钮
        head = QFrame()
        head.setFixedHeight(32)
        head.setStyleSheet(
            "QFrame{background:#FFFFFF;border-bottom:1px solid #EEEEEE;}")
        self._head_frame = head          # 主题切换时要重刷（夜间模式下这里
                                         # 若保持白底，预览面板就会"花"）
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 4, 6, 4)
        self.title = QLabel("预览")
        self.title.setStyleSheet(
            "font-weight:600;color:#607D8B;background:transparent;")
        hl.addWidget(self.title)
        hl.addStretch()
        self.btn_goto = QToolButton()
        self.btn_goto.setIcon(QIcon(_arrow_pixmap("refresh", 15, "#78909C")))
        self.btn_goto.setFixedSize(24, 24)
        self.btn_goto.setToolTip("进入该文件夹")
        self.btn_goto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_goto.clicked.connect(self.goto)
        hl.addWidget(self.btn_goto)
        v.addWidget(head)

        # 滚动内容区
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("background:#FAFAFA;")
        self.body = QWidget()
        self.body.setStyleSheet("background:#FAFAFA;")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 10, 12, 12)
        self.body_layout.setSpacing(6)
        self.scroll.setWidget(self.body)
        v.addWidget(self.scroll, 1)

        # 空状态提示
        self.hint = QLabel("预览窗格\n\n在左侧点选一个文件夹\n这里会显示它的下级内容")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(
            "color:#90A4AE;background:#FAFAFA;font-size:12px;"
            "padding:0 14px;border:1px dashed #CFD8DC;border-radius:6px;")
        v.addWidget(self.hint, 1)
        self.scroll.setVisible(False)

        # ---- 文本文档预览（自带滚动，不套在外层 scroll 里）----
        self.text_panel = QWidget()
        tp = QVBoxLayout(self.text_panel)
        tp.setContentsMargins(10, 8, 10, 10)
        tp.setSpacing(6)
        self.text_meta = QLabel("")
        self.text_meta.setWordWrap(True)
        tp.addWidget(self.text_meta)
        self.text_view = QPlainTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text_view.setFrameShape(QFrame.Shape.NoFrame)
        mono = QFont("Consolas")
        mono.setPointSizeF(9.5)
        self.text_view.setFont(mono)
        tp.addWidget(self.text_view, 1)
        self.text_panel.setVisible(False)
        v.addWidget(self.text_panel, 1)

        # ---- 视频 / 音频预览 ----
        self.media_panel = QWidget()
        mp = QVBoxLayout(self.media_panel)
        mp.setContentsMargins(10, 10, 10, 10)
        mp.setSpacing(8)

        # 视频区：QVideoWidget 自己不画样式表背景（空闲时是白的），
        # 所以用一页"黑底占位 + 大播放符号"，真播放时再切到画面
        self.stage = QStackedWidget()
        self.stage.setMinimumHeight(140)
        self.stage_hint = QLabel("\u25b6\n点击播放")
        self.stage_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stage_hint.setStyleSheet(
            "background:#111418;color:#E0E6ED;font-size:22px;")
        self.stage.addWidget(self.stage_hint)

        self.video_widget = None
        if MEDIA_OK:
            self.video_widget = QVideoWidget()
            self.stage.addWidget(self.video_widget)
        mp.addWidget(self.stage, 1)      # 视频吃掉剩余高度

        self.audio_art = QLabel()
        self.audio_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.audio_art.setFixedHeight(100)
        mp.addWidget(self.audio_art, 0)

        self.media_name = QLabel("")
        self.media_name.setWordWrap(True)
        mp.addWidget(self.media_name)

        self.media_hint = QLabel("")
        self.media_hint.setWordWrap(True)
        self.media_hint.setVisible(False)
        mp.addWidget(self.media_hint)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.btn_play = QToolButton()
        self.btn_play.setText("\u25b6")
        self.btn_play.setFixedSize(26, 26)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.clicked.connect(self._toggle_play)
        bar.addWidget(self.btn_play)
        self.btn_full = QToolButton()
        self.btn_full.setText("\u26f6")          # ⛶
        self.btn_full.setFixedSize(26, 26)
        self.btn_full.setToolTip("全屏播放 (Esc 退出)")
        self.btn_full.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_full.clicked.connect(self.enter_fullscreen)
        self.btn_full.setVisible(False)          # 只有视频才显示
        bar.addWidget(self.btn_full)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.sliderPressed.connect(self._on_seek_press)
        self.seek.sliderReleased.connect(self._on_seek_release)
        bar.addWidget(self.seek, 1)
        mp.addLayout(bar)

        self.time_label = QLabel("00:00 / 00:00")
        mp.addWidget(self.time_label)

        self.chk_auto_next = QCheckBox("播完自动播下一个")
        self.chk_auto_next.setChecked(True)
        self.chk_auto_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_next.setToolTip(
            "播放结束后，自动选中并播放列表里的下一个视频 / 音频")
        self.chk_auto_next.toggled.connect(self._on_auto_next_toggled)
        mp.addWidget(self.chk_auto_next)

        self.btn_external = QPushButton("用系统播放器打开")
        self.btn_external.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_external.clicked.connect(self._open_external)
        self.btn_external.setVisible(False)
        mp.addWidget(self.btn_external)

        self._media_tail = QWidget()
        mp.addWidget(self._media_tail, 1)

        self.media_panel.setVisible(False)
        v.addWidget(self.media_panel, 1)

        self._player = None
        self._audio = None
        self._seeking = False
        self._media_size = ""
        self._media_mode = "video"
        self._warming = False       # 正在静音预热第一帧
        self._fs: "FullscreenVideo | None" = None   # 全屏窗口
        self._resume_from_zero = False   # 封面不是第 0 帧，播放前要回跳
        self.auto_next = True

        self.show_placeholder()

    # ---- 占位状态 ----
    def apply_theme(self, c: dict):
        """按主题刷新预览面板自身与内部文字。"""
        self._c = c
        self.setStyleSheet(
            f"QFrame{{background:{c['bg']};border-left:1px solid {c['grid']};}}")
        # 标题条 / 滚动区 / 内容体的底色当初写死了浅色，不重刷的话
        # 夜间模式下预览面板会出现"上半截白、下半截黑"的花屏效果
        self._head_frame.setStyleSheet(
            "QFrame{background:%s;border-bottom:1px solid %s;}"
            % (c["bg"], c["grid"]))
        self.scroll.setStyleSheet("background:%s;" % c["bg"])
        self.body.setStyleSheet("background:%s;" % c["bg"])
        self.title.setStyleSheet(
            f"background:transparent;color:{c['dim']};font-size:11px;")
        self.hint.setStyleSheet(
            f"color:{c['muted']};background:{c['bg']};font-size:12px;"
            f"padding:0 14px;border:1px dashed {c['border2']};border-radius:6px;")
        # 刷新按钮的线条图标按新主题重画（原色 #78909C 在深底上偏暗）
        self.btn_goto.setIcon(QIcon(_arrow_pixmap("refresh", 15, c["dim"])))
        for r in self.body.findChildren(EntryRow):
            r.apply_theme(c)
        # 文本 / 媒体预览的配色（写死浅色的话夜间会突兀）
        self.text_meta.setStyleSheet(
            f"color:{c['muted']};background:transparent;font-size:11px;")
        self.text_view.setStyleSheet(
            f"QPlainTextEdit{{background:{c['bg']};color:{c['fg']};border:none;"
            f"selection-background-color:{c['accent_bg']};"
            f"selection-color:{c['sel_fg']};}}")
        self.text_panel.setStyleSheet(f"background:{c['bg']};")
        self.media_panel.setStyleSheet(f"background:{c['bg']};")
        self.media_name.setStyleSheet(
            f"color:{c['fg']};background:transparent;font-size:12px;"
            f"font-weight:600;")
        self.media_hint.setStyleSheet(
            f"color:{c['muted']};background:transparent;font-size:11px;")
        self.time_label.setStyleSheet(
            f"color:{c['dim']};background:transparent;font-size:11px;")
        self.audio_art.setStyleSheet("background:transparent;")
        self.btn_play.setStyleSheet(
            f"QToolButton{{border:none;background:{c['hover']};border-radius:13px;"
            f"color:{c['fg']};font-size:12px;}}"
            f"QToolButton:hover{{background:{c['accent_bg']};color:{c['sel_fg']};}}")
        self.btn_full.setStyleSheet(
            f"QToolButton{{border:none;background:{c['hover']};border-radius:13px;"
            f"color:{c['fg']};font-size:12px;}}"
            f"QToolButton:hover{{background:{c['accent_bg']};color:{c['sel_fg']};}}")
        self.btn_external.setStyleSheet(
            f"QPushButton{{border:1px solid {c['border']};background:{c['alt_bg']};"
            f"color:{c['fg']};border-radius:5px;padding:4px 8px;font-size:11px;}}"
            f"QPushButton:hover{{background:{c['hover']};}}")
        self.chk_auto_next.setStyleSheet(
            f"QCheckBox{{color:{c['muted']};background:transparent;font-size:11px;}}"
            f"QCheckBox::indicator{{width:12px;height:12px;}}")
        self.seek.setStyleSheet(
            f"QSlider::groove:horizontal{{height:4px;background:{c['grid']};"
            f"border-radius:2px;}}"
            f"QSlider::handle:horizontal{{width:10px;height:10px;margin:-4px 0;"
            f"border-radius:5px;background:{c['accent2']};}}"
            f"QSlider::sub-page:horizontal{{background:{c['accent']};"
            f"border-radius:2px;}}")

    def show_placeholder(self, text: str = None):
        self.scroll.setVisible(False)
        self.hint.setVisible(True)
        self.text_panel.setVisible(False)
        self.media_panel.setVisible(False)
        self.stop_media()
        self._last_rendered = None      # 清掉指纹，允许下次重新渲染
        if text:
            self.hint.setText(text)
        self.title.setText("预览")
        self.btn_goto.setEnabled(False)

    # ---- 渲染 ----
    def _clear(self):
        # 先把可能正挂着的 tooltip 收掉：下一步会删掉鼠标底下的控件，
        # 控件一没，Qt 会把气泡窗口跟着销毁/重建，表现为闪一下。
        QToolTip.hideText()
        # 文本/媒体两块默认收起，各自的 show_* 会按需打开
        self.text_panel.setVisible(False)
        self.media_panel.setVisible(False)
        self.stop_media()
        while self.body_layout.count():
            it = self.body_layout.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _row(self, text: str, bold: bool = False, color: str = "#37474F",
             size: int = 12, icon_pm=None):
        lab = QLabel(text)
        if bold:
            f = lab.font()
            f.setBold(True)
            lab.setFont(f)
        lab.setStyleSheet(
            f"background:transparent;color:{color};font-size:{size}px;")
        lab.setWordWrap(True)
        self.body_layout.addWidget(lab)
        return lab

    def _divider(self):
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:#E8E8E8;border:none;")
        self.body_layout.addWidget(line)

    def _entry_row(self, icon: QPixmap, text: str, tail: str = "",
                   color: str = "#546E7A", size: int = 11,
                   indent: int = 0, tooltip: str = "", path: str = "",
                   is_dir: bool = False):
        """预览面板里的一行：图标 + 名称 + 右侧附加信息。整行可点。"""
        row = EntryRow(icon, text, tail=tail, color=color, size=size,
                       tooltip=tooltip, path=path, is_dir=is_dir)
        if path:
            row.doubleClicked.connect(self._on_entry_double_clicked)
            row.clicked.connect(self._on_entry_selected)
        self.body_layout.addWidget(row)
        return row

    def _finish_loading(self):
        """
        整组条目渲染完毕，统一解除加载态并补上 tooltip。

        批量期间先用 begin/end_tip_batch 压住 tooltip 下发：否则鼠标
        恰好悬在某个条目上时，几十次 setToolTip 会让 Qt 反复重建 tooltip
        窗口，屏幕上就是一串一闪而过的小黑窗。整批结束后只落地一次。
        """
        EntryRow.begin_tip_batch()
        try:
            rows = self.body.findChildren(EntryRow)
            for r in rows:
                r.set_loading(False)
        finally:
            EntryRow.end_tip_batch()
        # 整批结束，一次性生效
        for r in self.body.findChildren(EntryRow):
            r.flush_tooltip()

    def _on_entry_selected(self, path: str):
        """单击只选中：同组内取消其它行，保证同时只有一行高亮。"""
        for r in self.body.findChildren(EntryRow):
            r.set_selected(r.path == path)

    def _on_entry_double_clicked(self, path: str):
        """双击打开：目录进入，文件用系统默认程序打开。"""
        if os.path.isdir(path):
            self._open_requested.emit(path)
        else:
            open_in_explorer(path)

    def show_folder(self, path: str, info):
        """渲染文件夹预览。"""
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(True)
        self.btn_goto.setEnabled(True)

        name = os.path.basename(path.rstrip("\\/")) or path
        self.title.setText(f"预览 · {name}"[:30])
        self._row(name, bold=True, size=13)

        if info.error:
            self._row(f"无法读取\n{info.error}", color="#EF5350")
            return

        # 概要
        self._row(f"{info.dir_count} 个文件夹")
        self._row(f"{info.file_count} 个文件")
        self._row(f"本层大小 {human_size(info.total_size)}")
        if info.dir_count:
            deep = info.deep_bytes if info.deep_files else 0
            txt = f"含下级共 {info.deep_files:,} 个文件"
            if deep:
                txt += f" · {human_size(deep)}"
            if info.deep_truncated:
                txt += "（统计已截断）"
            self._row(txt, color="#78909C", size=11)

        self._divider()

        # 子文件夹
        if info.dirs:
            self._row("文件夹", bold=True, color="#607D8B", size=11)
            for dname, dpath in info.dirs[:30]:
                self._entry_row(
                    _small_icon(dpath, True), dname,
                    color="#1565C0", size=12,
                    tooltip=dpath, path=dpath, is_dir=True)   # 点击进入该文件夹
            if len(info.dirs) > 30:
                self._row(f"  …… 另有 {len(info.dirs) - 30} 个",
                          color="#B0BEC5", size=11)

        # 文件
        if info.files:
            if info.dirs:
                self._divider()
            self._row("文件", bold=True, color="#607D8B", size=11)
            for fname, size, mt in info.files[:30]:
                full = os.path.join(path, fname)
                self._entry_row(
                    _small_icon(full, False), fname,
                    tail=human_size(size), color="#546E7A", size=11,
                    # 点击用系统默认程序打开
                    tooltip=f"{full}\n{human_size(size)}  "
                            f"{datetime.fromtimestamp(mt):%Y-%m-%d %H:%M}",
                    path=full, is_dir=False)
            if len(info.files) > 30:
                self._row(f"  …… 另有 {len(info.files) - 30} 个",
                          color="#B0BEC5", size=11)

        if info.truncated:
            self._row("（内容过多，仅显示部分）", color="#FF7043", size=11)

        if not info.dirs and not info.files:
            self._row("空文件夹", color="#B0BEC5")

        self.body_layout.addStretch()
        # 渲染完成，整组条目解除加载态，这时才允许 tooltip 弹出
        self._finish_loading()

    def show_loading(self, path: str = ""):
        """扫描进行中的占位，避免面板空白让人以为没反应。"""
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(True)
        self.title.setText("预览 · 读取中")
        self.btn_goto.setEnabled(False)
        self._row("正在读取…", color="#90A4AE", size=11)

    def show_file(self, path: str):
        """渲染文件信息预览。"""
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(True)
        self.btn_goto.setEnabled(False)

        name = os.path.basename(path)
        self.title.setText("预览 · 文件")
        self._row(name, bold=True, size=13)
        self._divider()

        try:
            st = os.stat(path)
        except OSError as e:
            self._row(f"无法读取\n{e}", color="#EF5350")
            return

        self._row(f"类型  {kind_of(name)}文件", color="#607D8B", size=11)
        self._row(f"大小  {human_size(st.st_size)}")
        self._row(f"      {st.st_size:,} 字节", color="#B0BEC5", size=10)
        self._divider()
        self._row("修改  " + datetime.fromtimestamp(st.st_mtime)
                  .strftime("%Y-%m-%d %H:%M"), color="#607D8B", size=11)
        self._row("创建  " + datetime.fromtimestamp(st.st_ctime)
                  .strftime("%Y-%m-%d %H:%M"), color="#607D8B", size=11)
        self.body_layout.addStretch()

    def show_image(self, path: str):
        """图片直接显示缩略图，命中「预览」这个词的最有用场景。"""
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(True)
        self.btn_goto.setEnabled(False)

        name = os.path.basename(path)
        self.title.setText("预览 · 图片")

        holder = QLabel()
        holder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap(path)
        if pm.isNull():
            holder.setText("无法加载图片")
            holder.setStyleSheet("color:#EF5350;font-size:12px;")
        else:
            # 保持比例缩到面板宽度内
            scaled = pm.scaled(
                210, 210,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            holder.setPixmap(scaled)
        self.body_layout.addWidget(holder)

        self._divider()
        self._row(name, bold=True)
        try:
            st = os.stat(path)
            self._row(f"{human_size(st.st_size)}", color="#607D8B", size=11)
            self._row("  " + datetime.fromtimestamp(st.st_mtime)
                      .strftime("%Y-%m-%d %H:%M"), color="#B0BEC5", size=10)
        except OSError:
            pass
        self.body_layout.addStretch()

    # ---- 文本文档 ----
    def show_text(self, path: str):
        """直接显示文本内容（日志 / 配置 / 代码 / 说明都走这里）。"""
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(False)
        self.btn_goto.setEnabled(False)
        self.title.setText("预览 · 文本")

        text, enc, truncated, err = read_text_preview(path)
        name = os.path.basename(path)
        if err:
            self.text_meta.setText(f"{name} · {err}")
            self.text_view.setPlainText("")
        else:
            lines = text.count("\n") + (1 if text else 0)
            meta = f"{name} · {enc} · {lines} 行"
            if truncated:
                meta += " · 仅显示前 200 KB"
            self.text_meta.setText(meta)
            self.text_view.setPlainText(text)
            self.text_view.verticalScrollBar().setValue(0)
        self.text_panel.setVisible(True)

    # ---- 视频 / 音频 ----
    def _ensure_player(self):
        if not MEDIA_OK:
            return None
        if self._player is None:
            self._player = QMediaPlayer(self)
            self._audio = QAudioOutput(self)
            self._audio.setVolume(0.9)
            self._player.setAudioOutput(self._audio)
            self._player.positionChanged.connect(self._on_pos)
            self._player.durationChanged.connect(self._on_dur)
            self._player.playbackStateChanged.connect(self._on_play_state)
            self._player.errorOccurred.connect(self._on_media_error)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            if self.video_widget is not None:
                self._player.setVideoOutput(self.video_widget)
        return self._player

    def stop_media(self):
        """切走 / 收起预览时停掉播放，别让声音在后台继续响。"""
        if self._player is not None:
            try:
                # 只 pause 不 stop：QMediaPlayer 在 EndOfMedia 之后调 stop()
                # 会和 ffmpeg 后端的解码线程互锁，整个界面直接卡死
                # （用 faulthandler 抓到过现场）。换源交给下一次预览。
                self._player.pause()
            except RuntimeError:
                pass
        self._seeking = False
        self._warming = False
        self._resume_from_zero = False
        stage = getattr(self, "stage", None)
        if stage is not None and getattr(self, "stage_hint", None) is not None:
            stage.setCurrentWidget(self.stage_hint)
        if getattr(self, "seek", None) is not None:
            self.seek.setRange(0, 0)
            self.seek.setValue(0)
        if getattr(self, "btn_play", None) is not None:
            self.btn_play.setText("\u25b6")

    def show_video(self, path: str):
        self._prepare_media(path, "video")

    def show_audio(self, path: str):
        self._prepare_media(path, "audio")

    def _prepare_media(self, path: str, mode: str):
        self._clear()
        self.path = path
        self.hint.setVisible(False)
        self.scroll.setVisible(False)
        self.btn_goto.setEnabled(False)
        self._media_mode = mode
        self.title.setText("预览 · 视频" if mode == "video" else "预览 · 音频")
        self.media_panel.setVisible(True)
        self.media_hint.setText("")
        self.media_hint.setVisible(False)      # 选中就开始放，不用再提示"点播放"
        self.btn_external.setVisible(False)

        self.media_name.setText(os.path.basename(path))
        try:
            self._media_size = human_size(os.path.getsize(path))
        except OSError:
            self._media_size = ""
        self._update_time()

        self.stage.setVisible(mode == "video")
        self.audio_art.setVisible(mode == "audio")
        self._media_tail.setVisible(mode == "audio")
        self.btn_full.setVisible(mode == "video" and MEDIA_OK)
        if mode != "video" and self._fs is not None:
            self._fs.close()
        if mode == "audio":
            self.audio_art.setPixmap(icon_for(path, False, 96).pixmap(96, 96))

        player = self._ensure_player()
        if player is None:
            # 没有多媒体组件时给条出路，别只留一块黑
            self.media_hint.setText("当前环境不支持在预览里播放，可用系统播放器打开。")
            self.media_hint.setVisible(True)
            self.btn_external.setVisible(True)
            self.btn_play.setEnabled(False)
            return
        self.btn_play.setEnabled(True)
        player.setSource(QUrl.fromLocalFile(path))
        self.seek.setRange(0, 0)
        self.seek.setValue(0)
        self.btn_play.setText("\u25b6")

        # 单击视频/音频就直接播放（以前是先静音预热出一帧当封面、停在暂停态，
        # 还得再点一下 ▶；现在选中即播，播放/暂停按钮照旧可用）
        self._resume_from_zero = False
        self._warming = False
        if self.video_widget is not None and mode == "video":
            self.stage.setCurrentWidget(self.video_widget)
        if self._audio is not None:
            self._audio.setMuted(False)
        player.play()

    def enter_fullscreen(self) -> None:
        """把视频切到全屏窗口里播；Esc / 双击 / 关窗都能退出。"""
        p = self._player
        if p is None or self._media_mode != "video":
            return
        if self._fs is not None:
            self._fs.raise_()
            return
        self._fs = FullscreenVideo(p)
        p.setVideoOutput(self._fs.video)
        self._fs.closed.connect(self._exit_fullscreen)
        screen = QGuiApplication.screenAt(self.mapToGlobal(self.rect().center()))
        (screen or QGuiApplication.primaryScreen())
        self._fs.showFullScreen()
        self._fs.raise_()
        self._fs.activateWindow()
        self._fs.setFocus()
        p.play()
        self.fullscreen_changed.emit(True)

    def _exit_fullscreen(self) -> None:
        """退出全屏：视频输出接回预览窗格里的小画面。"""
        fs, self._fs = self._fs, None
        self.fullscreen_changed.emit(False)
        if self._player is not None and self.video_widget is not None:
            try:
                self._player.setVideoOutput(self.video_widget)
            except RuntimeError:
                pass
        if fs is not None:
            fs.deleteLater()

    def _toggle_play(self):
        p = self._player
        if p is None:
            return
        if p.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            p.pause()
        else:
            self._warming = False
            if self._audio is not None:
                self._audio.setMuted(False)
            if self._media_mode == "video" and self.video_widget is not None:
                self.stage.setCurrentWidget(self.video_widget)
            self._seek_to_start_if_warm()
            p.play()

    def _on_play_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setText("\u23f8" if playing else "\u25b6")

    def _on_pos(self, ms):
        if not self._seeking:
            self.seek.setValue(int(ms))
        self._update_time()

    def _on_dur(self, ms):
        self.seek.setRange(0, max(0, int(ms)))
        self._update_time()

    def _on_seek_press(self):
        self._seeking = True

    def _on_seek_release(self):
        self._seeking = False
        if self._player is not None:
            self._player.setPosition(self.seek.value())

    def _on_media_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self._player is not None:
            self._player.pause()
            if self.auto_next and not self._warming:
                # 关键：不能在播放器自己的信号回调里换 source / stop，
                # 那样会把多媒体后端锁死，整个界面跟着卡住。推迟一拍再发。
                QTimer.singleShot(0, self.mediaEnded.emit)

    def _on_auto_next_toggled(self, checked: bool) -> None:
        self.auto_next = bool(checked)

    def _seek_to_start_if_warm(self) -> None:
        """预热把播放头带到了 0.9s 左右，正式播放前拉回开头。"""
        if self._resume_from_zero and self._player is not None:
            try:
                self._player.setPosition(0)
            except RuntimeError:
                pass
        self._resume_from_zero = False

    def play_media(self) -> None:
        """直接开始播放当前媒体（自动播下一个时用）。"""
        p = self._ensure_player()
        if p is None:
            return
        self._warming = False
        if self._audio is not None:
            self._audio.setMuted(False)
        if self._media_mode == "video" and self.video_widget is not None:
            self.stage.setCurrentWidget(self.video_widget)
        self._seek_to_start_if_warm()
        p.play()

    def _on_media_error(self, err, message=""):
        self.media_hint.setText(f"无法播放：{message or err}")
        self.media_hint.setVisible(True)
        self.btn_external.setVisible(True)

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        sec = max(0, int(ms)) // 1000
        return f"{sec // 60:02d}:{sec % 60:02d}"

    def _update_time(self):
        p = self._player
        dur = p.duration() if p is not None else 0
        pos = p.position() if p is not None else 0
        txt = f"{self._fmt_ms(pos)} / {self._fmt_ms(dur)}"
        if self._media_size:
            txt += f" · {self._media_size}"
        self.time_label.setText(txt)

    def _open_external(self):
        if self.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))

    def goto(self):
        """进入当前预览的路径（点标题栏的箭头按钮）。"""
        if self.path:
            self._open_requested.emit(self.path)


# ---------------------------------------------------------------- 导航历史

class NavHistory:
    """前进 / 后退历史栈。"""
    def __init__(self):
        self.stack: list[str] = []
        self.index = -1

    def push(self, path: str):
        if 0 <= self.index < len(self.stack) and self.stack[self.index] == path:
            return
        self.stack = self.stack[:self.index + 1]
        self.stack.append(path)
        self.index = len(self.stack) - 1

    @property
    def can_back(self):
        return self.index > 0

    @property
    def can_forward(self):
        return self.index < len(self.stack) - 1

    def back(self):
        if self.can_back:
            self.index -= 1
            return self.stack[self.index]
        return None

    def forward(self):
        if self.can_forward:
            self.index += 1
            return self.stack[self.index]
        return None


class UsageBar(QWidget):
    """容量条：圆头底槽 + 圆头填充，配色跟主题走，剩余不足时变色。

    参照 Windows 11 资源管理器里的分区条：细、全圆角、无边框，
    底槽是"凹槽"（半透明），填充是实色；用到 75% 转琥珀、90% 转红。
    """

    HEIGHT = 6

    def __init__(self, pct: int, parent=None):
        super().__init__(parent)
        self.pct = max(0, min(100, int(pct)))
        self.setFixedHeight(self.HEIGHT)
        self.setStyleSheet("background:transparent;")
        self._c = None

    def apply_theme(self, c: dict):
        """记下主题：底槽和填充色都跟着深浅两套走。"""
        self._c = c
        self._track = c.get("bar_bg", "#E3E7EA")
        self.update()

    def _is_dark(self) -> bool:
        bg = (self._c or {}).get("bg", "#FFFFFF").lstrip("#")
        try:
            r, g, b = (int(bg[i:i + 2], 16) for i in (0, 2, 4))
        except (ValueError, IndexError):
            return False
        return (r * 299 + g * 587 + b * 114) / 1000 < 128

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        dark = self._is_dark()
        radius = h / 2.0
        p.setPen(Qt.PenStyle.NoPen)

        # 底槽：深色下用半透明白、浅色下用半透明黑，
        # 比铺一层实色更像"凹槽"，也不会和背景撞色
        p.setBrush(QColor(255, 255, 255, 30) if dark else QColor(0, 0, 0, 24))
        p.drawRoundedRect(QRectF(0, 0, w, h), radius, radius)

        if self.pct >= 90:
            fill = QColor("#FF6B6B") if dark else QColor("#E53935")
        elif self.pct >= 75:
            fill = QColor("#FFB74D") if dark else QColor("#F2A33C")
        else:
            fill = QColor("#4FC3F7") if dark else QColor("#0A84FF")

        fw = max(float(h), w * self.pct / 100.0)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(0, 0, fw, h), radius, radius)
        p.end()


def _drive_icon(d: "DriveInfo", size: int = 22) -> QPixmap:
    """分区 / 位置图标：统一用系统图标，取不到再回退到自绘图形。

    盘符是磁盘图标；「位置」类（主目录/桌面/下载/文档/音乐/视频/图片）
    Shell 会给出各自的专属图标（桌面是显示器、下载是带箭头文件夹……），
    所以不用再区分 home，全部走系统图标就行。
    """
    qic = drive_system_icon(d.root)
    if not qic.isNull():
        pm = qic.pixmap(QSize(size * 2, size * 2))
        if not pm.isNull():
            return pm.scaled(size, size,
                             Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return drive_icon_pixmap(d, size)


class DriveItemWidget(QWidget):
    """
    侧栏里的单个分区条目：图标 + 盘符名 + 图形化容量条 + 剩余空间。
    原来是「一行盘符 + 一行容量文字」两条列表项，现在合并成一条。
    """

    def __init__(self, d: DriveInfo, parent=None, compact: bool = False):
        super().__init__(parent)
        self.root = d.root
        # 紧凑模式：用于「位置」组的主目录等，没有容量条，
        # 单行显示即可，省纵向空间
        self.compact = compact

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2 if compact else 4, 8, 2 if compact else 4)
        lay.setSpacing(8)

        icon = QLabel()
        pm = _drive_icon(d, 22 if compact else 24)
        if not pm.isNull():
            icon.setPixmap(pm)
        icon.setFixedSize(22 if compact else 24, 22 if compact else 24)
        icon.setStyleSheet("background:transparent;")
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        # name 形如「系统 (C:)」，label 形如「系统」——后者已包含在前者里，
        # 直接再显示一遍就重复了。只在卷标确实是额外信息时才补充。
        label_extra = ""
        if d.label and d.label not in d.name:
            label_extra = d.label

        name = QLabel(d.name)
        name.setStyleSheet(
            "background:transparent;color:#37474F;font-size:13px;")
        name.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Preferred)
        top.addWidget(name, 0)

        if label_extra:
            vol = QLabel(label_extra)
            vol.setStyleSheet(
                "background:transparent;color:#90A4AE;font-size:11px;")
            vol.setSizePolicy(QSizePolicy.Policy.Ignored,
                              QSizePolicy.Policy.Preferred)
            top.addWidget(vol, 1)
        else:
            top.addStretch(1)

        # 紧凑模式不显示容量信息（主目录没有需要关注的剩余空间）
        if d.total > 0 and not compact:
            used_pct = int((d.total - d.free) / d.total * 100)
            # 侧栏宽度有限，这里只放百分比；完整的剩余/总量在 tooltip 里。
            # 容量条已经图形化了，文字不必重复占用横向空间。
            free_t = QLabel(f"{used_pct}%")
            free_t.setStyleSheet(
                "background:transparent;color:#90A4AE;font-size:11px;")
            free_t.setSizePolicy(QSizePolicy.Policy.Fixed,
                                 QSizePolicy.Policy.Preferred)
            top.addWidget(free_t, 0)
            mid.addLayout(top)
            # 容量条铺满整行宽度，与上方文字左对齐
            bar = UsageBar(used_pct)
            bar.setSizePolicy(QSizePolicy.Policy.Expanding,
                              QSizePolicy.Policy.Fixed)
            bar_wrap = QVBoxLayout()
            bar_wrap.setContentsMargins(1, 3, 1, 0)
            bar_wrap.addWidget(bar)
            mid.addLayout(bar_wrap)
        else:
            mid.addLayout(top)

        lay.addLayout(mid, 1)

        # QListWidgetItem 的默认高度按图标算（约 22px），装不下图标 +
        # 两行内容 + 容量条，会把文字裁掉。显式给出足够的高度。
        self.setMinimumHeight(30 if compact else 46)
        self.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Fixed)

        tip = d.root
        if d.fstype:
            tip += f"\n{d.fstype}"
        if d.total:
            tip += (f"\n剩余 {human_size(d.free)} / 共 {human_size(d.total)}"
                    f"  (已用 {int((d.total - d.free) / d.total * 100)}%)")
        self.setToolTip(tip)

        # 记下各控件引用，切换主题时按新配色重刷
        self._l_name = name
        self._l_vol = locals().get("vol")
        self._l_pct = locals().get("free_t")
        self._bar = locals().get("bar")
        self._is_active = False
        self._c = THEMES["light"]

    def apply_theme(self, c: dict):
        """按主题重刷文字与容量条颜色。"""
        self._c = c
        self._l_name.setStyleSheet(
            f"background:transparent;color:{c['fg']};font-size:13px;")
        if self._l_vol is not None:
            self._l_vol.setStyleSheet(
                f"background:transparent;color:{c['muted']};font-size:11px;")
        if self._l_pct is not None:
            self._l_pct.setStyleSheet(
                f"background:transparent;color:{c['muted']};font-size:11px;")
        if self._bar is not None:
            self._bar.apply_theme(c)
            self._bar.update()

    def set_active(self, on: bool):
        """选中时把主文字改为高亮色，在选中底上更清晰。"""
        self._is_active = on
        c = getattr(self, "_c", THEMES["light"])
        self._l_name.setStyleSheet(
            f"background:transparent;color:{c['sel_fg'] if on else c['fg']};"
            f"font-size:13px;")


# ---------------------------------------------------------------- 主窗口

def _arrow_pixmap(kind: str, size: int = 18, color="#546E7A") -> QPixmap:
    """用线条画导航箭头，避免特殊字符在部分字体下缺字。"""
    pm = QPixmap(size, size)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    c = size / 2.0
    if kind in ("left", "right"):
        d = 1 if kind == "right" else -1
        p.drawLine(int(c - d * 3), int(c - 5), int(c + d * 3), int(c))
        p.drawLine(int(c + d * 3), int(c), int(c - d * 3), int(c + 5))
    elif kind == "up":
        p.drawLine(int(c - 5), int(c + 2), int(c), int(c - 3))
        p.drawLine(int(c), int(c - 3), int(c + 5), int(c + 2))
    elif kind == "down":
        # 之前漏了这个分支，传 "down" 会画出空白图标
        p.drawLine(int(c - 5), int(c - 2), int(c), int(c + 3))
        p.drawLine(int(c), int(c + 3), int(c + 5), int(c - 2))
    elif kind == "refresh":
        r = size * 0.30
        p.drawArc(int(c - r), int(c - r), int(r * 2), int(r * 2),
                  40 * 16, 280 * 16)
        p.drawLine(int(c + r - 1), int(c - r - 3), int(c + r + 2), int(c - r + 1))
    elif kind == "menu":
        for i, dy in enumerate((-5, 0, 5)):
            p.drawLine(int(c - 5), int(c + dy), int(c + 5), int(c + dy))
    elif kind == "sun":
        # 太阳：圆心 + 8 道光芒
        pen.setWidthF(1.5)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = size * 0.22
        p.drawEllipse(QRectF(c - r, c - r, r * 2, r * 2))
        for k in range(8):
            import math
            ang = k * math.pi / 4
            r1, r2 = size * 0.32, size * 0.46
            p.drawLine(int(c + math.cos(ang) * r1),
                       int(c + math.sin(ang) * r1),
                       int(c + math.cos(ang) * r2),
                       int(c + math.sin(ang) * r2))
    elif kind == "moon":
        # 月牙：画一个圆再用背景色圆"咬"掉一块
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        r = size * 0.40
        p.drawEllipse(QRectF(c - r, c - r, r * 2, r * 2))
        # 用透明背景的圆挖出月牙
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        r2 = size * 0.38
        p.drawEllipse(QRectF(c - r2 + size * 0.22, c - r2 - size * 0.10,
                             r2 * 2, r2 * 2))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.end()
    return pm


def _view_pixmap(kind: str, size: int = 18, color="#546E7A") -> QPixmap:
    """四种视图模式的矢量小图标。"""
    pm = QPixmap(size, size)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.5)
    p.setPen(pen)
    if kind == "grid":
        for gy in range(2):
            for gx in range(2):
                p.drawRect(3 + gx * 6, 3 + gy * 6, 4, 4)
    elif kind == "list":
        for i in range(3):
            y = 4 + i * 4
            p.drawRect(3, y, 2, 2)
            p.drawLine(7, y + 1, size - 3, y + 1)
    elif kind == "cascade":
        # 三列由左至右逐级缩进，表示 Miller 列视图的级联展开
        for cx, top in ((2, 2), (8, 4), (14, 6)):
            p.drawRect(cx, top, 3, size - top - 2)
    elif kind == "dual":
        # 双栏：左边宽、右边窄的两块，暗示"两个窗格并排"
        p.drawRect(2, 3, size - 10, size - 6)
        p.drawRect(size - 6, 3, 4, size - 6)
    elif kind in ("eye", "eye_off"):
        # 预览开关：睁眼 / 加一道斜杠表示已关闭
        p.drawEllipse(QRectF(2, 4.5, size - 4, size - 9))
        p.drawEllipse(QRectF(size / 2 - 2.2, size / 2 - 2.2, 4.4, 4.4))
        if kind == "eye_off":
            p.drawLine(3, size - 4, size - 3, 4)
    else:  # rows：带分隔线
        for i in range(3):
            y = 4 + i * 5
            p.drawLine(3, y + 1, size - 3, y + 1)
    p.end()
    return pm


def _natural_key(s: str):
    """
    自然排序用的 key：把字符串里的数字段按数值比较。

    直接比字符串的话 "文件10" 会排在 "文件2" 前面，资源管理器不是这样的。
    每段包成 (类型, 值) 元组，避免 int 和 str 直接比较时抛 TypeError。
    """
    parts = re.split(r"(\d+)", s.lower())
    return [(1, int(p)) if p.isdigit() else (0, p) for p in parts]


def _sort_entries(dirs, files, key: str, desc: bool):
    """
    统一的排序规则，详情/列表/图标/级联四个视图共用。

    - 文件夹永远排在文件前面（和资源管理器一致），两组各自排序
    - 名称用自然排序，文件2 排在 文件10 之前
    - 大小只对文件有意义，文件夹按名称
    - 类型按扩展名归类，同类内再按名称
    - desc 时两组各自倒序，不会出现文件插到文件夹中间
    """
    def key_dir(d):
        # 注意：DirScan.dirs 只有 (name, path) 两个字段，没有 mtime，
        # 按时间排序必须现取一次 stat，否则会拿路径字符串当时间比。
        name, path = d[0], d[1]
        if key == "mtime":
            try:
                return os.path.getmtime(path)
            except OSError:
                return 0.0
        return _natural_key(name)

    def key_file(f):
        name, size, mt = f[0], f[2], f[3]
        if key == "size":
            return size
        if key == "mtime":
            return mt
        if key == "kind":
            return (kind_of(name), _natural_key(name))
        return _natural_key(name)

    return (sorted(dirs, key=key_dir, reverse=desc),
            sorted(files, key=key_file, reverse=desc))


def _cover_width(fm: QFontMetrics, names, cover: float = 0.9) -> int:
    """
    返回"能盖住 cover 比例条目名"的宽度（像素）。

    取排序后的第 cover 分位而不是最大值：目录里常有一两个超长文件名，
    按最大值定宽会让整列都是空气。盖住 90% 就够了，剩下几个显示省略号，
    完整名字在悬停提示和预览窗格里都能看到。
    """
    ws = sorted(fm.horizontalAdvance(n) for n in names if n)
    if not ws:
        return 0
    idx = max(0, min(len(ws) - 1, int(len(ws) * cover + 0.999) - 1))
    return ws[idx]


class CascadeView(QWidget):
    """
    Miller 列（级联）视图。

    第一列是当前目录，点其中的文件夹会在右侧展开一列显示它的内容，
    可以一直向右点下去；点某一列里的另一个文件夹，会先砍掉它右边的列
    再展开——这是这类视图的常规行为。最右列对应的目录就是"当前目录"，
    地址栏、面包屑、预览都会跟着它走。

    右键菜单、复制粘贴等动作仍由 Explorer 统一处理，本类只负责
    分列的展示、选中和拖放。
    """

    COL_MIN = 150            # 列宽下限
    COL_MAX = 430            # 列宽上限
    COL_PAD = 46             # 图标 + 左右内边距 + 竖向滚动条
    COVER = 0.9              # 列宽要能容下 90% 的条目名

    parents_visibility_changed = Signal(bool)   # 前面几级 收起(True)/展开(False)
    path_changed = Signal(str)        # 最右列目录发生变化
    selection_changed = Signal(str)   # 选中项变化（空串表示没有选中）
    open_file = Signal(str)           # 双击文件交给外部打开

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cols: list[QListWidget] = []
        self._boxes: list[QWidget] = []     # 每列的容器（列头 + 列表）
        self._paths: list[str] = []
        self._active = -1
        self.keep_natural_mode = False    # 选了媒体之后：列宽不再被压缩
        self._parents_hidden = False      # 前面几级是否收起来了

        # 收起前面几级的小三角（贴在最后一列右缘）
        self._edge = EdgeTriangle(self)
        self._edge.clicked.connect(self.toggle_parents)
        self._edge.hide()
        self._c = THEMES["light"]
        self.show_hidden = False
        self.sort_key = "name"      # 由 Explorer 同步过来，和主视图保持一致

        self.sort_desc = False
        self.context_menu_handler = None   # Explorer 注入：fn(pos)
        self.move_handler = None           # Explorer 注入：fn(sources, dest)
        self._press_pos: QPoint | None = None
        self._press_col: QListWidget | None = None

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self._inner = QWidget()
        self._row = QHBoxLayout(self._inner)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        self._row.addStretch(1)
        self._scroll.setWidget(self._inner)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._scroll)
        self.apply_theme(self._c)

    # ---------------- 列

    def _make_col(self, path: str):
        """返回 (列容器, 列表控件)。容器带一条显示目录名的列头。"""
        box = QFrame()
        box.setObjectName("cascadeBox")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = QLabel(os.path.basename(path.rstrip("\\/")) or path)
        head.setObjectName("cascadeHead")
        head.setFixedHeight(26)
        head.setToolTip(path)
        v.addWidget(head)

        lst = QListWidget()
        lst.setObjectName("cascadeCol")
        lst.setFrameShape(QFrame.Shape.NoFrame)
        lst.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        lst.setUniformItemSizes(True)
        lst.setIconSize(QSize(18, 18))
        lst.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        lst.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        lst.customContextMenuRequested.connect(
            lambda pos, c=lst: self._on_context_menu(c, pos))
        lst.itemClicked.connect(lambda it, c=lst: self._on_click(c, it))
        lst.itemDoubleClicked.connect(lambda it, c=lst: self._on_double_click(c, it))
        lst.setAcceptDrops(True)
        lst.installEventFilter(self)
        v.addWidget(lst, 1)
        self._fill(lst, path)
        # 列宽按本列条目的名字长度定；先记成"自然宽度"，
        # 空间不够时由 _rebalance 决定谁让位
        natural = self._natural_width_of(lst)
        box.setProperty("natural_w", natural)
        box.setFixedWidth(natural)
        if lst.count() == 0:
            # 空列不标一下，整片白会让人以为是没加载出来
            head.setText(head.text() + "（空）")
        return box, lst

    def _natural_width_of(self, lst: QListWidget) -> int:
        names = [lst.item(i).text() for i in range(lst.count())]
        width = _cover_width(QFontMetrics(lst.font()), names, self.COVER) + self.COL_PAD
        return max(self.COL_MIN, min(self.COL_MAX, width))

    def keep_natural(self) -> None:
        """把各列恢复成自然宽度，不压缩（宁可横向滚动）。

        选中视频/音频时预览会变宽，如果放任 _rebalance 去削列，文件框就越来越窄，
        名字全被截断——用户明确要的是"列不被压缩"。
        """
        if not self._boxes:
            return
        self.keep_natural_mode = True
        for box in self._boxes:
            box.setFixedWidth(int(box.property("natural_w") or self.COL_MIN))
        self._sync_inner_width()
        self._repaint_all()
        self._place_edge()
        QTimer.singleShot(0, self._scroll_to_end)

    # ---------------- 收起前面几级（只保留最后一级）
    def collapse_parents(self) -> None:
        if len(self._boxes) <= 1 or self._parents_hidden:
            return
        for box in self._boxes[:-1]:
            box.hide()
        self._parents_hidden = True
        last = self._boxes[-1]
        last.setFixedWidth(int(last.property("natural_w") or self.COL_MIN))
        self._sync_inner_width()
        self._repaint_all()
        self._place_edge()
        self.parents_visibility_changed.emit(True)

    def expand_parents(self) -> None:
        if not self._parents_hidden:
            return
        for box in self._boxes:
            box.show()
        self._parents_hidden = False
        self._fit_all_widths()
        self._repaint_all()
        self._place_edge()
        self._place_edge()
        self.parents_visibility_changed.emit(False)

    def toggle_parents(self) -> None:
        if self._parents_hidden:
            self.expand_parents()
        else:
            self.collapse_parents()

    def _place_edge(self) -> None:
        """小三角贴在"最后一列右缘 / 预览左边"，收起态朝右、展开态朝左。"""
        if len(self._boxes) <= 1 or not self.isVisible():
            self._edge.hide()
            return
        self._edge.set_collapsed(self._parents_hidden)
        x = max(2, self._scroll.viewport().width() - self._edge.width())
        old_geo = self._edge.geometry()
        self._edge.move(x, max(0, (self.height() - self._edge.height()) // 2))
        self._edge.show()
        self._edge.raise_()
        if old_geo != self._edge.geometry():
            self.update(old_geo)

    def refit(self) -> None:
        """外部宽度变了（预览变宽/变窄）之后重新铺一遍，保证所有列都完整可见。"""
        if len(self._boxes) <= 1:
            return
        self._fit_all_widths()
        self._repaint_all()
        self._place_edge()

    def last_column_width(self) -> int:
        if not self._boxes:
            return 0
        box = self._boxes[-1]
        return box.width() or int(box.property("natural_w") or self.COL_MIN)

    def natural_total_width(self) -> int:
        """**当前可见**的列按自然宽度加起来要多少（收起时只算最后一级）。"""
        return sum(int(b.property("natural_w") or self.COL_MIN)
                   for b in self._boxes if b.isVisible())

    def _fit_all_widths(self) -> None:
        """让**所有列**都完整露出来：宽度按可用空间均分，下限 110px。"""
        n = len(self._boxes)
        if n == 0:
            return
        avail = max(1, self._scroll.viewport().width())
        naturals = [int(b.property("natural_w") or self.COL_MIN) for b in self._boxes]
        if sum(naturals) <= avail:
            for box, w in zip(self._boxes, naturals):
                box.setFixedWidth(w)
        else:
            each = max(110, avail // n)
            for box in self._boxes:
                box.setFixedWidth(each)
        self._sync_inner_width()

    def _repaint_all(self) -> None:
        """整块重画：隐藏/显示列、挪小三角之后，原位不会自动擦掉，
        最大化或拖窗口时就会看到"残影"。"""
        self.update()
        vp = self._scroll.viewport()
        vp.update()
        inner = self._scroll.widget()
        if inner is not None:
            inner.update()

    def _sync_inner_width(self) -> None:
        """让滚动区里的容器足够宽，否则列会互相压在一起。"""
        inner = self._scroll.widget()
        if inner is None:
            return
        total = sum(b.width() for b in self._boxes if b.isVisible())
        total = max(total, self._scroll.viewport().width(), 1)
        if inner.minimumWidth() != total:
            inner.setMinimumWidth(total)
        if inner.width() != total:
            inner.resize(total, inner.height())
        self._row.activate()

    def _rebalance(self, scroll: bool = False, squeeze: bool = True) -> None:
        """按可用宽度分配列宽：不够时从**最左边**开始压，保住右边正在看的列。

        scroll=True 时分配完把横向滚动条推到最右——级联里"正在看的那一级"
        永远在最右边，空间不够（比如预览窗格一开）时必须让它整列露出来，
        否则用户看到的永远是半截文件名。

        级联里越靠右越是"当前这一级"，被切掉就看不清文件名了；
        左边已经翻过去的列压窄一点不影响使用。点击/展开某列后它成为活动列，
        宽度会自动恢复（活动列一次都不压）。
        """
        n = len(self._boxes)
        if n == 0:
            return
        avail = self._scroll.viewport().width()
        if avail <= 0:
            avail = self.width()
        if avail <= 0:
            return

        if not squeeze:
            # 用户主动点三角展开：保持各列的自然宽度，宁可横向滚动，
            # 也别把六列全压成 150 宽（名字全被截断，看不出层级）
            for box in self._boxes:
                box.setFixedWidth(int(box.property("natural_w") or self.COL_MIN))
            self._sync_inner_width()
            if scroll:
                QTimer.singleShot(0, self._scroll_to_end)
            return

        widths = [int(b.property("natural_w") or self.COL_MIN) for b in self._boxes]
        deficit = sum(widths) - avail
        if deficit > 0:
            for i in range(n):                 # 从最左边开始削
                if deficit <= 0:
                    break
                if i == self._active:          # 活动列留到最后
                    continue
                room = widths[i] - self.COL_MIN
                if room <= 0:
                    continue
                take = min(room, deficit)
                widths[i] -= take
                deficit -= take
            # 活动列到此为止不再让位：前面都压到下限还不够的话，
            # 宁可让内容横向滚动，也不切掉正在看的那一列

        for box, w in zip(self._boxes, widths):
            if box.width() != w:
                box.setFixedWidth(w)
        self._sync_inner_width()        # 立刻重排，否则列会叠在一起
        if scroll:
            QTimer.singleShot(0, self._scroll_to_end)

    def resizeEvent(self, event):  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        # 选中过媒体：列宽按自然值摆，宁可横向滚动也不压缩
        if self.keep_natural_mode and self._boxes and not self._parents_hidden:
            for box in self._boxes:
                box.setFixedWidth(int(box.property("natural_w") or self.COL_MIN))
            self._sync_inner_width()
            QTimer.singleShot(0, self._scroll_to_end)
        else:
            # 窗口/预览一变宽窄就重新分配，并把最右那列拉回视野
            self._rebalance(scroll=True)
        self._repaint_all()

    def _fill(self, lst: QListWidget, path: str) -> None:
        lst.clear()
        res = scan_dir(path, show_hidden=self.show_hidden)
        if res.error:
            return
        dirs, files = _sort_entries(res.dirs, res.files,
                                    self.sort_key, self.sort_desc)
        for name, p in dirs:
            it = QListWidgetItem(icon_for(p, True, 18), name)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setData(Qt.ItemDataRole.UserRole + 1, True)
            lst.addItem(it)
        for name, p, _size, _mt in files:
            it = QListWidgetItem(icon_for(p, False, 18), name)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setData(Qt.ItemDataRole.UserRole + 1, False)
            lst.addItem(it)

    def load(self, path: str) -> None:
        """重置成只有一列的初始状态。"""
        self._truncate(0)
        box, lst = self._make_col(path)
        self._row.insertWidget(0, box)
        self._boxes.append(box)
        self._cols.append(lst)
        self._paths.append(path)
        self._active = 0
        self._rebalance(scroll=True)

    def reload(self) -> None:
        """原地重扫所有列（刷新/删除/新建后用），保留展开层级。"""
        for i, (col, path) in enumerate(zip(self._cols, self._paths)):
            sel = [it.data(Qt.ItemDataRole.UserRole) for it in col.selectedItems()]
            self._fill(col, path)
            for r in range(col.count()):
                if col.item(r).data(Qt.ItemDataRole.UserRole) in sel:
                    col.item(r).setSelected(True)
            if i < len(self._boxes):
                self._boxes[i].setProperty("natural_w", self._natural_width_of(col))
        self._rebalance()

    def _truncate(self, n: int) -> None:
        while len(self._cols) > n:
            self._cols.pop()
            self._paths.pop()
            if self._boxes:
                box = self._boxes.pop()
                self._row.removeWidget(box)
                box.setParent(None)
                box.deleteLater()
        if self._active >= len(self._cols):
            self._active = len(self._cols) - 1
        self._rebalance()

    def _expand(self, idx: int, path: str) -> None:
        if idx + 1 < len(self._cols) and self._paths[idx + 1] == path:
            return                      # 这一层已经展开了，不必重建
        self._truncate(idx + 1)
        box, lst = self._make_col(path)
        self._row.insertWidget(len(self._cols), box)
        self._boxes.append(box)
        self._cols.append(lst)
        self._paths.append(path)
        self._active = idx + 1
        self._rebalance(scroll=True)
        self._place_edge()
        self.path_changed.emit(path)
        self.selection_changed.emit(path)   # 预览跟着显示这个文件夹

    def _scroll_to_end(self) -> None:
        bar = self._scroll.horizontalScrollBar()
        bar.setValue(bar.maximum())

    # ---------------- 交互

    def _on_click(self, col: QListWidget, item: QListWidgetItem) -> None:
        idx = self._cols.index(col) if col in self._cols else -1
        self._active = idx
        self._rebalance()        # 点了哪一列，哪一列就恢复自然宽度
        path = item.data(Qt.ItemDataRole.UserRole)
        if not path:
            return
        # 真实点击时 Qt 已经处理了选中；这里兜一下，保证以代码方式
        # 触发（测试、键盘导航）时选中态也对得上
        if not item.isSelected():
            col.clearSelection()
            item.setSelected(True)
        if item.data(Qt.ItemDataRole.UserRole + 1):
            self._expand(idx, path)
        else:
            self.selection_changed.emit(path)

    def _on_double_click(self, col: QListWidget, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and not item.data(Qt.ItemDataRole.UserRole + 1):
            self.open_file.emit(path)

    def _on_context_menu(self, col: QListWidget, pos) -> None:
        if self.context_menu_handler:
            # 让 Explorer 知道是哪一列被右键，才能找对"当前目录"
            self._active = self._cols.index(col) if col in self._cols else self._active
            self.context_menu_handler(col.mapToGlobal(pos))

    # ---------------- 对外查询

    def active_path(self) -> str:
        if not self._cols:
            return ""
        idx = self._active if 0 <= self._active < len(self._paths) else len(self._paths) - 1
        return self._paths[idx]

    def selected_paths(self) -> list[str]:
        if not self._cols:
            return []
        idx = self._active if 0 <= self._active < len(self._cols) else len(self._cols) - 1
        col = self._cols[idx]
        out = []
        for it in col.selectedItems():
            p = it.data(Qt.ItemDataRole.UserRole)
            if p:
                out.append(p)
        return out

    def select_all(self) -> None:
        if not self._cols:
            return
        idx = self._active if 0 <= self._active < len(self._cols) else len(self._cols) - 1
        self._cols[idx].selectAll()

    def select_path(self, path: str) -> bool:
        """在活动列里选中指定项（自动播下一个时用来同步高亮）。"""
        if not self._cols:
            return False
        idx = self._active if 0 <= self._active < len(self._cols) else len(self._cols) - 1
        col = self._cols[idx]
        for i in range(col.count()):
            it = col.item(i)
            if it is not None and it.data(Qt.ItemDataRole.UserRole) == path:
                col.setCurrentItem(it)
                col.scrollToItem(it)
                return True
        return False

    def active_names(self) -> list[str]:
        """当前活动列里所有条目的名字，用于估算预览窗格该多宽。"""
        if not self._cols:
            return []
        idx = self._active if 0 <= self._active < len(self._cols) else len(self._cols) - 1
        col = self._cols[idx]
        return [col.item(i).text() for i in range(col.count())]

    def item_count(self) -> int:
        if not self._cols:
            return 0
        idx = self._active if 0 <= self._active < len(self._cols) else len(self._cols) - 1
        return self._cols[idx].count()

    def clear_selection(self) -> None:
        for col in self._cols:
            col.clearSelection()

    # ---------------- 拖放

    def eventFilter(self, obj, ev):
        if not isinstance(obj, QListWidget) or obj not in self._cols:
            return super().eventFilter(obj, ev)
        t = ev.type()
        if t == QEvent.Type.MouseButtonPress:
            self._press_pos = ev.position().toPoint()
            self._press_col = obj
        elif t == QEvent.Type.MouseMove:
            if self._press_pos is not None and (ev.buttons() & Qt.MouseButton.LeftButton):
                if (ev.position().toPoint() - self._press_pos).manhattanLength() \
                        >= QApplication.startDragDistance():
                    self._begin_drag(obj, self._press_pos)
                    self._press_pos = None
        elif t == QEvent.Type.MouseButtonRelease:
            self._press_pos = None
        elif t == QEvent.Type.DragEnter:
            if ev.mimeData().hasUrls():
                ev.acceptProposedAction()
                return True
        elif t == QEvent.Type.DragMove:
            if ev.mimeData().hasUrls():
                ev.acceptProposedAction()
                return True
        elif t == QEvent.Type.Drop:
            if ev.mimeData().hasUrls():
                self._handle_drop(obj, ev)
                return True
        return super().eventFilter(obj, ev)

    def _begin_drag(self, col: QListWidget, pos: QPoint) -> None:
        idx = col.indexAt(pos)
        if not idx.isValid():
            return
        item = col.item(idx.row())
        if item is None:
            return
        if not item.isSelected():
            col.clearSelection()
            item.setSelected(True)
        sources = [it.data(Qt.ItemDataRole.UserRole) for it in col.selectedItems()]
        sources = [s for s in sources if s]
        if not sources:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(s) for s in sources])
        drag = QDrag(col)
        drag.setMimeData(md)
        drag.exec(Qt.DropAction.MoveAction, Qt.DropAction.MoveAction)

    def _handle_drop(self, col: QListWidget, ev) -> None:
        from PySide6.QtCore import Qt as _Qt
        sources = [u.toLocalFile() for u in ev.mimeData().urls() if u.toLocalFile()]
        if not sources:
            return
        ev.acceptProposedAction()
        idx = col.indexAt(ev.position().toPoint())
        dest = None
        if idx.isValid():
            it = col.item(idx.row())
            if it is not None and it.data(_Qt.ItemDataRole.UserRole + 1):
                dest = it.data(_Qt.ItemDataRole.UserRole)
        if dest is None and col in self._cols:
            dest = self._paths[self._cols.index(col)]
        if dest and self.move_handler:
            # move_paths 内部会 refresh，级联会随之重建，这里不用再刷
            self.move_handler(sources, dest)

    # ---------------- 主题

    def apply_theme(self, c: dict) -> None:
        self._c = c
        self._inner.setStyleSheet(f"background:{c['bg']};")
        self.setStyleSheet(f"""
            QFrame#cascadeBox {{ border-right:1px solid {c['border2']}; }}
            QLabel#cascadeHead {{
                background:{c['alt_bg']}; color:{c['dim']};
                font-size:12px; padding:0 8px;
                border-bottom:1px solid {c['border2']};
            }}
            QListWidget#cascadeCol {{
                background:{c['bg']};
                outline:none;
            }}
            QListWidget#cascadeCol::item {{
                color:{c['fg']}; padding:4px 6px; border-radius:4px;
            }}
            QListWidget#cascadeCol::item:hover {{ background:{c['hover']}; }}
            QListWidget#cascadeCol::item:selected {{
                background:{c['accent_bg']}; color:{c['sel_fg']};
            }}
        """)


class Explorer(QMainWindow):
    fullscreen_changed = Signal(bool)     # 转发预览窗格的全屏状态
    VIEW_ICON, VIEW_LIST, VIEW_DETAIL, VIEW_CASCADE = 0, 1, 2, 3

    # 预览窗格自适应宽度的边界
    PREVIEW_MIN_W = 220        # 太窄了信息挤成一条，留个下限
    PREVIEW_MAX_W = 520        # 内容再长也不无限撑
    PREVIEW_MAX_RATIO = 3      # 并且不超过窗口宽度的 1/3，别把文件列表挤没
    # 视频 / 音频 / 文本这类要"看得见内容"的预览：放宽到占满可用空间
    PREVIEW_WIDE_RATIO = 0.45  # 媒体/文本预览最多占窗口的 45%
    PREVIEW_CONTENT_MIN = 380  # 文件列表至少留 380px，别被预览吃光

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1180, 720)
        self.setAcceptDrops(True)

        self.cwd = os.path.expanduser("~")
        self.history = NavHistory()
        self.show_hidden = False
        self.show_hidden_ext = {".pyc", ".pyo", ".tmp", ".log"}
        self.view_mode = self.VIEW_ICON
        self.preview_enabled = True
        self._preview_manual = False    # 用户手动拖过分隔条后，本次会话不再自动调宽
        self._preview_wide = False      # 当前是不是"要看清内容"的宽预览（媒体/文本）
        self._cascade_auto_closed = False
        self._cascade_toggling = False
        self._preview_w_before_expand = 0   # 展开前预览的宽度，收起时还原
        self._cascade_fit_done = False      # 本次进级联是否已经调过一次预览宽度
        self._preview_hid_by_cascade = False  # 预览是被级联自动收起的（切走要还回来）      # 正在联动压缩/恢复预览，避免回调打转   # 级联里预览是"被自动收起"的，选中媒体时可自动再开
        self._advancing = False             # 正在自动切下一个媒体（防重入）
        self._press_pos = None          # 拖拽起点的按下位置
        self._hl_item = None            # 拖动经过时高亮的目标行
        self.sort_key = "name"
        self.sort_desc = False
        self.clipboard: list[str] = []      # 复制的源路径
        self.cut: set[str] = set()          # 剪切
        self.scan_timer = QTimer(self)
        self.scan_timer.setSingleShot(True)
        self.scan_timer.setInterval(180)
        self.scan_timer.timeout.connect(self.refresh)
        self.pending_path: str | None = None

        self.worker = Worker(self)
        self.worker.delete_sig = Worker.DeleteDone()
        self.worker.copy_sig = Worker.CopyDone()
        self.worker.delete_sig.finished.connect(self._on_delete_one)
        self.worker.delete_sig.failed.connect(self._on_delete_fail)
        self.worker.copy_sig.progress.connect(self._on_copy_progress)
        self.worker.copy_sig.finished.connect(self._on_copy_done)

        self._build_ui()
        self.preview.fullscreen_changed.connect(self.fullscreen_changed)
        self._restore_state()
        QTimer.singleShot(60, self._check_empty)

    # ---------------- 界面构建

    def _build_ui(self):
        # 顶栏
        nav = QFrame()
        nav.setFixedHeight(56)
        nav.setStyleSheet("QFrame{background:#FAFAFA;border-bottom:1px solid #E0E0E0;}")
        self._nav_frame = nav            # 主题切换时要重刷
        nl = QHBoxLayout(nav)
        nl.setContentsMargins(10, 8, 10, 8)
        nl.setSpacing(6)

        self.btn_back = self._nav_btn("left", "后退 (Alt+←)", self.go_back)
        self.btn_fwd = self._nav_btn("right", "前进 (Alt+→)", self.go_forward)
        self.btn_up = self._nav_btn("up", "上一级 (Alt+↑)", self.go_up)
        self.btn_refresh = self._nav_btn("refresh", "刷新 (F5)", self.refresh)
        self.btn_sidebar = self._nav_btn("menu", "显示/隐藏侧边栏 (F9)",
                                         self.toggle_sidebar)
        for b in (self.btn_back, self.btn_fwd, self.btn_up, self.btn_refresh):
            nl.addWidget(b)
        # 侧栏开关必须真的加进布局，否则它是个游离控件——
        # 既不显示也点不到，F9 隐藏后就再也回不来了。
        nl.addWidget(self.btn_sidebar)

        # 主题切换：显示当前主题对应的图标（浅色显示月亮，
        # 点它切到夜间；夜间显示太阳，点它切回浅色）
        self.btn_theme = QToolButton()
        self.btn_theme.setFixedSize(26, 22)
        self.btn_theme.clicked.connect(self.toggle_theme)
        nl.addWidget(self.btn_theme)

        # 地址框不再放工具栏（和下面的面包屑重复），挪到面包屑那一行，
        # 平时藏起来，点面包屑或 Ctrl+L 时才变成可编辑输入框
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("输入路径后回车")
        self.path_edit.setMinimumWidth(220)
        self.path_edit.returnPressed.connect(self._commit_path_edit)
        self.path_edit.installEventFilter(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  在当前目录中搜索")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(self.on_search)
        nl.addWidget(self.search)

        # 视图切换：四种模式一组按钮
        self._view_btns = []
        wrap = QWidget()
        wrap.setFixedSize(176, 36)
        wrap_l = QHBoxLayout(wrap)
        wrap_l.setContentsMargins(2, 1, 2, 1)
        wrap_l.setSpacing(0)
        for mode, tip, ico in ((self.VIEW_ICON, "大图标 (Space 切换)", "grid"),
                               (self.VIEW_LIST, "列表", "list"),
                               (self.VIEW_DETAIL, "详细信息", "rows"),
                               (self.VIEW_CASCADE, "级联显示（多列展开）", "cascade")):
            b = QToolButton()
            b.setToolTip(tip)
            b.setFixedSize(34, 34)
            b.setIcon(QIcon(_view_pixmap(ico)))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, m=mode: self.set_view(m))
            wrap_l.addWidget(b)
            self._view_btns.append(b)

        # 双栏开关：和视图按钮并排，单独一个（它不是"视图"，是布局）
        self.btn_dual = QToolButton()
        self.btn_dual.setToolTip("双栏模式 (Ctrl+Shift+D)")
        self.btn_dual.setFixedSize(34, 34)
        self.btn_dual.setCheckable(True)
        self.btn_dual.setIcon(QIcon(_view_pixmap("dual")))
        self.btn_dual.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dual.clicked.connect(self.toggle_dual)
        wrap_l.addWidget(self.btn_dual)
        nl.addWidget(wrap)

        menu_btn = self._nav_btn("menu", "主菜单", self.show_main_menu)
        nl.addWidget(menu_btn)

        # 搜索框和视图按钮排在导航按钮后面（靠左），右边留空
        nl.addStretch(1)

        # 面包屑
        crumb = QFrame()
        crumb.setFixedHeight(32)
        crumb.setStyleSheet("QFrame{background:#FFFFFF;border-bottom:1px solid #EEEEEE;}")
        self._crumb_frame = crumb        # 主题切换时要重刷
        cl = QHBoxLayout(crumb)
        cl.setContentsMargins(12, 3, 12, 3)
        cl.setSpacing(6)

        self.crumb_host = QWidget(crumb)          # 面包屑整体（切换编辑时整块隐藏）
        self.crumb_layout = QHBoxLayout(self.crumb_host)
        self.crumb_layout.setContentsMargins(0, 0, 0, 0)
        self.crumb_layout.setSpacing(2)
        cl.addWidget(self.crumb_host, 1)

        self.path_edit.setParent(crumb)
        self.path_edit.hide()
        cl.addWidget(self.path_edit, 1)
        # 点面包屑空白处就能编辑路径（不用再去上面找地址栏）
        crumb.installEventFilter(self)
        self.crumb_host.installEventFilter(self)
        self.crumb_host.setToolTip("点击输入路径")

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color:#78909C;font-size:12px;")
        cl.addWidget(self.status_label)

        # 内容区
        self.stack = QStackedWidget()

        # 图标视图
        self.icon_list = QListWidget()
        self.icon_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.icon_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.icon_list.setMovement(QListWidget.Movement.Static)
        self.icon_list.setIconSize(QSize(48, 48))
        self.icon_list.setGridSize(QSize(112, 124))
        self.icon_list.setWordWrap(True)
        self.icon_list.setSpacing(4)
        self.icon_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.icon_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.icon_list.customContextMenuRequested.connect(self.show_context_menu)
        self.icon_list.itemDoubleClicked.connect(self.on_double_click)
        self.icon_list.itemSelectionChanged.connect(self.update_status)
        self.icon_list.itemSelectionChanged.connect(self._on_selection_preview)
        self.icon_list.setAcceptDrops(True)
        self.icon_list.viewport().setAcceptDrops(True)
        self.icon_list.installEventFilter(self)
        self.icon_list.viewport().installEventFilter(self)
        self.icon_list.dragEnterEvent = lambda e: self._drag_enter(e)
        self.icon_list.dropEvent = lambda e: self._drop(e)
        self.stack.addWidget(self.icon_list)

        # 列表视图
        self.list_table = QTableWidget(0, 4)
        self.list_table.setHorizontalHeaderLabels(["名称", "大小", "类型", "修改时间"])
        self.list_table.verticalHeader().setVisible(False)
        self.list_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.list_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        for i in (1, 2, 3):
            self.list_table.horizontalHeader().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents)
        self.list_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_table.customContextMenuRequested.connect(self.show_context_menu)
        self.list_table.cellDoubleClicked.connect(
            lambda r, _: self.on_double_click(self._table_item(r)))
        # 关掉 Qt 内建排序。它按单元格里显示的文本比较，"1.2 MB"、"10 KB"
        # 这种字符串比大小必然出错；而且点了表头不会更新我们的 sort_key，
        # 一刷新顺序又被 _sorted 顶回去。改成自己接管表头点击。
        self.list_table.setSortingEnabled(False)
        self.list_table.horizontalHeader().setSectionsClickable(True)
        self.list_table.horizontalHeader().sectionClicked.connect(
            self._on_header_clicked)
        self.list_table.setAcceptDrops(True)
        self.list_table.viewport().setAcceptDrops(True)
        if self.list_table.selectionModel():
            self.list_table.selectionModel().selectionChanged.connect(
                self._on_selection_preview)
        else:
            # 排序会重建 model，延后一点再连
            QTimer.singleShot(0, self._connect_table_selection)
        self.list_table.dragEnterEvent = lambda e: self._drag_enter(e)
        self.list_table.dropEvent = lambda e: self._drop(e)
        # 拖出靠 eventFilter 里的手动 QDrag（见 _begin_drag）
        self.list_table.installEventFilter(self)
        self.list_table.viewport().installEventFilter(self)
        self.stack.addWidget(self.list_table)

        # 级联视图（Miller 列）
        self.cascade = CascadeView()
        self.cascade.path_changed.connect(self._on_cascade_path)
        self.cascade.selection_changed.connect(self._on_cascade_selection)
        self.cascade.parents_visibility_changed.connect(
            self._on_cascade_parents_toggled)
        self.cascade.open_file.connect(open_in_explorer)
        self.cascade.context_menu_handler = self._cascade_context_menu
        self.cascade.move_handler = self.move_paths
        self.stack.addWidget(self.cascade)

        self.stack.addWidget(self._empty_page())

        # 进度条（覆盖在底部）
        self.progress = QProgressBar()
        self.progress.setFixedHeight(18)
        self.progress.setVisible(False)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(nav)
        lay.addWidget(crumb)

        # 四栏：驱动器栏 | 内容区 | 预览窗格 | 双栏右窗格（默认隐藏），分隔条均可拖拽
        self.sidebar = self._build_sidebar()
        self.preview = self._build_preview()
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.sidebar)
        self.computer = ComputerPage()
        self.computer.driveActivated.connect(self.navigate)
        self._on_computer = False
        self.stack.addWidget(self.computer)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.preview)

        # 列表/预览之间的折叠把手：列表被挤窄时可以整块收起来
        self.collapse_btn = EdgeTriangle(self.centralWidget())
        self.collapse_btn.clicked.connect(self.toggle_list_collapsed)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self.stack.setMinimumWidth(0)          # 不设的话 setSizes 压不到 0
        self.splitter.setChildrenCollapsible(True)
        self.splitter.splitterMoved.connect(lambda *_: self._place_collapse_btn())
        self._list_w = 0

        # 双栏模式的右窗格：和预览窗格抢同一个位置，同一时间只显示其中一个
        self.dual = DualPane(self)
        self.dual.closed.connect(self.toggle_dual)
        self.dual.transfer.connect(self._on_dual_transfer)
        self.dual.copyToLeft.connect(self._on_dual_copy_to_left)
        self.splitter.addWidget(self.dual)
        self.dual.setVisible(False)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setStretchFactor(3, 0)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setCollapsible(2, True)
        self.splitter.setCollapsible(3, True)
        self.splitter.setSizes([210, 720, 250, 0])
        self.splitter.setHandleWidth(4)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        # 现在有了父对象，再设可见性就不会弹出游离的顶层小窗了
        self.preview.setVisible(self.preview_enabled)
        lay.addWidget(self.splitter, 1)

        pl = QVBoxLayout()
        pl.setContentsMargins(12, 4, 12, 6)
        pl.addWidget(self.progress)
        lay.addLayout(pl)
        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())

        # 预览开关：浮在右下角。预览窗格关掉之后这个按钮仍然留着，
        # 否则用户把窗格收了就找不到地方再打开（只剩 F12 和右键菜单）。
        self.preview_toggle = QToolButton(central)
        self.preview_toggle.setFixedSize(28, 28)
        self.preview_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_toggle.clicked.connect(self.toggle_preview)
        self._sync_preview_toggle()
        # 恢复上次选的主题（默认浅色）
        self.theme = load_theme()
        self.apply_light_theme()
        self._update_header_labels()

        # 快捷键
        self._install_shortcuts()

    def _build_preview(self):
        """
        构建右侧预览窗格，并接上后台扫描线程。

        注意：绝不能在 pane 还没有父对象时就 setVisible(True)。
        没有父对象的 widget 是一个独立顶层窗口，此刻显示它会在屏幕上
        弹出一个 ~200x100 的小空窗（标题栏只挂着应用名），直到它被
        塞进 splitter 才"归位"——这就是启动时"一闪而过的小空窗口"。
        可见性挪到 addWidget 之后再设。
        """
        pane = PreviewPane()
        pane._open_requested.connect(self.navigate)
        pane.mediaEnded.connect(self._on_media_ended)
        self._install_preview_worker(pane)
        return pane

    def _install_preview_worker(self, pane):
        """预览扫描放后台线程，点大目录也不会卡住界面。"""
        self.preview_worker = QThread(self)
        self.preview_scanner = _PreviewScanner(self.show_hidden)
        self.preview_scanner.moveToThread(self.preview_worker)
        pane._scanner = self.preview_scanner
        pane._thread = self.preview_worker
        self.preview_scanner.result.connect(self._on_preview_ready)
        self.preview_worker.start()

    def request_preview(self, path: str, force: bool = False):
        """请求预览某个路径（文件夹看内容，文件看信息）。"""
        pane = getattr(self, "preview", None)
        if pane is None or not self.preview_enabled:
            return
        if not path:
            pane.show_placeholder()
            return
        if not os.path.exists(path):
            pane.show_placeholder("该项目已不存在")
            return

        # 同一个路径不重复触发。选中信号与手动调用可能对同一次选中
        # 各调一遍，重复扫描 + 重建 widget 会让 tooltip 之类的
        # 子窗口跟着反复出现。
        if not force and pane.path == path and pane.path:
            return

        if os.path.isdir(path):
            # 立刻记下目标路径：后台回调会用 pane.path 做比对来丢弃过期结果，
            # 若这里不设，show_placeholder 会把 pane.path 留在 None，
            # 导致回调永远被当成"已切换到别处"而丢弃。
            pane.path = path
            pane.show_placeholder("正在读取……")
            pane.title.setText(
                f"预览 · {os.path.basename(path.rstrip(chr(92)) or path)}"[:30])
            self.preview_scanner.set_show_hidden(self.show_hidden)
            # 扫描期间显示占位提示，并等结果回来再解除条目加载态
            pane.show_loading(path)
            self.preview_scanner.request(path)
        else:
            pane.path = path
            self._dispatch_preview(path)

    # ---------------- 媒体连播

    def _ordered_paths(self) -> list[str]:
        """当前视图按显示顺序排列的完整路径（找"下一个"用）。"""
        if self.view_mode == self.VIEW_CASCADE:
            base = ""
            try:
                base = self.cascade.active_path()
            except AttributeError:
                base = self.cwd
            return [os.path.join(base, n) for n in self.cascade.active_names()]
        if self.view_mode == self.VIEW_ICON:
            out = []
            for i in range(self.icon_list.count()):
                p = self.icon_list.item(i).data(Qt.ItemDataRole.UserRole)
                if p:
                    out.append(p)
            return out
        out = []
        for r in range(self.list_table.rowCount()):
            it = self.list_table.item(r, 0)
            if it is not None:
                p = it.data(Qt.ItemDataRole.UserRole)
                if p:
                    out.append(p)
        return out

    def _next_media_path(self, current: str) -> str:
        """列表里当前文件之后，第一个能播放的视频/音频。"""
        paths = self._ordered_paths()
        try:
            start = paths.index(current) + 1
        except ValueError:
            start = 0
        for p in paths[start:]:
            if preview_kind(p) in ("video", "audio"):
                return p
        return ""

    def _select_path(self, path: str) -> None:
        """把某个路径在当前视图里选中（找不到就安静跳过）。"""
        try:
            if self.view_mode == self.VIEW_CASCADE:
                self.cascade.select_path(path)
                return
            if self.view_mode == self.VIEW_ICON:
                for i in range(self.icon_list.count()):
                    it = self.icon_list.item(i)
                    if it.data(Qt.ItemDataRole.UserRole) == path:
                        self.icon_list.setCurrentItem(it)
                        self.icon_list.scrollToItem(it)
                        return
                return
            for r in range(self.list_table.rowCount()):
                it = self.list_table.item(r, 0)
                if it is not None and it.data(Qt.ItemDataRole.UserRole) == path:
                    self.list_table.selectRow(r)
                    self.list_table.scrollToItem(it)
                    return
        except RuntimeError:
            pass

    def _on_media_ended(self) -> None:
        """播完了：如果开着"自动播下一个"，就换到列表里的下一个媒体继续放。

        整个过程推迟一拍执行：播放器的媒体状态回调里不能直接停/换源，
        否则多媒体后端会死锁（表现为整个窗口卡住、点哪都没反应）。
        """
        if getattr(self, "_advancing", False):
            return                      # 已经在切了，别叠第二次
        if not getattr(self.preview, "auto_next", False):
            return
        self._advancing = True
        QTimer.singleShot(0, self._advance_to_next_media)

    def _advance_to_next_media(self) -> None:
        try:
            current = self.preview.path
            if not current or not getattr(self.preview, "auto_next", False):
                return
            nxt = self._next_media_path(current)
            if not nxt:
                self.statusBar().showMessage("已经是列表里最后一个可播放文件", 3000)
                return
            self._select_path(nxt)                 # 列表高亮跟着走
            self.preview.path = None               # 绕过去重，强制重渲染
            self._dispatch_preview(nxt)
            self.preview.play_media()              # 直接接着放，不用再点一次
            self.statusBar().showMessage(f"自动播放：{os.path.basename(nxt)}", 3000)
        finally:
            QTimer.singleShot(0, self._clear_advancing)

    def _clear_advancing(self) -> None:
        self._advancing = False

    def _dispatch_preview(self, path: str):
        """按类型选预览方式：图片 / 视频 / 音频 / 文本 / 普通文件信息。"""
        # 先按类型把窗格宽度调到位，再渲染内容（媒体/文本要更宽）。
        # 级联模式下**完全不碰**分隔条：每点一个文件就调一次宽度，
        # 窗口会一缩一放像抽搐，用户要的是"点了就播，别动我的版面"
        if self.view_mode != self.VIEW_CASCADE:
            self._fit_preview_width(path)
        # 级联模式下：完全不调宽度。只在显示前把预览"上锁"到当前宽度，
        # 免得视频面板一挂上去把预览撑宽、再被弹回来（就是那下闪现）
        if self.view_mode == self.VIEW_CASCADE and hasattr(self, "preview"):
            # 显示之前就把预览宽度算好并锁死：既不撑宽（无闪现），
            # 也给列留出足够空间（不会把第一列挤成一条缝）
            self._prelock_cascade_preview()
        ext = os.path.splitext(path)[1].lower()
        if ext in IMAGE_EXTS:
            self.preview.show_image(path)
            return
        kind = preview_kind(path)
        if kind == "video":
            # 注意：这里**不自动收起**前面几级。收放交给用户点小三角决定，
            # 否则每点一个视频列就跳一下，很烦
            self.preview.show_video(path)
        elif kind == "audio":
            self.preview.show_audio(path)
        elif kind == "text":
            self.preview.show_text(path)
        else:
            self.preview.show_file(path)

    def _on_preview_ready(self, path: str, info):
        """后台扫描完成，回到 UI 线程渲染。"""
        pane = getattr(self, "preview", None)
        if pane is None or not self.preview_enabled:
            return
        if pane.path != path:
            return          # 期间用户又点了别的，丢弃这次结果
        # 内容没变就别重建 widget：重建会让 tooltip 等子窗口
        # 跟着反复出现关闭，看起来像程序在闪
        if pane._last_rendered == (path, info.dir_count, info.file_count,
                                  info.total_size):
            return
        pane._last_rendered = (path, info.dir_count, info.file_count,
                              info.total_size)
        pane.show_folder(path, info)

    def _connect_table_selection(self):
        """表格 model 被排序重建后重新挂信号。"""
        sm = self.list_table.selectionModel()
        if sm:
            try:
                sm.selectionChanged.disconnect(self._on_selection_preview)
            except (RuntimeError, TypeError):
                pass
            sm.selectionChanged.connect(self._on_selection_preview)

    def _on_selection_preview(self, *args):
        """选中项变化时刷新预览面板。"""
        if not self.preview_enabled:
            return
        sel = self.selected_paths()
        if len(sel) == 1:
            self.request_preview(sel[0])
            self._fit_preview_width(sel[0])
        elif len(sel) > 1:
            self.preview.show_placeholder(
                f"已选中 {len(sel)} 个项目\n仅选中单个文件夹时可预览")
        else:
            self.preview.show_placeholder()

    def _on_splitter_moved(self, pos: int, index: int) -> None:
        """
        用户拖过分隔条后，本次会话内不再自动调预览宽度——
        否则刚拖到合眼缘的宽度，随便点一下文件就被改回去，很恼人。
        """
        # 判断"双栏是否开着"要看 splitter 里那一格的实际宽度：
        # dual.width() 即使收起也可能是旧值，isVisible() 更是常为 True
        sizes = self.splitter.sizes() if hasattr(self, "splitter") else []
        dual_w = sizes[3] if len(sizes) > 3 else 0
        if index == 1 and dual_w <= 1:                # 0=侧栏|内容，1=内容|预览
            self._preview_manual = True
        # 用户自己拖过：解除级联给预览设的上限，别跟人较劲
        if not getattr(self, "_cascade_toggling", False) and hasattr(self, "preview"):
            self.preview.setMaximumWidth(16777215)

    def _current_names(self) -> list[str]:
        """当前列表里显示的条目名，按视图分别取。"""
        if self.view_mode == self.VIEW_CASCADE:
            return self.cascade.active_names()
        if self.view_mode == self.VIEW_ICON:
            return [self.icon_list.item(i).text()
                    for i in range(self.icon_list.count())]
        out = []
        for r in range(self.list_table.rowCount()):
            it = self.list_table.item(r, 0)
            if it is not None:
                out.append(it.text())
        return out

    def _preview_width_cap(self) -> int:
        """预览窗格的自适应上限：窗口宽度的 1/3（窄窗口下不低于最小宽度）。"""
        return max(self.PREVIEW_MIN_W, self.width() // self.PREVIEW_MAX_RATIO)

    def _wide_preview_width(self, total: int, side: int) -> int:
        """视频 / 音频 / 文本预览的目标宽度：把空白空间全给预览。

        文件列表只需要放得下自己那批文件名（跟窄预览同一套算法），
        剩下的宽度统统给预览——列表里只有三个文件时，预览自然更宽。
        """
        fm = QFontMetrics(self.preview.font())
        need = _cover_width(fm, self._current_names(), 0.9)
        list_w = max(self.PREVIEW_CONTENT_MIN, need + 56 if need else 0)
        # 空白全给预览；但列表名字特别长时也不能把预览挤没，
        # 所以再加一个"至少占 45%"的下限
        floor = int(total * self.PREVIEW_WIDE_RATIO)
        want = max(floor, total - side - list_w)
        want = min(want, total - side - self.PREVIEW_CONTENT_MIN)   # 列表至少留 380
        return max(self.PREVIEW_MIN_W, want)

    def _fit_preview_width(self, path: str = "") -> None:
        """
        按预览内容决定预览窗格宽度，两种策略：

        1. **视频 / 音频 / 文本**（要看清内容）：占满可用空间，
           只给文件列表留 300px 下限，最多到窗口的 68%；
        2. **文件夹 / 其它**：按列表条目名的 90% 覆盖来定，220~520px
           且不超过窗口的 1/3，免得预览把列表挤没。

        用户自己拖过分隔条之后（_preview_manual），两种策略都不再动手——
        辛辛苦苦调好的宽度不该因为点了下一个文件就被改回去。
        """
        if not self.preview_enabled or self._preview_manual:
            return
        if not hasattr(self, "splitter"):
            return
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        total = sum(sizes) or self.width()
        side = sizes[0]

        kind = preview_kind(path) if path else ""
        wide = kind in ("video", "audio", "text")
        self._preview_wide = wide

        if wide:
            want = self._wide_preview_width(total, side)
        else:
            fm = QFontMetrics(self.preview.font())
            need = _cover_width(fm, self._current_names(), 0.9)
            if not need and path:
                need = fm.horizontalAdvance(os.path.basename(path.rstrip("\\/")))
            # 名称宽度 + 图标与内边距，再受 1/3 窗口宽度约束
            want = max(self.PREVIEW_MIN_W, min(self.PREVIEW_MAX_W, need + 56))
            want = min(want, self._preview_width_cap())

        if abs(sizes[2] - want) < 4:
            return
        content = max(self.PREVIEW_CONTENT_MIN if wide else 200,
                      total - side - want)
        self.splitter.setSizes([side, content, total - side - content]
                               + list(sizes[3:]))

    def _clamp_preview_width(self) -> None:
        """
        窗口变窄时把预览窗格收回到 1/3 以内。

        拖过分隔条的按用户的来（_preview_manual），不去抢他手里的宽度。
        """
        if self._preview_manual or not self.preview_enabled:
            return
        if getattr(self, "_preview_wide", False):
            return          # 媒体/文本预览本来就要宽，别按 1/3 收回去
        if not hasattr(self, "splitter"):
            return
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        cap = self._preview_width_cap()
        if sizes[2] <= cap + 4:
            return
        total = sum(sizes)
        content = max(200, total - sizes[0] - cap)
        self.splitter.setSizes([sizes[0], content, total - sizes[0] - content]
                               + list(sizes[3:]))

    # ---------------- 双栏模式

    def toggle_dual(self, *_args):
        """
        切换双栏。

        注意：Qt 的 QAction.triggered / QToolButton.clicked 都会带一个
        checked 参数（非 checkable 时恒为 False），所以这里**必须忽略**它——
        否则快捷键一按就被当成"要关闭"，永远打不开。
        """
        self.set_dual(not self.dual.isVisible())

    def set_dual(self, want: bool):
        """
        双栏：内容区右侧多一栏，独立浏览另一个目录，可在两栏之间搬文件。

        右栏和预览窗格抢同一个位置（同一个 splitter 单元），同一时间只显示一个：
        开双栏自动收起预览，关双栏再把预览恢复回来。
        """
        want = bool(want)
        if want == self.dual.isVisible():
            return

        sizes = self.splitter.sizes()
        total = sum(sizes) or self.width()
        side = sizes[0] if sizes else 210

        if want:
            self._preview_before_dual = self.preview_enabled
            self.preview_enabled = False
            self.preview.stop_media()      # 双栏会顶掉预览，别让声音继续响
            self.preview.setVisible(False)

            self.dual.apply_theme(getattr(self, "_c", THEMES["light"]))
            self.dual.set_show_hidden(self.show_hidden)
            # 头一次开右栏：落在左栏的上一级（看同级目录最常用）；
            # 之后用户自己挪过就记住，只有跟左栏撞成同一个目录时才重定位
            first = not getattr(self.dual, "touched", False)
            if first or not os.path.isdir(self.dual.cwd) or \
                    os.path.normcase(self.dual.cwd) == os.path.normcase(self.cwd):
                parent = os.path.dirname(self.cwd.rstrip("\\/"))
                self.dual.set_path(parent if os.path.isdir(parent) else self.cwd)
            else:
                self.dual.reload()
            self.dual.setVisible(True)

            right = max(300, min(520, total // 3))
            self.splitter.setSizes([side, max(240, total - side - right), 0, right])
            self.statusBar().showMessage(
                "双栏模式：右栏里右键「复制到左栏/移动到左栏」，或直接把文件拖过去"
                "（按住 Shift 拖 = 移动）", 6000)
        else:
            self.dual.setVisible(False)
            self.preview_enabled = bool(getattr(self, "_preview_before_dual", True))
            self.preview.setVisible(self.preview_enabled)
            if self.preview_enabled:
                want_w = max(self.PREVIEW_MIN_W, min(320, total // 4))
                self.splitter.setSizes([side, max(240, total - side - want_w), want_w, 0])
                self._fit_preview_width()
            else:
                self.splitter.setSizes([side, max(240, total - side), 0, 0])

        self._sync_dual_button()
        self._sync_preview_toggle()
        # 双栏时把预览的眼睛按钮收起来，否则它会压住右栏底部
        try:
            self.preview_toggle.setVisible(not self.dual.isVisible())
        except AttributeError:
            pass
        self._place_collapse_btn()      # 双栏占据右侧时，折叠三角要躲起来

    def _sync_dual_button(self):
        """工具栏双栏按钮的高亮（跟随主题）。"""
        btn = getattr(self, "btn_dual", None)
        if btn is None:
            return
        on = self.dual.isVisible()
        btn.setChecked(on)
        c = getattr(self, "_c", THEMES["light"])
        btn.setStyleSheet(
            f"background:{c['accent_bg']}; border-radius:6px;" if on else "")

    def _on_dual_transfer(self, paths, dest, move):
        """右栏拖入文件（或右栏自己发起的搬运）。"""
        self._start_transfer(paths, dest, move)

    def _on_dual_copy_to_left(self, paths, move):
        """右栏 -> 左栏：目标就是左栏当前目录。"""
        self._start_transfer(paths, self.cwd, move)

    def action_copy_to_dual(self):
        sel = self.selected_paths()
        if sel:
            self._start_transfer(sel, self.dual.cwd, False)

    def action_move_to_dual(self):
        sel = self.selected_paths()
        if sel:
            self._start_transfer(sel, self.dual.cwd, True)

    def _start_transfer(self, paths, dest, move=False):
        """统一入口：复制/移动一批文件到目标目录（后台线程 + 进度条）。"""
        if not paths:
            return
        dest = os.path.abspath(dest)
        if not os.path.isdir(dest):
            self.statusBar().showMessage(f"目标目录不存在：{dest}", 5000)
            return
        # 目标就是源目录 -> 跳过，免得自己复制自己复制出一堆"副本"
        todo = [p for p in paths
                if os.path.normcase(os.path.dirname(os.path.abspath(p)))
                != os.path.normcase(dest)]
        if not todo:
            self.statusBar().showMessage("目标就是源目录，无需操作", 4000)
            return
        self._op_kind = "移动" if move else "复制"
        self.statusBar().showMessage(f"正在{self._op_kind} {len(todo)} 项到 {dest} …")
        if move:
            self.worker.do_move(list(todo), dest)
        else:
            self.worker.do_copy(list(todo), dest)

    def toggle_preview(self):
        self._cascade_auto_closed = False     # 用户自己开关过，就不再自动打开
        # 双栏开着的时候，F12 先把双栏收起来再说预览
        if self.dual.isVisible():
            self.set_dual(False)
            return
        self.preview_enabled = not self.preview_enabled
        self.preview.setVisible(self.preview_enabled)
        self._sync_preview_toggle()
        self._place_collapse_btn()
        if self.preview_enabled:
            sel = self.selected_paths()
            self.request_preview(sel[0] if sel else self.cwd, force=True)
            # 重新打开时也要守住「不超过 1/3」的宽度
            self._fit_preview_width(sel[0] if sel else self.cwd)
            self._clamp_preview_width()
        else:
            self.preview_scanner.cancel()
            self.preview.stop_media()

    def _sync_preview_toggle(self):
        """右下角预览开关的图标、提示和配色，随主题与开关状态刷新。"""
        btn = getattr(self, "preview_toggle", None)
        if btn is None:
            return
        c = getattr(self, "_c", THEMES["light"])
        on = self.preview_enabled
        btn.setIcon(QIcon(_view_pixmap("eye" if on else "eye_off", 16, c["dim"])))
        btn.setToolTip("隐藏预览窗格 (F12)" if on else "显示预览窗格 (F12)")
        btn.setStyleSheet(
            f"QToolButton{{background:{c['alt_bg']};"
            f"border:1px solid {c['border2']};border-radius:14px;}}"
            f"QToolButton:hover{{background:{c['hover']};"
            f"border-color:{c['accent2']};}}")
        btn.raise_()
        self._place_preview_toggle()

    def toggle_list_collapsed(self) -> None:
        """把文件列表整块收起 / 展开（空间让给预览，侧栏宽度不动）。"""
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        total = sum(sizes) or self.splitter.width()
        tail = [0] * (len(sizes) - 3)

        if self.stack.isVisible():
            self._list_w = sizes[1] or 420
            self._sidebar_w = sizes[0]
            self.stack.hide()
            self.collapse_btn.set_collapsed(True)
            self.splitter.setSizes([self._sidebar_w, 0,
                                    max(60, total - self._sidebar_w)] + tail)
        else:
            self.stack.show()
            self.collapse_btn.set_collapsed(False)
            s0 = getattr(self, "_sidebar_w", sizes[0]) or sizes[0]
            s1 = self._list_w or 420
            self.splitter.setSizes([s0, s1, max(60, total - s0 - s1)] + tail)
        self._place_collapse_btn()

    def _place_collapse_btn(self) -> None:
        """把小三角贴在"列表 | 预览"那条缝上，竖直居中。"""
        btn = getattr(self, "collapse_btn", None)
        cw = self.centralWidget()
        if btn is None or cw is None:
            return
        if btn.parent() is not cw:
            # 建它的时候 centralWidget 还没设好，parent 会是 None（变成独立窗口）
            btn.setParent(cw)

        sizes = self.splitter.sizes()
        dual_w = sizes[3] if len(sizes) > 3 else 0
        # 级联视图有自己的收起三角，这个就不要再叠上去
        show = (self.preview.isVisible() and dual_w <= 1
                and self.splitter.count() >= 3
                and self.view_mode != self.VIEW_CASCADE)

        # 先摆位置再决定显示，避免"先返回、位置停在 (0,0)"
        x = (sizes[0] + sizes[1] - btn.width() // 2) if len(sizes) >= 3 else 0
        btn.move(max(0, x), max(0, (cw.height() - btn.height()) // 2))
        btn.setVisible(show)
        if show:
            btn.raise_()

    def _place_preview_toggle(self):
        btn = getattr(self, "preview_toggle", None)
        cw = self.centralWidget()
        if btn is None or cw is None:
            return
        bottom = 16
        if getattr(self, "progress", None) is not None and self.progress.isVisible():
            bottom += self.progress.height() + 8
        btn.move(cw.width() - btn.width() - 16, cw.height() - btn.height() - bottom)
        btn.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_preview_toggle()
        self._place_collapse_btn()
        self._refit_preview_on_resize()
        # 级联模式下：窗口尺寸变了（最大化/还原/拉边框）就重算一次，
        # 保证列表完整可见，代价是视频窗格跟着变——用户要的就是这个优先级
        if (getattr(self, "view_mode", None) == self.VIEW_CASCADE
                and getattr(self, "preview_enabled", False)
                and hasattr(self, "cascade")):
            self._schedule_cascade_fit()

    def _refit_preview_on_resize(self) -> None:
        """窗口变宽变窄时，预览窗格宽度跟着重算。

        之前只在窗口变窄时"收一下"（1/3 约束），窗口拉大时宽预览还是原样——
        看视频时窗口放大了、画面却不跟着变大。现在统一按当前内容重算：
        宽预览（视频/音频/文本）跟着窗口伸缩，窄预览仍受 1/3 约束，
        手动拖过分隔条的一律不动（_fit_preview_width 里会直接返回）。
        """
        if not self.preview_enabled:
            return
        path = getattr(self.preview, "path", "") or self.cwd
        self._fit_preview_width(path)

    def _build_sidebar(self):
        """左侧栏：常用目录 + 所有磁盘分区。"""
        panel = QFrame()
        panel.setObjectName("sidebar")
        panel.setMinimumWidth(150)
        panel.setStyleSheet(
            "QFrame#sidebar{background:#FAFAFA;border-right:1px solid #E0E0E0;}")
        self._sidebar_frame = panel      # 主题切换时要重刷（否则列表底部
                                         # 露出的面板空隙在夜间模式下是白条）

        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(0)

        self.side_list = QListWidget()
        # 图标基准尺寸：收藏夹条目按这个渲染，位置/盘符用同样的基准，
        # 三者看起来才一样大（不设的话收藏夹走样式默认值，比旁边大一圈）
        self.side_list.setIconSize(QSize(20, 20))
        self.side_list.setFrameShape(QFrame.Shape.NoFrame)
        self.side_list.setSpacing(1)
        self.side_list.setUniformItemSizes(False)
        self.side_list.setMouseTracking(True)
        # 记录哪些分组处于收起状态；「位置」默认收起，让侧栏更紧凑
        self._side_collapsed = {"home"}
        self._side_groups = []
        self.side_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.side_list.customContextMenuRequested.connect(
            self._side_context_menu)
        self.side_list.itemClicked.connect(self._side_clicked)
        self.side_list.setStyleSheet(
            "QListWidget{background:transparent;}"
            "QListWidget::item{border-radius:6px;margin:1px 6px;padding:2px;}"
            "QListWidget::item:hover{background:#EEEEEE;}"
            "QListWidget::item:selected{background:#BBDEFB;color:#0D47A1;}")
        v.addWidget(self.side_list, 1)

        # 开关按钮不放这里——侧栏隐藏后按钮也跟着消失，
        # 就再也点不回来了。实际放在工具栏（_build_toolbar）。
        self.side_toggle = None

        self.refresh_drives()
        return panel

    def refresh_drives(self):
        """重新枚举磁盘与快捷目录，保留当前选中项。"""
        if not hasattr(self, "side_list"):
            return
        current = self.cwd
        self.side_list.blockSignals(True)
        self.side_list.clear()
        self._drive_items = []
        self._drive_widgets = []
        self._side_groups = []

        try:
            drives = list_drives()
        except Exception:
            drives = []

        homes = [d for d in drives if d.kind == "home"]
        disks = [d for d in drives if d.kind != "home"]

        def add(d: DriveInfo):
            # 用自定义 widget 把「盘符 + 容量」合并成一条，
            # 容量用图形条表示，不再额外占一行列表项
            is_home = d.kind == "home"
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, d.root)
            # 分区项要放得下 widget（图标 + 两行 + 容量条，46px）；
            # 位置项没有容量条，用矮得多的紧凑样式
            item.setSizeHint(QSize(0, 30 if is_home else 46))
            widget = DriveItemWidget(d, compact=is_home)
            self.side_list.addItem(item)
            self.side_list.setItemWidget(item, widget)
            self._drive_widgets.append((item, widget))
            self._drive_items.append(d)

        def emit(group):
            """按该组的收起状态决定是否真正加入列表。"""
            return group not in self._side_collapsed

        if disks:
            # 盘符在最上（最高频入口），收藏夹紧随其后，位置放最后
            self._side_header("此电脑", group="disk")
            for d in disks:
                if emit("disk"):
                    add(d)

        # 收藏夹
        favs = load_favorites()
        if favs:
            self._side_header("收藏夹", group="fav")
            for p in favs:
                if emit("fav"):
                    self._add_fav_item(p)

        if homes:
            self._side_header("位置", group="home")
            for d in homes:
                if emit("home"):
                    add(d)

        self.side_list.blockSignals(False)
        # 新建出来的条目带的是浅色默认配色，这里按当前主题刷一遍。
        # 否则夜间模式启动、或切换分组重建侧栏时，盘符/位置名会是深色字，
        # 压在深色底上几乎看不见。
        c = getattr(self, "_c", THEMES["light"])
        for _item, widget in self._drive_widgets:
            widget.apply_theme(c)
        self._sync_side_selection(current)

    def _side_header(self, text, group=None):
        """
        分组标题。带 group 时可点击展开/收起该组内容。

        收起状态存在 self._side_collapsed 里，重新枚举磁盘后仍保持。
        """
        collapsed = group in self._side_collapsed
        it = QListWidgetItem(text)
        f = it.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        f.setBold(True)
        it.setFont(f)
        it.setForeground(QColor("#78909C"))
        it.setData(Qt.ItemDataRole.UserRole, None)      # 不可导航
        it.setData(Qt.ItemDataRole.UserRole + 1, group)  # 存组名
        it.setData(Qt.ItemDataRole.UserRole + 2, collapsed)
        # 箭头提示可展开/收起
        # 箭头：收起状态 -> 向下（提示可展开）；展开状态 -> 向上（提示可收起）
        it.setIcon(QIcon(_arrow_pixmap(
            "down" if collapsed else "up", 12, "#90A4AE")))
        it.setFlags(Qt.ItemFlag.ItemIsEnabled)         # 可点击（但不可选中）
        it.setSizeHint(QSize(0, 22))
        if group:
            self._side_groups.append((group, it))
        self.side_list.addItem(it)
        return it
        return it

    def _sync_side_selection(self, path: str):
        """让侧栏跟随当前目录高亮对应项。"""
        path = os.path.abspath(path)
        best = -1
        best_len = -1
        for i in range(self.side_list.count()):
            it = self.side_list.item(i)
            root = it.data(Qt.ItemDataRole.UserRole)
            if not root:
                continue
            r = os.path.abspath(root)
            if path == r or path.startswith(r.rstrip("\\/") + os.sep):
                # 取最长匹配，避免 / 盘抢了 C:\Users 的高亮
                if len(r) > best_len:
                    best_len, best = len(r), i
        self.side_list.setCurrentRow(best)
        # 自定义 widget 不随列表项自动变色，需手动同步选中态
        for item, widget in getattr(self, "_drive_widgets", []):
            widget.set_active(item is self.side_list.currentItem())

    def _add_fav_item(self, path):
        """侧栏里的一条收藏项。"""
        name = os.path.basename(path.rstrip("\\/")) or path
        it = QListWidgetItem(name)          # 必须带文本，否则只显示图标
        it.setData(Qt.ItemDataRole.UserRole, path)
        it.setToolTip(path)
        it.setIcon(icon_for(path, os.path.isdir(path), 20))
        it.setSizeHint(QSize(0, 26))
        self.side_list.addItem(it)
        return it

    def _toggle_group(self, group):
        """展开/收起侧栏分组，然后重建侧栏。"""
        if not group:
            return
        if group in self._side_collapsed:
            self._side_collapsed.discard(group)
        else:
            self._side_collapsed.add(group)
        self.refresh_drives()

    def _side_clicked(self, item):
        # 分组标题：点击展开/收起
        group = item.data(Qt.ItemDataRole.UserRole + 1)
        if group:
            self._toggle_group(group)
            return
        root = item.data(Qt.ItemDataRole.UserRole)
        if root and os.path.isdir(root):
            self.navigate(root)

    def _side_context_menu(self, pos):
        item = self.side_list.itemAt(pos)
        if not item:
            return
        # 分组标题：给展开/收起菜单
        group = item.data(Qt.ItemDataRole.UserRole + 1)
        if group:
            m = QMenu(self)
            collapsed = group in self._side_collapsed
            m.addAction("展开" if collapsed else "收起",
                        lambda: self._toggle_group(group))
            m.exec(self.cursor().pos())
            return
        root = item.data(Qt.ItemDataRole.UserRole)
        if not root or not os.path.isdir(root):
            return
        m = QMenu(self)
        m.addAction("打开", lambda: self.navigate(root))
        m.addAction("在新窗口打开", lambda: self._open_in_new_window(root))
        # 收藏夹里已有的项给「取消收藏」
        if root in load_favorites():
            m.addAction("从收藏夹移除",
                        lambda: self._remove_favorite(root))
        else:
            m.addAction("加入收藏夹",
                        lambda: self._add_favorite(root))
        m.addAction("复制路径", lambda: self._copy_text(root))
        m.addSeparator()
        m.addAction("在资源管理器中打开", lambda: open_in_explorer(root))
        m.addAction("在此处打开命令行", lambda: open_terminal(root))
        m.addSeparator()
        m.addAction("属性", lambda: PropertiesDialog(root, self).exec())
        m.exec(self.cursor().pos())

    def _add_favorite(self, path):
        if add_favorite(path):
            self.refresh_drives()
            self.statusBar().showMessage(
                f"已收藏：{os.path.basename(path) or path}", 2000)

    def _remove_favorite(self, path):
        if remove_favorite(path):
            self.refresh_drives()
            self.statusBar().showMessage(
                f"已取消收藏：{os.path.basename(path) or path}", 2000)

    def toggle_sidebar(self):
        """
        显示/隐藏侧栏。

        开关按钮放在工具栏（btn_sidebar），侧栏自身内部不再放按钮——
        否则侧栏一隐藏按钮也跟着消失，用户再也点不回来。
        这里只改可见性，绝不禁用按钮。
        """
        sidebar = getattr(self, "sidebar", None)
        if sidebar is None:
            return
        sidebar.setVisible(not sidebar.isVisible())
        # 顺带把预览也收起来？不——预览是独立功能，保持原样。
        # 若侧栏隐藏后 splitter 宽度需要归还，Qt 会自动处理。

    def apply_light_theme(self):
        """应用当前主题（保留旧名以兼容既有调用点）。"""
        self._apply_theme(getattr(self, "theme", "light"))

    def _apply_theme(self, name: str):
        """切换主题并刷新所有内联着色的控件。"""
        self.theme = name if name in THEMES else "light"
        c = THEMES[self.theme]
        self._c = c
        self.setStyleSheet(build_qss(c))
        self._apply_tooltip_style(c)
        self._refresh_theme_icon()
        self._repaint_widgets_for_theme()
        try:
            self.cascade.apply_theme(c)
        except AttributeError:
            pass
        try:
            self.dual.apply_theme(c)
        except AttributeError:
            pass
        try:
            self.computer.apply_theme(c)
        except AttributeError:
            pass
        self._sync_dual_button()
        self._sync_view_buttons()
        self._sync_preview_toggle()

    def _apply_tooltip_style(self, c: dict):
        """
        让悬浮提示气泡跟随主题。

        tooltip 是独立的顶层窗口，不是主窗口的子控件，所以
        self.setStyleSheet(build_qss(...)) 里的 QToolTip 规则对它完全不生效
        —— 那行一直是死代码。结果气泡沿用系统原生配色，在深色环境下
        显示为一个小黑块，看起来就像"点一下就闪出来的小黑窗口"。
        只有应用级样式表 / 调色板才能管到它，这里两者都设一遍。
        """
        app = QApplication.instance()
        if app is None:
            return
        try:
            app.setStyleSheet(
                "QToolTip{background:%s;color:%s;border:1px solid %s;"
                "padding:4px 6px;}" % (c["bg"], c["fg"], c["border2"]))
        except Exception:
            pass
        try:
            pal = app.palette()
            pal.setColor(pal.ColorRole.ToolTipBase, QColor(c["bg"]))
            pal.setColor(pal.ColorRole.ToolTipText, QColor(c["fg"]))
            app.setPalette(pal)
        except Exception:
            pass

    def toggle_theme(self):
        """在浅色 / 夜间之间切换，并持久化选择。"""
        new = "dark" if getattr(self, "theme", "light") == "light" else "light"
        self._apply_theme(new)
        save_theme(new)
        self.statusBar().showMessage(
            "已切换到夜间主题" if new == "dark" else "已切换到浅色主题", 1500)

    def _repaint_widgets_for_theme(self):
        """
        刷新内联写死了颜色的控件。

        预览条目、容量条、侧栏分区这几处当初用 setStyleSheet 逐个设色，
        内联样式优先级高于全局 qss，不逐个重刷的话夜间主题下会
        出现深底深字完全看不清。
        """
        c = self._c
        try:
            for r in self.preview.body.findChildren(EntryRow):
                r.apply_theme(c)
            self.preview.apply_theme(c)
            for item, widget in getattr(self, "_drive_widgets", []):
                widget.apply_theme(c)
            self.side_list.setStyleSheet(
                "QListWidget{background:%s;}"
                "QListWidget::item{border-radius:6px;margin:1px 6px;padding:2px;}"
                "QListWidget::item:hover{background:%s;}"
                "QListWidget::item:selected{background:%s;color:%s;}"
                % (c["bg"], c["hover"], c["accent_bg"], c["sel_fg"]))
        except Exception:
            pass
        # 顶栏 / 面包屑条 / 状态标签 / 空目录页当初写死了浅色内联样式，
        # 不重刷的话夜间模式下这些区域仍是白底 —— 界面看起来"花的"
        try:
            self._nav_frame.setStyleSheet(
                "QFrame{background:%s;border-bottom:1px solid %s;}"
                % (c["alt_bg"], c["border2"]))
            self._crumb_frame.setStyleSheet(
                "QFrame{background:%s;border-bottom:1px solid %s;}"
                % (c["bg"], c["grid"]))
            self._sidebar_frame.setStyleSheet(
                "QFrame#sidebar{background:%s;border-right:1px solid %s;}"
                % (c["alt_bg"], c["grid"]))
            self.status_label.setStyleSheet(
                f"color:{c['dim']};font-size:12px;")
            self._empty_widget.setStyleSheet(
                f"QWidget{{background:{c['bg']};}}")
            for lab in self._empty_widget.findChildren(QLabel):
                txt = lab.text()
                if txt == "此文件夹为空":
                    lab.setStyleSheet(f"font-size:16px;color:{c['dim']};")
                elif txt.startswith("把文件拖进来"):
                    lab.setStyleSheet(f"font-size:12px;color:{c['muted']};")
        except Exception:
            pass
        # 面包屑按钮是动态生成的，直接按当前路径重建一次最省事
        try:
            self._update_crumbs()
        except Exception:
            pass
        self._refresh_side_headers()
        self._refresh_preview_text()

    def _refresh_side_headers(self):
        """重刷侧栏分组标题颜色。"""
        c = self._c
        for row in range(self.side_list.count()):
            it = self.side_list.item(row)
            if it.data(Qt.ItemDataRole.UserRole + 1):
                it.setForeground(QColor(c["dim"]))

    def _refresh_preview_text(self):
        """让当前预览内容按新主题重绘一次。"""
        try:
            path = self.preview.path
            if not path:
                return
            self.preview._last_rendered = None      # 绕过去重，强制重绘
            if os.path.isdir(path):
                self.request_preview(path, force=True)
            else:
                self._dispatch_preview(path)
        except Exception:
            pass

    def _refresh_theme_icon(self):
        """更新主题按钮的图标与提示。"""
        btn = getattr(self, "btn_theme", None)
        if btn is None:
            return
        dark = getattr(self, "theme", "light") == "dark"
        # 当前是浅色 -> 显示月亮（提示可切到夜间）；反之显示太阳
        kind = "sun" if dark else "moon"
        color = "#FFD54F" if dark else "#78909C"
        btn.setIcon(QIcon(_arrow_pixmap(kind, 17, color)))
        btn.setToolTip("切换到浅色主题" if dark else "切换到夜间主题")

    def _empty_page(self):
        page = QWidget()
        # 底色/文字色跟主题走，_apply_theme 时会重刷（否则夜间模式下
        # 空目录页仍是刺眼的白底）
        c = getattr(self, "_c", THEMES["light"])
        page.setStyleSheet(f"QWidget{{background:{c['bg']};}}")
        l = QVBoxLayout(page)
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        big = QLabel("🗂")
        big.setStyleSheet("font-size:56px;background:transparent;")
        l.addWidget(big)
        t = QLabel("此文件夹为空")
        t.setStyleSheet(f"font-size:16px;color:{c['dim']};")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(t)
        s = QLabel("把文件拖进来，或用「新建文件夹」开始")
        s.setStyleSheet(f"font-size:12px;color:{c['muted']};")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(s)
        self._empty_widget = page
        return page

    def _nav_btn(self, kind, tip, slot):
        b = QToolButton()
        b.setIcon(QIcon(_arrow_pixmap(kind)))
        b.setToolTip(tip)
        b.setFixedSize(34, 34)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _install_shortcuts(self):
        def act(seq, slot):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.triggered.connect(slot)
            self.addAction(a)
            return a

        act("Alt+Left", self.go_back)
        act("Alt+Right", self.go_forward)
        act("Alt+Up", self.go_up)
        act("F5", self.refresh)
        act("Ctrl+L", self.begin_path_edit)
        act("Ctrl+G", self.dialog_goto)
        act("Ctrl+D", self.dialog_goto)
        act("Ctrl+N", self.action_new_folder)
        act("Ctrl+Shift+N", self.action_new_file)
        act("F2", self.action_rename)
        act("Delete", self.action_delete)
        act("Ctrl+C", self.action_copy)
        act("Ctrl+X", self.action_cut)
        act("Ctrl+V", self.action_paste)
        act("Ctrl+A", self.select_all)
        act("Ctrl+Shift+A", self.action_show_hidden)
        act("Backspace", self.go_up)
        act("Space", self.action_toggle_view)
        act("Alt+Enter", self.action_properties)
        act("F9", self.toggle_sidebar)
        act("Ctrl+R", self.refresh_drives)
        act("F1", self.action_about)
        act("F12", self.toggle_preview)
        act("Ctrl+Shift+D", self.toggle_dual)
        act("Ctrl+Alt+T", self.toggle_theme)

    # ---------------- 记住上次的位置与显示模式

    def _restore_state(self) -> None:
        """启动时恢复上次的目录、显示模式和排序。

        目录被删了/盘拔了就回主目录，不让程序卡在"不存在"的路径上。
        """
        st = load_state()
        mode = st.get("view_mode")
        if mode in (self.VIEW_ICON, self.VIEW_LIST,
                    self.VIEW_DETAIL, self.VIEW_CASCADE):
            self.view_mode = int(mode)
        key = st.get("sort_key")
        if key in ("name", "size", "mtime", "kind"):
            self.sort_key = key
        self.sort_desc = bool(st.get("sort_desc", False))

        path = st.get("cwd") or ""
        if not (path and os.path.isdir(path)):
            path = os.path.expanduser("~")
        self.navigate(path, push_history=True)
        # navigate 只负责渲染，列显示/隐藏和视图按钮要再同步一次
        self.set_view(self.view_mode)

    def _save_state(self) -> None:
        """把当前位置与显示模式写盘。导航/切视图/改排序时顺手记一笔。"""
        save_state({
            "cwd": self.cwd,
            "view_mode": int(self.view_mode),
            "sort_key": self.sort_key,
            "sort_desc": bool(self.sort_desc),
        })

    # ---------------- 导航

    def navigate(self, path: str, push_history=True, from_paste=False):
        if not path:
            return
        if path == COMPUTER_TOKEN:
            self.show_computer(push_history=push_history)
            return
        self._on_computer = False
        path = os.path.expandvars(os.path.expanduser(path))
        if not os.path.isabs(path):
            path = os.path.join(self.cwd, path)
        path = os.path.abspath(path)
        if os.path.isfile(path):
            path = os.path.dirname(path)
        if not os.path.isdir(path):
            self.show_message("路径不存在", f"找不到: {path}")
            self.path_edit.setText(self.cwd)
            return

        # 换驱动器时清空剪切/复制状态（源不可见）
        if os.path.splitdrive(path)[0].lower() != os.path.splitdrive(self.cwd)[0].lower():
            self.cut.clear()

        self.cwd = path
        if push_history:
            self.history.push(path)
        self.path_edit.setText(path)
        self.setWindowTitle(f"{os.path.basename(path) or path} — {APP_NAME} {APP_VERSION}")
        self.refresh()
        self._save_state()          # 记住这个位置，下次启动直接回来

    def refresh(self):
        if getattr(self, "_on_computer", False):
            self.computer.reload()
            self.computer.apply_theme(getattr(self, "_c", THEMES["light"]))
            self.status_label.setText(f"{self.computer.row_count()} 个分区")
            return
        res = scan_dir(self.cwd, show_hidden=self.show_hidden)
        if res.error:
            self.stack.setCurrentWidget(self._empty_widget)
            self.status_label.setText(res.error)
            self._sync_side_selection(self.cwd)
            return
        self._render(res)
        self._update_crumbs()
        self._update_nav_buttons()
        self._sync_side_selection(self.cwd)
        self.path_edit.setText(self.cwd)
        if self.preview_enabled:
            # 目录变了，若无选中则回到占位提示
            if not self.selected_paths():
                self.preview.show_placeholder()
            # 条目换了，预览宽度要按新列表重算
            self._fit_preview_width()
        self._place_collapse_btn()      # 分栏宽度变了，三角跟着挪

    def go_back(self):
        p = self.history.back()
        if p:
            self.navigate(p, push_history=False)

    def go_forward(self):
        p = self.history.forward()
        if p:
            self.navigate(p, push_history=False)

    def show_computer(self, push_history: bool = True):
        """「此电脑」盘符页：盘符根再往上的那一层。"""
        self.computer.reload()
        try:
            self.computer.apply_theme(getattr(self, "_c", THEMES["light"]))
        except (AttributeError, RuntimeError):
            pass
        self._on_computer = True
        self.stack.setCurrentWidget(self.computer)
        self.path_edit.setText("此电脑")
        self.setWindowTitle(f"此电脑 — {APP_NAME} {APP_VERSION}")
        self.status_label.setText(f"{self.computer.row_count()} 个分区")
        if push_history:
            self.history.push(COMPUTER_TOKEN)
        self._update_crumbs()
        self._update_nav_buttons()
        if self.preview_enabled:
            self.preview.show_placeholder()

    def go_up(self):
        # 盘符根上不再"上一级"（以前会算出 "C:"，再拼成 C://C: 报路径不存在），
        # 而是进「此电脑」选盘符页
        parent = parent_dir(self.cwd)
        if parent:
            self.navigate(parent)
        else:
            self.show_computer()

    def dialog_goto(self):
        dlg = GoToDialog(self.cwd, self)
        if dlg.exec():
            t = dlg.field.text().strip()
            if t:
                self.navigate(t)

    def _update_nav_buttons(self):
        self.btn_back.setEnabled(self.history.can_back)
        self.btn_fwd.setEnabled(self.history.can_forward)
        # 盘符根也能往上（去"此电脑"），只有已经在盘符页时才禁用
        self.btn_up.setEnabled(bool(parent_dir(self.cwd))
                               or not getattr(self, "_on_computer", False))

    # ---------------- 面包屑

    def _update_crumbs(self):
        if getattr(self, "_on_computer", False):
            while self.crumb_layout.count():
                it = self.crumb_layout.takeAt(0)
                w = it.widget()
                if w:
                    w.deleteLater()
            c = getattr(self, "_c", THEMES["light"])
            b = QPushButton("此电脑")
            b.setFlat(True)
            b.setStyleSheet(f"QPushButton{{border:none;background:transparent;"
                            f"color:{c['fg']};padding:3px 5px;}}")
            self.crumb_layout.addWidget(b)
            self.crumb_layout.addStretch()
            return
        while self.crumb_layout.count():
            it = self.crumb_layout.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()

        parts = self.cwd.replace("/", "\\").split("\\")
        acc = ""
        # 面包屑配色跟主题走（写死浅色的话，夜间模式下这一条会花掉）
        c = getattr(self, "_c", THEMES["light"])
        style_ok = (f"QPushButton{{border:none;background:transparent;"
                    f"color:{c['file_fg']};"
                    f"padding:3px 5px;border-radius:4px;}}"
                    f"QPushButton:hover{{background:{c['hover']};"
                    f"color:{c['accent']};}}")
        if self.cwd.startswith("\\\\"):
            parts = [""] + [p for p in parts if p]
        for i, part in enumerate(parts):
            if i == 0:
                acc = part + ("\\" if part else "")
            else:
                acc = (acc.rstrip("\\") + "\\" + part)
            b = QPushButton(part if part else "此电脑")
            b.setStyleSheet(style_ok)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFlat(True)
            target = acc if acc else os.environ.get("HOMEDRIVE", "C:") + "\\"
            b.clicked.connect(lambda _, p=target: self.navigate(p))
            self.crumb_layout.addWidget(b)
            if i < len(parts) - 1:
                sep = QLabel("\\")
                sep.setStyleSheet(f"color:{c['faint']};")
                self.crumb_layout.addWidget(sep)
        self.crumb_layout.addStretch()

    # ---------------- 渲染

    def _sorted(self, res: DirScan):
        return _sort_entries(res.dirs, res.files, self.sort_key, self.sort_desc)

    def _render(self, res: DirScan):
        # 重绘会把鼠标底下的条目一起销毁，连同它的悬浮气泡。
        # 不先收掉的话，气泡会在点击/切目录的瞬间闪一下（小窗口），
        # 在深色环境下就是一个突兀的小黑块。
        QToolTip.hideText()

        # 级联视图自己按列扫描目录，不走这里的列表渲染
        if self.view_mode == self.VIEW_CASCADE:
            self.stack.setCurrentWidget(self.cascade)
            # cwd 还等于最右列（比如按 F5 刷新）就原地重扫，别把用户
            # 已经展开的几层列收回去；导航到了别的目录才重置
            same_view = bool(self.cascade._paths) and \
                os.path.abspath(self.cascade._paths[-1]) == os.path.abspath(self.cwd)
            if same_view:
                self.cascade.reload()
            else:
                self.cascade.load(self.cwd)
            n = self.cascade.item_count()
            self.status_label.setText(f"共 {n:,} 个项目" if n else "此文件夹为空")
            return

        q = self.search.text().strip().lower()
        dirs, files = self._sorted(res)
        if q:
            dirs = [d for d in dirs if q in d[0].lower()]
            files = [f for f in files if q in f[0].lower()]

        total = len(dirs) + len(files)
        if total == 0:
            self.stack.setCurrentWidget(self._empty_widget)
            self.update_status()
            return
        self.stack.setCurrentWidget(
            self.icon_list if self.view_mode == self.VIEW_ICON else self.list_table)

        if self.view_mode == self.VIEW_ICON:
            self.icon_list.clear()
            for name, path in dirs:
                it = QListWidgetItem(icon_for(path, True, 48), name)
                it.setData(Qt.ItemDataRole.UserRole, path)
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
                # 不再给每个条目挂 tooltip：文件区是最常被鼠标扫过的地方，
                # 气泡一弹一收就是用户看到的那种"小窗口"。路径在地址栏、
                # 预览窗格和状态栏都能看到，这里不必再重复。
                self.icon_list.addItem(it)
            for name, path, size, mt in files:
                it = QListWidgetItem(icon_for(path, False, 48), name)
                it.setData(Qt.ItemDataRole.UserRole, path)
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
                self.icon_list.addItem(it)
        else:
            self.list_table.setRowCount(0)
            self.list_table.setRowCount(total)
            row = 0
            for name, path in dirs:
                self._fill_row(row, name, path, 0, "文件夹",
                               datetime.fromtimestamp(os.path.getmtime(path)
                                                      ).strftime("%Y/%m/%d %H:%M"),
                               True)
                row += 1
            for name, path, size, mt in files:
                self._fill_row(row, name, path, size,
                               f"{kind_of(name)}文件",
                               datetime.fromtimestamp(mt).strftime("%Y/%m/%d %H:%M"),
                               False)
                row += 1
            # 行顺序已经由 _sorted 排好，不要再让 Qt 内建排序插一脚
            self._connect_table_selection()

        size_txt = f"共 {total:,} 个项目"
        if q:
            size_txt += f"（已筛选）"
        elif res.total_size:
            size_txt += f"，{human_size(res.total_size)}"
        if res.truncated:
            size_txt += "  ·  目录过大，仅显示部分内容"
        self.status_label.setText(size_txt)

    def _fill_row(self, row, name, path, size, kind, mtime, is_dir):
        icon = QTableWidgetItem(icon_for(path, is_dir, 32), name)
        icon.setData(Qt.ItemDataRole.UserRole, path)
        icon.setFlags(icon.flags() | Qt.ItemFlag.ItemIsEditable)
        self.list_table.setItem(row, 0, icon)
        size_item = QTableWidgetItem("" if is_dir else human_size(size))
        size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                   | Qt.AlignmentFlag.AlignVCenter)
        self.list_table.setItem(row, 1, size_item)
        self.list_table.setItem(row, 2, QTableWidgetItem(kind))
        self.list_table.setItem(row, 3, QTableWidgetItem(mtime))

    def _col_for_sort(self):
        return {"name": 0, "size": 1, "kind": 2, "mtime": 3}.get(self.sort_key, 0)

    # ---------------- 排序

    def _on_header_clicked(self, col: int):
        """点表头：同一列再点切换升降序，换列则回到升序。"""
        key = {0: "name", 1: "size", 2: "kind", 3: "mtime"}.get(col)
        if key is None:
            return
        if key == self.sort_key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = key
            self.sort_desc = False
        self._update_header_labels()
        self.refresh()
        self._save_state()

    def set_sort(self, key: str, desc: bool | None = None):
        """菜单 / 外部入口：指定排序字段，desc 为空时沿用当前方向。"""
        if key not in ("name", "size", "kind", "mtime"):
            return
        if desc is None:
            desc = self.sort_desc if key == self.sort_key else False
        self.sort_key = key
        self.sort_desc = bool(desc)
        self._update_header_labels()
        self.refresh()
        self._save_state()

    def _update_header_labels(self):
        """表头带上 ▲/▼，同时把排序设置同步给级联视图和图标视图。"""
        labels = ["名称", "大小", "类型", "修改时间"]
        col = {"name": 0, "size": 1, "kind": 2, "mtime": 3}.get(self.sort_key)
        if col is not None:
            labels[col] += " ▼" if self.sort_desc else " ▲"
        if hasattr(self, "list_table"):
            self.list_table.setHorizontalHeaderLabels(labels)
        if hasattr(self, "cascade"):
            self.cascade.sort_key = self.sort_key
            self.cascade.sort_desc = self.sort_desc

    def show_sort_menu(self):
        """图标/级联视图没有表头，从菜单里改排序。"""
        m = QMenu(self)
        for key, label in (("name", "名称"), ("size", "大小"),
                           ("kind", "类型"), ("mtime", "修改时间")):
            mark = "  ✓" if key == self.sort_key else ""
            m.addAction(f"按{label}{mark}",
                        lambda _=False, k=key: self.set_sort(k))
        m.addSeparator()
        m.addAction("升序" + ("  ✓" if not self.sort_desc else ""),
                    lambda: self.set_sort(self.sort_key, False))
        m.addAction("降序" + ("  ✓" if self.sort_desc else ""),
                    lambda: self.set_sort(self.sort_key, True))
        m.exec(self.cursor().pos())

    def _add_sort_submenu(self, menu: QMenu):
        """往给定菜单里挂一个「排序方式」子菜单，主菜单和右键菜单共用。"""
        sub = menu.addMenu("排序方式")
        for key, label in (("name", "名称"), ("size", "大小"),
                           ("kind", "类型"), ("mtime", "修改时间")):
            act = sub.addAction(label + ("  ✓" if key == self.sort_key else ""))
            act.triggered.connect(lambda _=False, k=key: self.set_sort(k))
        sub.addSeparator()
        a_asc = sub.addAction("升序" + ("  ✓" if not self.sort_desc else ""))
        a_asc.triggered.connect(lambda: self.set_sort(self.sort_key, False))
        a_desc = sub.addAction("降序" + ("  ✓" if self.sort_desc else ""))
        a_desc.triggered.connect(lambda: self.set_sort(self.sort_key, True))
        return sub

    def _table_item(self, row):
        return self.list_table.item(row, 0)

    # ---------------- 视图模式

    def set_view(self, mode: int):
        self.view_mode = mode
        # 级联视图横着要摆好几列，预览窗格默认收起，把宽度让给列表。
        # 用户进来后仍可点右下角按钮或按 F12 手动打开。
        self._cascade_fit_done = False      # 每次进级联重新算一次
        if mode == self.VIEW_CASCADE and self.preview_enabled:
            self.toggle_preview()
            # 记一笔"这是自动收起的"：之后在级联里选中视频/音频/文本，
            # 可以自动再打开，让预览的表现和别的视图一致
            self._cascade_auto_closed = True
        elif mode != self.VIEW_CASCADE:
            self._cascade_auto_closed = False
            # 在级联里被自动收起的预览，切到别的视图要还回来，
            # 否则图标/列表视图没有预览，列表/预览交界那个小三角也不见了
            if not self.preview_enabled and getattr(self, "_preview_hid_by_cascade", False):
                self.toggle_preview()
            self._preview_hid_by_cascade = False
            # 离开级联就把收起的列还原，下次进来还是正常多列
            self.preview.setMaximumWidth(16777215)
            self._preview_manual = False
        self._sync_view_buttons()

        self.list_table.setColumnHidden(1, mode != self.VIEW_DETAIL)
        self.list_table.setColumnHidden(2, mode != self.VIEW_DETAIL)
        self.list_table.setColumnHidden(3, mode != self.VIEW_DETAIL)
        if mode == self.VIEW_DETAIL:
            self.list_table.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.ResizeMode.Interactive)
            self.list_table.horizontalHeader().setDefaultSectionSize(280)
        elif mode != self.VIEW_CASCADE:
            self.list_table.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.ResizeMode.Stretch)
        self.refresh()
        self._save_state()          # 显示模式也一起记住

    def _sync_view_buttons(self):
        """高亮当前视图按钮；底色取自当前主题，深色下才不会亮得刺眼。"""
        c = getattr(self, "_c", THEMES["light"])
        modes = [self.VIEW_ICON, self.VIEW_LIST, self.VIEW_DETAIL, self.VIEW_CASCADE]
        for i, b in enumerate(getattr(self, "_view_btns", [])):
            active = (i < len(modes) and modes[i] == self.view_mode)
            b.setStyleSheet(
                f"background:{c['accent_bg']}; border-radius:6px;" if active else "")

    def nav_parent_view_buttons(self):
        return getattr(self, "_view_btns", [])

    def action_toggle_view(self):
        order = [self.VIEW_ICON, self.VIEW_DETAIL, self.VIEW_LIST, self.VIEW_CASCADE]
        i = order.index(self.view_mode) if self.view_mode in order else 0
        self.set_view(order[(i + 1) % len(order)])

    # ---------------- 选择

    def selected_paths(self) -> list[str]:
        if self.view_mode == self.VIEW_CASCADE:
            return self.cascade.selected_paths()
        if self.view_mode == self.VIEW_ICON:
            out = []
            for it in self.icon_list.selectedItems():
                p = it.data(Qt.ItemDataRole.UserRole)
                if p:
                    out.append(p)
            return out
        out = []
        for idx in self.list_table.selectionModel().selectedRows() if \
                self.list_table.selectionModel() else []:
            it = self.list_table.item(idx.row(), 0)
            if it:
                p = it.data(Qt.ItemDataRole.UserRole)
                if p:
                    out.append(p)
        return out

    def select_all(self):
        if self.view_mode == self.VIEW_CASCADE:
            self.cascade.select_all()
        elif self.view_mode == self.VIEW_ICON:
            self.icon_list.selectAll()
        else:
            self.list_table.selectAll()

    def update_status(self):
        sel = self.selected_paths()
        if sel:
            total = 0
            for p in sel:
                try:
                    if os.path.isfile(p):
                        total += os.path.getsize(p)
                except OSError:
                    pass
            txt = f"已选择 {len(sel)} 个项目"
            if total:
                txt += f"，{human_size(total)}"
            self.status_label.setText(txt)
        else:
            self.refresh_status_only()

    def refresh_status_only(self):
        if self.view_mode == self.VIEW_CASCADE:
            n = self.cascade.item_count()
            self.status_label.setText(f"共 {n:,} 个项目" if n else "此文件夹为空")
            return
        self.status_label.setText(f"共 {self.icon_list.count() or self.list_table.rowCount():,} 个项目"
                                  if self.stack.currentWidget() is not self._empty_widget
                                  else "此文件夹为空")

    # ---------------- 事件

    def on_double_click(self, item):
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if not path:
            return
        if os.path.isdir(path):
            self.navigate(path)
        else:
            open_in_explorer(path)

    def on_search(self, text):
        self.refresh()

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent):
        self._drop(e)

    def _drag_enter(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def _drop_target(self, e):
        """落点若是文件夹行，返回该文件夹路径；否则回到当前目录。"""
        view = self.stack.currentWidget()
        pos = e.position().toPoint()
        path = None
        if view is self.list_table:
            idx = self.list_table.indexAt(pos)
            if idx.isValid():
                it = self.list_table.item(idx.row(), 0)
                if it is not None:
                    path = it.data(Qt.ItemDataRole.UserRole)
        elif view is self.icon_list:
            it = self.icon_list.itemAt(pos)
            if it is not None:
                path = it.data(Qt.ItemDataRole.UserRole)
        if path and os.path.isdir(path):
            return path
        return None

    def _drop(self, e):
        if not e.mimeData().hasUrls():
            return
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        if not paths:
            return
        e.acceptProposedAction()
        dest = self._drop_target(e) or self.cwd
        # 自己拖自己 → 移动；从别的程序拖进来 → 复制（保持原有行为）
        if e.mimeData().hasFormat(INTERNAL_MIME):
            self.move_paths(paths, dest)
        else:
            self.copy_paths(paths, dest)

    def _begin_drag(self, view, pos):
        """手动发起拖拽：QTableWidget 的内建拖拽拿不到文件 URL。"""
        row = -1
        item = None
        if view is self.icon_list:
            item = self.icon_list.itemAt(pos)
            if item is None:
                return
            path = item.data(Qt.ItemDataRole.UserRole)
        else:
            idx = self.list_table.indexAt(pos)
            if not idx.isValid():
                return
            row = idx.row()
            item = self.list_table.item(row, 0)
            if item is None:
                return
            path = item.data(Qt.ItemDataRole.UserRole)
        if not path:
            return

        # 拖的是没选中的项 → 先把它变成唯一选中项，否则会拖走一堆没想拖的
        if path not in self.selected_paths():
            if view is self.icon_list:
                self.icon_list.clearSelection()
                item.setSelected(True)
            else:
                self.list_table.clearSelection()
                self.list_table.selectRow(row)

        sources = self.selected_paths() or [path]
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(s) for s in sources])
        md.setData(INTERNAL_MIME, b"1")
        drag = QDrag(view)
        drag.setMimeData(md)
        # 带个图标当拖影，否则默认只有一个小光标，看不出正在拖东西
        try:
            pm = icon_for(sources[0], os.path.isdir(sources[0]), 48)
            if not pm.isNull():
                drag.setPixmap(pm)
                drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        except Exception:
            pass
        # 两个动作都允许：按住 Ctrl 时系统会切成复制
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
                  Qt.DropAction.MoveAction)

    # ---------------- 动作

    def action_new_folder(self):
        dlg = NewFolderDialog(self)
        if dlg.exec():
            name = dlg.text()
            if not name:
                self.show_message("名称无效", "文件夹名不能为空，也不能包含 \\ / : * ? \" < > |")
                return
            path = unique_name(os.path.join(self.cwd, name))
            try:
                os.mkdir(path)
                self.refresh()
            except OSError as e:
                self.show_message("创建失败", str(e))

    def action_new_file(self):
        dlg = NewFolderDialog(self)
        dlg.setWindowTitle("新建文本文件")
        if dlg.exec():
            name = dlg.text()
            if not name:
                return
            if not os.path.splitext(name)[1]:
                name += ".txt"
            path = unique_name(os.path.join(self.cwd, name))
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("")
                self.refresh()
            except OSError as e:
                self.show_message("创建失败", str(e))

    def action_rename(self):
        sel = self.selected_paths()
        if len(sel) != 1:
            self.show_message("无法重命名", "请选中一个文件或文件夹")
            return
        old = sel[0]
        dlg = RenameDialog(os.path.basename(old), self)
        if not dlg.exec():
            return
        new = dlg.text()
        if not new or new == os.path.basename(old):
            return
        new_path = os.path.join(os.path.dirname(old), new)
        if os.path.exists(new_path):
            self.show_message("重命名失败", "已存在同名项目")
            return
        try:
            os.rename(old, new_path)
            self.refresh()
        except OSError as e:
            self.show_message("重命名失败", str(e))

    def action_delete(self):
        sel = self.selected_paths()
        if not sel:
            return
        self._confirm_delete(sel)

    def _confirm_delete(self, paths):
        names = "\n".join(f"· {os.path.basename(p)}" for p in paths[:8])
        more = f"\n… 另有 {len(paths) - 8} 项" if len(paths) > 8 else ""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("删除")
        box.setText(f"确定要删除这 {len(paths)} 个项目吗？\n\n{names}{more}")
        box.setInformativeText("它们会被移到回收站，可以从回收站还原。")
        trash_btn = box.addButton("移到回收站", QMessageBox.ButtonRole.DestructiveRole)
        del_btn = box.addButton("永久删除", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(trash_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is trash_btn:
            self.worker.do_delete(paths, trash=True)
        elif clicked is del_btn:
            self.worker.do_delete(paths, trash=False)
        else:
            return
        self.statusBar().showMessage("正在删除…")

    def action_copy(self):
        sel = self.selected_paths()
        if sel:
            self.clipboard = list(sel)
            self.cut.clear()
            self.statusBar().showMessage(
                f"已复制 {len(sel)} 个项目，按 Ctrl+V 粘贴", 4000)

    def action_cut(self):
        sel = self.selected_paths()
        if sel:
            self.cut = set(sel)
            self.clipboard = []
            self.statusBar().showMessage(
                f"已剪切 {len(sel)} 个项目，按 Ctrl+V 粘贴", 4000)

    def action_paste(self):
        if self.cut:
            self.move_paths(list(self.cut), self.cwd)
        elif self.clipboard:
            self.copy_paths(self.clipboard, self.cwd)

    def action_about(self):
        AboutDialog(self).exec()

    def action_show_hidden(self):
        self.show_hidden = not self.show_hidden
        self.statusBar().showMessage(
            "已显示隐藏项目" if self.show_hidden else "已隐藏隐藏项目", 2500)
        try:
            self.dual.set_show_hidden(self.show_hidden)
        except RuntimeError:
            pass
        self.refresh()

    def action_properties(self):
        sel = self.selected_paths()
        if len(sel) == 1:
            PropertiesDialog(sel[0], self).exec()
        elif sel:
            total = sum(os.path.getsize(p) for p in sel
                        if os.path.isfile(p) and os.path.exists(p))
            QMessageBox.information(
                self, "属性",
                f"已选择 {len(sel)} 个项目\n合计大小: {human_size(total)}")
        else:
            # 没有选中则看当前目录
            PropertiesDialog(self.cwd, self).exec()

    def show_main_menu(self):
        m = QMenu(self)
        m.addAction("新建文件夹", self.action_new_folder)
        m.addAction("新建文本文件", self.action_new_file)
        m.addSeparator()
        m.addAction("复制", self.action_copy)
        m.addAction("剪切", self.action_cut)
        m.addAction("粘贴", self.action_paste)
        m.addAction("重命名", self.action_rename)
        m.addAction("删除", self.action_delete)
        m.addSeparator()
        m.addAction("转到…", self.dialog_goto)
        m.addAction("在资源管理器中打开", lambda: open_in_explorer(self.cwd))
        m.addAction("在此处打开命令行", lambda: open_terminal(self.cwd))
        m.addAction("刷新", self.refresh)
        m.addSeparator()
        self._add_sort_submenu(m)
        m.addAction("显示隐藏文件" + ("  ✓" if self.show_hidden else ""),
                    self.action_show_hidden)
        m.addAction("预览窗格" + ("  ✓" if self.preview_enabled else ""),
                    self.toggle_preview)
        m.addAction("双栏模式" + ("  ✓" if self.dual.isVisible() else ""),
                    self.toggle_dual)
        if self.dual.isVisible():
            m.addAction("复制所选到右栏", self.action_copy_to_dual)
            m.addAction("移动所选到右栏", self.action_move_to_dual)
        m.addAction("属性", self.action_properties)
        m.addSeparator()
        m.addAction(f"关于 {APP_NAME}", self.action_about)
        m.addSeparator()
        m.addAction("退出", self.close)
        m.exec(self.cursor().pos())

    def show_context_menu(self, pos):
        if self.view_mode == self.VIEW_ICON:
            item = self.icon_list.itemAt(pos)
            if item and not item.isSelected():
                self.icon_list.clearSelection()
                item.setSelected(True)
            path = item.data(Qt.ItemDataRole.UserRole) if item else None
        else:
            idx = self.list_table.indexAt(pos)
            if idx.isValid() and not self.list_table.selectionModel().isSelected(idx):
                self.list_table.clearSelection()
                self.list_table.selectRow(idx.row())
            path = self._table_item(idx.row()).data(
                Qt.ItemDataRole.UserRole) if idx.isValid() else None

        self._popup_menu(path, self.cursor().pos())

    def _popup_menu(self, path, global_pos):
        """按是否选中条目弹出菜单；列表、图标、级联三种视图共用。"""
        m = QMenu(self)
        if path:
            m.addAction("打开", lambda: self.on_double_click(
                QListWidgetItem(icon_for(path, os.path.isdir(path)), "")))
            m.addAction("在新窗口打开",
                        lambda: self._open_in_new_window(path))
            m.addSeparator()
            m.addAction("复制", self.action_copy)
            m.addAction("剪切", self.action_cut)
            m.addAction("重命名", self.action_rename)
            m.addAction("删除", self.action_delete)
            m.addSeparator()
            m.addAction("复制路径", lambda: self._copy_text(path))
            if self.dual.isVisible():
                m.addAction("复制到右栏", self.action_copy_to_dual)
                m.addAction("移动到右栏", self.action_move_to_dual)
            # 收藏夹（只对文件夹有意义）
            if os.path.isdir(path):
                if path in load_favorites():
                    m.addAction("从收藏夹移除",
                                lambda: self._remove_favorite(path))
                else:
                    m.addAction("加入收藏夹",
                                lambda: self._add_favorite(path))
            m.addAction("在资源管理器中显示", lambda: self._reveal(path))
            m.addSeparator()
            m.addAction("属性", lambda: PropertiesDialog(path, self).exec())
        else:
            m.addAction("新建文件夹", self.action_new_folder)
            m.addAction("新建文本文件", self.action_new_file)
            m.addSeparator()
            m.addAction("粘贴", self.action_paste)
            m.addAction("选择全部", self.select_all)
            m.addSeparator()
            m.addAction("在资源管理器中打开", lambda: open_in_explorer(self.cwd))
            m.addAction("在此处打开命令行", lambda: open_terminal(self.cwd))
            m.addSeparator()
            m.addAction("刷新", self.refresh)
            m.addAction("显示隐藏文件" + ("  ✓" if self.show_hidden else ""),
                        self.action_show_hidden)
        # 排序和选中项无关，两个分支都挂上
        m.addSeparator()
        self._add_sort_submenu(m)
        m.exec(global_pos)

    # ---------------- 级联视图回调

    def _on_cascade_path(self, path: str):
        """级联展开到新目录：只同步地址/面包屑，不重建级联。"""
        if not path:
            return
        self.cwd = path
        self.path_edit.setText(path)
        self.setWindowTitle(
            f"{os.path.basename(path) or path} — {APP_NAME} {APP_VERSION}")
        self._update_crumbs()
        self._update_nav_buttons()
        self._sync_side_selection(path)

    def _schedule_cascade_fit(self) -> None:
        """窗口尺寸变化后重排一次（防抖 120ms，避免最大化动画期间狂调）。"""
        t = getattr(self, "_cascade_fit_timer", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._prelock_cascade_preview)
            self._cascade_fit_timer = t
        t.start(120)

    def _prelock_cascade_preview(self) -> None:
        """级联里开预览前先定宽：按"列要多宽"倒推出预览能占多少，然后锁死。

        先锁再显示，所以不会出现"撑宽→弹回"的闪现；列也不会被挤成一条缝。
        """
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        total = sum(sizes) or self.centralWidget().width()
        need = self.cascade.natural_total_width()
        floor = max(200, self.preview.minimumWidth())
        want = max(floor, total - sizes[0] - need - 24)   # 24 给竖向滚动条留位置
        # 级联里宽度说了算的是这里，先关掉"按内容自动定宽"，否则刚设好就被改回去
        self._preview_manual = True
        self._cascade_toggling = True
        self.preview.setMaximumWidth(want)
        self.splitter.setSizes([sizes[0], max(120, total - sizes[0] - want), want]
                               + [0] * (len(sizes) - 3))
        self._cascade_toggling = False
        QTimer.singleShot(0, self.cascade.keep_natural)

    def _on_cascade_parents_toggled(self, collapsed: bool) -> None:
        """级联收起/展开前面几级：把省出来的宽度给预览，或者还原。"""
        if not self.preview_enabled or self.view_mode != self.VIEW_CASCADE:
            return
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        total = sum(sizes) or self.centralWidget().width()
        tail = [0] * (len(sizes) - 3)
        if collapsed:
            last_w = self.cascade.last_column_width() or 300
            self._cascade_toggling = True
            self.preview.setMaximumWidth(16777215)
            self.splitter.setSizes([sizes[0], last_w, max(200, total - sizes[0] - last_w)] + tail)
            self._cascade_toggling = False
            QTimer.singleShot(0, self.cascade._place_edge)   # 宽度变了，三角跟着挪
        else:
            self._cascade_toggling = True
            self._prelock_cascade_preview()
            self._cascade_toggling = False
            QTimer.singleShot(0, self.cascade.refit)

    def _fit_cascade_preview(self) -> None:
        """级联里选中媒体后：把预览**只压不放**到一个刚好放得下所有列的宽度。

        只减不增是关键：预览不会再自己长回去，所以不会出现"压缩后又展开"的抽搐。
        列宽始终是自然值，一列都不会被压窄。
        """
        if not getattr(self, "preview_enabled", False):
            return
        if getattr(self, "view_mode", None) != self.VIEW_CASCADE:
            return
        # 启动时如果上次停在级联视图，resizeEvent 可能先于 splitter/cascade 创建，
        # 这里必须挡住——否则 show() 期间抛异常，窗口直接不出现（闪崩）
        if not hasattr(self, "cascade") or not hasattr(self, "splitter") \
                or not hasattr(self, "preview"):
            return
        sizes = self.splitter.sizes()
        if len(sizes) < 3:
            return
        total = sum(sizes) or self.centralWidget().width()
        need = self.cascade.natural_total_width()
        floor = max(190, self.preview.minimumWidth())
        want = max(floor, total - sizes[0] - need - 8)
        if want >= sizes[2]:                 # 现宽已经够窄，只卡上限
            self.preview.setMaximumWidth(want)
            self.cascade.keep_natural()
            return
        self._cascade_toggling = True
        # 先卡住上限，否则视频面板一显示会把预览撑宽、再被我们缩回来（闪一下）
        self.preview.setMaximumWidth(want)
        self.splitter.setSizes([sizes[0], max(160, total - sizes[0] - want), want]
                               + [0] * (len(sizes) - 3))
        self._cascade_toggling = False
        QTimer.singleShot(0, self.cascade.keep_natural)

    # ---------------- 路径：面包屑 / 输入框 两种形态
    def begin_path_edit(self) -> None:
        """把面包屑切成输入框（Ctrl+L 或点面包屑空白处）。"""
        self.path_edit.setText(self.cwd)
        self.crumb_host.hide()
        self.path_edit.show()
        self.path_edit.setFocus()
        self.path_edit.selectAll()

    def end_path_edit(self) -> None:
        self.path_edit.hide()
        self.crumb_host.show()

    def _commit_path_edit(self) -> None:
        text = self.path_edit.text().strip()
        self.end_path_edit()
        if text:
            self.navigate(text)

    def _on_cascade_selection(self, path: str):
        if path:
            self.update_status()
        if not path:
            if self.preview_enabled:
                self.preview.show_placeholder()
            return

        # 级联默认会把预览收起（列要横着摆）。但选中视频/音频/文本时，
        # 收起就等于"什么都看不到"——这时自动把它打开，表现和别的视图一致。
        if not self.preview_enabled:
            if self._cascade_auto_closed and preview_kind(path) in ("video", "audio", "text"):
                self.toggle_preview()      # 打开预览（内部会按当前选中项渲染）
                # 再按这次点中的文件强制渲染一遍并按类型定宽：
                # 自动打开时 selected_paths() 可能还没跟上，别被它带偏
                self.request_preview(path, force=True)
                self._fit_preview_width(path)
            return

        # 级联里选文件夹：级联本身就能看清目录结构，默认不占一块预览
        if (self.view_mode == self.VIEW_CASCADE and os.path.isdir(path)):
            if self.preview_enabled:
                self.preview.setMaximumWidth(16777215)   # 别把上限留在这儿
                self.toggle_preview()          # 收起预览，把宽度让给列（F12 可再开）
                # 记成"自动收起的"：之后点视频/音频要能自动再弹出来
                self._cascade_auto_closed = True
                self._preview_hid_by_cascade = True
            QTimer.singleShot(0, self.cascade.refit)
            return

        self.request_preview(path)

        if self.view_mode != self.VIEW_CASCADE:
            self._fit_preview_width(path)
            return

        # ---- 级联：按"预览里显示的是什么"决定宽度 ----
        kind = preview_kind(path)
        if kind in ("video", "audio", "text"):
            # 媒体/文本：先把预览压到刚好，保证列完整（点文件时不闪）
            self._prelock_cascade_preview()
            QTimer.singleShot(60, self._prelock_cascade_preview)
        else:
            # 文件夹 / 普通文件：预览内容本身窄，解除固定宽度，
            # 让它按内容重新定宽（之前被视频的宽度锁死，看起来像"被压扁"）
            self.preview.setMaximumWidth(16777215)
            self._preview_manual = False
            self._fit_preview_width(path)
            QTimer.singleShot(0, self.cascade.refit)

    def _cascade_context_menu(self, global_pos):
        sel = self.cascade.selected_paths()
        self._popup_menu(sel[0] if len(sel) == 1 else None, global_pos)

    def _open_in_new_window(self, path):
        w = Explorer()
        w.navigate(path)
        w.show()

    def _copy_text(self, text):
        QGuiApplication.clipboard().setText(text)
        self.statusBar().showMessage("路径已复制到剪贴板", 2500)

    def _reveal(self, path):
        d = path if os.path.isdir(path) else os.path.dirname(path)
        open_in_explorer(d)

    # ---------------- 后台任务回调

    def _on_delete_one(self, path):
        # 从界面里移除这一项
        if self.view_mode == self.VIEW_ICON:
            for i in range(self.icon_list.count() - 1, -1, -1):
                if self.icon_list.item(i).data(Qt.ItemDataRole.UserRole) == path:
                    self.icon_list.takeItem(i)
        else:
            for r in range(self.list_table.rowCount() - 1, -1, -1):
                it = self.list_table.item(r, 0)
                if it and it.data(Qt.ItemDataRole.UserRole) == path:
                    self.list_table.removeRow(r)
        self.statusBar().showMessage("已删除 1 项", 1200)

    def _on_delete_fail(self, path, reason):
        QMessageBox.warning(self, "删除失败", f"{os.path.basename(path)}\n{reason}")

    def _on_copy_progress(self, done, total, cur):
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.progress.setVisible(True)
            self.statusBar().showMessage(f"正在复制: {cur}")

    def _on_copy_done(self, ok, bad):
        self.progress.setVisible(False)
        self.cut.clear()
        kind = getattr(self, "_op_kind", "复制")
        self._op_kind = "复制"
        self.statusBar().showMessage(f"{kind}完成：成功 {ok} 项，失败 {bad} 项", 5000)
        self.refresh()
        self._refresh_dual()

    def _refresh_dual(self):
        """右栏开着就跟着刷新（复制/移动后两边列表都要更新）。"""
        try:
            if self.dual.isVisible():
                self.dual.reload()
        except RuntimeError:
            pass

    def copy_paths(self, sources, dest):
        if not sources:
            return
        dest = os.path.abspath(dest)
        self._op_kind = "复制"
        self.worker.do_copy(list(sources), dest)

    def move_paths(self, sources, dest):
        import shutil
        moved = failed = 0
        for s in sources:
            if os.path.abspath(s) == os.path.abspath(dest):
                continue
            try:
                d = unique_name(os.path.join(dest, os.path.basename(s)))
                shutil.move(s, d)
                moved += 1
            except OSError:
                failed += 1
        self.cut.clear()
        self.statusBar().showMessage(
            f"移动完成：成功 {moved} 项，失败 {failed} 项", 5000)
        self.refresh()
        self._refresh_dual()

    # ---------------- 杂项

    def show_message(self, title, text):
        QMessageBox.warning(self, title, text)

    def _check_empty(self):
        pass

    def closeEvent(self, event):
        """退出前停掉后台线程，否则进程不会真正结束。"""
        try:
            self.preview_scanner.cancel()
            self.preview_worker.quit()
            self.preview_worker.wait(1500)
        except (AttributeError, RuntimeError):
            pass
        try:
            self.worker.quit()
            self.worker.wait(1500)
        except (AttributeError, RuntimeError):
            pass
        super().closeEvent(event)

    def eventFilter(self, obj, event):
        # 事件过滤器装得比较早（面包屑在构造期就会收到事件），
        # 那时 icon_list 等控件还没建好，属性缺失直接吞掉即可
        try:
            return self._event_filter_impl(obj, event)
        except AttributeError:
            return False

    def _event_filter_impl(self, obj, event):
        # 点面包屑 → 变成可编辑的路径输入框
        if (obj is getattr(self, "_crumb_frame", None)
                or obj is getattr(self, "crumb_host", None)):
            if event.type() == QEvent.Type.MouseButtonPress:
                self.begin_path_edit()
                return True

        # 地址输入框：Esc 或失焦就退回面包屑形态
        if obj is getattr(self, "path_edit", None):
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.end_path_edit()
                return True
            if event.type() == QEvent.Type.FocusOut and self.path_edit.isVisible():
                self.end_path_edit()

        # 图标视图里按 F2 直接改名
        # 用 getattr 兜底：面包屑的过滤器装得早，构造期间 icon_list 可能还没建好
        if obj is getattr(self, "icon_list", None) and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_F2:
                self.action_rename()
                return True

        # 图标/列表视图：拖出和拖入都在这里处理。两个坑：
        #   1) 鼠标与拖放事件都是发给 viewport 的，不是发给 QListWidget /
        #      QTableWidget 本身，过滤器只装在控件上一个都收不到；
        #   2) viewport 默认不接受拖放，不显式 setAcceptDrops(True)，
        #      DragEnter / Drop 根本不会送到这里来——这是"拖动没反应"的原因。
        view = None
        if obj is self.icon_list or obj is self.icon_list.viewport():
            view = self.icon_list
        elif obj is self.list_table or obj is self.list_table.viewport():
            view = self.list_table
        if view is None:
            return super().eventFilter(obj, event)

        t = event.type()
        if t == event.Type.MouseButtonPress \
                and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        elif t == event.Type.MouseMove:
            if self._press_pos is not None \
                    and (event.buttons() & Qt.MouseButton.LeftButton):
                if (event.position().toPoint() - self._press_pos
                        ).manhattanLength() >= QApplication.startDragDistance():
                    pos = self._press_pos
                    self._press_pos = None
                    self._begin_drag(view, pos)
        elif t == event.Type.MouseButtonRelease:
            self._press_pos = None
        elif t == event.Type.DragEnter:
            return self._on_drag_enter(view, event)
        elif t == event.Type.DragMove:
            return self._on_drag_move(view, event)
        elif t == event.Type.DragLeave:
            self._clear_drop_highlight()
            return False
        elif t == event.Type.Drop:
            return self._on_drop_into(view, event)
        return super().eventFilter(obj, event)

    # ---------------- 拖放：移动 / 复制

    def _drop_dir_at(self, view, pos):
        """落点若压在文件夹行上，返回该文件夹；否则返回 None（落到当前目录）。"""
        if view is self.list_table:
            idx = view.indexAt(pos)
            if not idx.isValid():
                return None
            it = view.item(idx.row(), 0)
            path = it.data(Qt.ItemDataRole.UserRole) if it else None
        else:
            it = view.itemAt(pos)
            path = it.data(Qt.ItemDataRole.UserRole) if it else None
        if path and os.path.isdir(path):
            return path
        return None

    def _planned_action(self, e, dest):
        """
        对齐资源管理器的默认行为：
        - 按住 Ctrl → 复制；按住 Shift → 移动（优先于下面）
        - 都不按 → 同一个盘内移动，跨盘复制
        """
        mods = e.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            return Qt.DropAction.CopyAction
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return Qt.DropAction.MoveAction
        srcs = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        if not srcs or not dest:
            return Qt.DropAction.MoveAction
        s_drive = os.path.splitdrive(srcs[0])[0].lower()
        d_drive = os.path.splitdrive(dest)[0].lower()
        return (Qt.DropAction.MoveAction if s_drive == d_drive
                else Qt.DropAction.CopyAction)

    def _on_drag_enter(self, view, e):
        if not e.mimeData().hasUrls():
            e.ignore()
            return True
        dest = self._drop_dir_at(view, e.position().toPoint()) or self.cwd
        e.setDropAction(self._planned_action(e, dest))
        e.accept()
        return True

    def _on_drag_move(self, view, e):
        if not e.mimeData().hasUrls():
            e.ignore()
            return True
        dest = self._drop_dir_at(view, e.position().toPoint())
        self._set_drop_highlight(view, dest)
        act = self._planned_action(e, dest or self.cwd)
        e.setDropAction(act)
        e.accept()
        verb = "复制到" if act == Qt.DropAction.CopyAction else "移动到"
        self.statusBar().showMessage(f"{verb} {dest or self.cwd}")
        return True

    def _on_drop_into(self, view, e):
        if not e.mimeData().hasUrls():
            e.ignore()
            return True
        sources = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        self._clear_drop_highlight()
        if not sources:
            e.ignore()
            return True
        dest = self._drop_dir_at(view, e.position().toPoint()) or self.cwd
        # 拖回自己所在的目录，什么都不用做
        if any(os.path.abspath(s) == os.path.abspath(dest) for s in sources):
            e.ignore()
            return True
        act = self._planned_action(e, dest)
        e.setDropAction(act)
        e.accept()
        if act == Qt.DropAction.CopyAction:
            self.copy_paths(sources, dest)
        else:
            self.move_paths(sources, dest)
        return True

    def _set_drop_highlight(self, view, path):
        """拖动经过文件夹行时给点视觉反馈。"""
        self._clear_drop_highlight(keep_message=True)
        if not path:
            return
        c = getattr(self, "_c", THEMES["light"])
        brush = QBrush(QColor(c["accent_bg"]))
        if view is self.list_table:
            for r in range(view.rowCount()):
                it = view.item(r, 0)
                if it is not None and it.data(Qt.ItemDataRole.UserRole) == path:
                    it.setBackground(brush)
                    self._hl_item = it
                    return
        else:
            for i in range(view.count()):
                it = view.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == path:
                    it.setBackground(brush)
                    self._hl_item = it
                    return

    def _clear_drop_highlight(self, keep_message=False):
        if getattr(self, "_hl_item", None) is not None:
            try:
                self._hl_item.setBackground(QBrush())
            except RuntimeError:
                pass
            self._hl_item = None
        if not keep_message:
            self.statusBar().clearMessage()


# ---------------------------------------------------------------- 入口

def main():
    app = QApplication.instance() or QApplication(sys.argv if False else [])
    app.setApplicationName(APP_NAME)
    w = Explorer()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    import sys
    main()