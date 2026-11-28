# -*- coding: utf-8 -*-
"""computer_page.py —— 「此电脑」盘符选择页

从盘符根目录再往上，就是这一页：把本机所有分区列出来，单击进入。
左右两栏共用同一个控件：
    - 左栏：内容区新的一页（导航到"此电脑"时显示）
    - 右栏（双栏模式）：右栏里点 ↑ 到根之后继续往上也是这一页

只依赖 core.py（枚举盘符、容量格式化、图标），不反向依赖 main_window。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import core

# 历史栈里代表"此电脑"的哨兵值（不是真实目录，navigate 里识别）
COMPUTER_TOKEN = "::computer"


class DriveRow(QFrame):
    """一行分区：图标 + 盘符名 + 容量条 + 剩余/总量。"""

    activated = Signal(str)

    def __init__(self, info: "core.DriveInfo", parent=None):
        super().__init__(parent)
        self.setObjectName("driveRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.info = info
        self.root = info.root
        self.setToolTip(f"{info.label or info.name}\n单击进入 {info.root}")
        self._c = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        self.icon = QLabel()
        pm = core.drive_icon_pixmap(info, 28)
        # 盘符和「位置」都优先用系统图标（各位置目录的图标本身就不一样）
        qic = core.drive_system_icon(info.root)
        if not qic.isNull():
            sys_pm = qic.pixmap(QSize(64, 64))
            if not sys_pm.isNull():
                pm = sys_pm.scaled(
                    28, 28, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
        if not pm.isNull():
            self.icon.setPixmap(pm)
        self.icon.setFixedSize(28, 28)
        self.icon.setStyleSheet("background:transparent;")
        lay.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(4)

        self.name = QLabel(info.name)
        f = self.name.font()
        f.setBold(True)
        self.name.setFont(f)
        mid.addWidget(self.name)

        self.meta = QLabel("")
        if info.total:
            used = max(info.total - info.free, 0)
            self.bar = QProgressBar()
            self.bar.setRange(0, 100)
            self.bar.setValue(int(used * 100 / info.total))
            self.bar.setTextVisible(False)
            self.bar.setFixedHeight(6)
            mid.addWidget(self.bar)
            self.meta.setText(
                f"剩余 {core.human_size(info.free)} / 共 {core.human_size(info.total)}")
        else:
            # 主目录/桌面这类"位置"条目没有容量概念，直接显示它指向哪里
            self.bar = None
            self.meta.setText(info.root)
        mid.addWidget(self.meta)
        lay.addLayout(mid, 1)

    def apply_theme(self, c: dict) -> None:
        self._c = c
        self.setStyleSheet(f"""
QFrame#driveRow {{ background:{c['bg']}; border:1px solid {c['border']};
    border-radius:8px; }}
QFrame#driveRow:hover {{ background:{c['hover']}; border-color:{c['accent2']}; }}
QLabel {{ color:{c['fg']}; background:transparent; }}
QProgressBar {{ border:none; background:{c['grid']}; border-radius:3px; }}
QProgressBar::chunk {{ background:{c['accent2']}; border-radius:3px; }}
""")

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.root)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ComputerPage(QWidget):
    """盘符选择页：所有分区一列排开。"""

    driveActivated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._c = None
        self._rows: list[DriveRow] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.hint = QLabel("此电脑 · 单击分区进入（↑ 已到顶）")
        self.hint.setContentsMargins(14, 8, 14, 4)
        outer.addWidget(self.hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self._box = QVBoxLayout(holder)
        self._box.setContentsMargins(14, 4, 14, 14)
        self._box.setSpacing(8)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

        self.reload()

    def reload(self) -> None:
        """重新枚举分区（拔插 U 盘后刷新一下就更新）。"""
        while self._box.count():
            item = self._box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._rows = []
        try:
            drives = core.list_drives()
        except Exception:       # noqa: BLE001
            drives = []
        drives.sort(key=lambda d: (d.kind == "home", d.root.lower()))
        for d in drives:
            row = DriveRow(d)
            row.activated.connect(self.driveActivated)
            if self._c:
                row.apply_theme(self._c)
            self._box.addWidget(row)
            self._rows.append(row)
        self._box.addStretch(1)
        self.hint.setText(f"此电脑 · {len(drives)} 个分区，单击进入（↑ 已到顶）")

    def apply_theme(self, c: dict) -> None:
        self._c = c
        f = QFont(self.hint.font())
        f.setPointSizeF(max(7.5, f.pointSizeF() - 1))
        self.hint.setFont(f)
        self.hint.setStyleSheet(f"color:{c['muted']};background:transparent;")
        for row in self._rows:
            row.apply_theme(c)

    def row_count(self) -> int:
        return len(self._rows)
