# -*- coding: utf-8 -*-
"""dual_pane.py —— 双栏模式的右侧窗格

主窗口左边仍是原来的浏览区，右边多出一栏独立浏览另一个目录：

    ┌───────────┬──────────────┬─────────────┐
    │  侧栏     │  左栏(主区)  │  右栏(本窗格)│
    └───────────┴──────────────┴─────────────┘

右栏只做「看 + 搬」：自己记住当前目录、可以返回/上级/刷新，双击进入，
选中后把文件**复制/移动**到左栏，或者直接把文件拖过去（左→右、右→左都行）。

技术上只依赖 core.py（扫描、图标、回收站），不碰 main_window.py 的视图逻辑，
所以四种视图模式（大图标/列表/详情/级联）不受影响。
"""
from __future__ import annotations

import os
import re
import time

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDrag, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QStackedWidget,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
)

import core
from computer_page import COMPUTER_TOKEN, ComputerPage

COL_NAME, COL_SIZE, COL_TIME = 0, 1, 2


def _natural_key(name: str):
    """自然排序：文件2 排在 文件10 前面（与主列表保持一致的手感）。"""
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(p)) if p.isdigit() else (1, p) for p in parts if p != ""]


def _fmt_time(ts: float) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (OSError, ValueError, OverflowError):
        return ""


class _PathEdit(QLineEdit):
    """地址栏：回车跳转，Esc 还原，失焦且没改成功时也还原。"""

    escaped = Signal()

    def keyPressEvent(self, event):  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.escaped.emit()
            self.clearFocus()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.selectAll()          # 点进来直接全选，方便整段重输

    def focusOutEvent(self, event):  # noqa: N802 (Qt API)
        self.escaped.emit()      # 没按回车就离开 -> 恢复成当前目录
        super().focusOutEvent(event)


class _DualTable(QTableWidget):
    """能拖出、能拖入的表格。

    拖出用 URL 列表，主窗口左侧的拖放逻辑本来就是按 URL 接的，直接通用；
    拖入时按住 Shift 表示移动，否则复制（默认复制更安全，误拖不会丢文件）。
    """

    dropped = Signal(list, bool)          # (本地路径列表, 是否移动)

    def __init__(self, parent=None):
        super().__init__(0, 3, parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.viewport().setAcceptDrops(True)

    # -- 拖出 --
    def startDrag(self, supported_actions):  # noqa: N802 (Qt API)
        rows = sorted({it.row() for it in self.selectedItems()})
        paths = []
        for r in rows:
            item = self.item(r, COL_NAME)
            if item is not None:
                p = item.data(Qt.ItemDataRole.UserRole)
                if p:
                    paths.append(p)
        if not paths:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)

    # -- 拖入 --
    def _urls(self, mime) -> list:
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event):  # noqa: N802
        if self._urls(event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):  # noqa: N802
        if self._urls(event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802
        paths = self._urls(event.mimeData())
        if not paths:
            event.ignore()
            return
        move = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.dropped.emit(paths, move)
        event.acceptProposedAction()


class DualPane(QFrame):
    """右栏：独立浏览 + 与左栏互拷。"""

    closed = Signal()                 # 用户点了右上角的关闭
    transfer = Signal(list, str, bool)   # (路径, 目标目录, 是否移动) —— 由主窗口执行
    copyToLeft = Signal(list, bool)      # (路径, 是否移动) —— 目标 = 左栏当前目录

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dual")
        self.setMinimumWidth(260)

        self.cwd = os.path.expanduser("~")
        self._show_hidden = False
        self._hist: list[str] = []
        self._hist_index = -1
        self.touched = False        # 用户是否自己定位过（决定开双栏时的默认落点）
        self._at_drives = False     # 当前显示的是「此电脑」盘符页
        self._c = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- 顶部：导航 + 路径 ----
        head = QFrame()
        head.setObjectName("dualHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(6, 4, 6, 4)
        hl.setSpacing(2)

        self.btn_back = self._tool("←", "后退", self.go_back)
        self.btn_up = self._tool("↑", "上一级", self.go_up)
        self.btn_refresh = self._tool("⟳", "刷新", self.reload)
        for b in (self.btn_back, self.btn_up, self.btn_refresh):
            hl.addWidget(b)

        self.path_edit = _PathEdit()
        self.path_edit.setObjectName("dualPath")
        self.path_edit.setToolTip("可直接输入路径，回车跳转（Esc 撤销）")
        self.path_edit.returnPressed.connect(self._on_path_entered)
        self.path_edit.escaped.connect(self._revert_path)
        hl.addWidget(self.path_edit, 1)

        self.btn_close = self._tool("✕", "关闭双栏", self.closed.emit)
        hl.addWidget(self.btn_close)
        lay.addWidget(head)

        # ---- 中间：列表 ----
        self.table = _DualTable()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setIconSize(QSize(18, 18))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_SIZE, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_TIME, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_SIZE, 72)
        self.table.setColumnWidth(COL_TIME, 132)
        self.table.setHorizontalHeaderLabels(["名称", "大小", "修改时间"])
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_menu)
        self.table.itemSelectionChanged.connect(self._update_info)
        self.table.dropped.connect(self._on_dropped)

        self.computer = ComputerPage()
        self.computer.driveActivated.connect(self.set_path)
        self.body = QStackedWidget()
        self.body.addWidget(self.table)
        self.body.addWidget(self.computer)
        lay.addWidget(self.body, 1)

        # ---- 底部：计数 ----
        self.info = QLabel("")
        self.info.setObjectName("dualInfo")
        foot = QFrame()
        foot.setObjectName("dualFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(8, 2, 8, 2)
        fl.addWidget(self.info, 1)
        lay.addWidget(foot)

        self.apply_theme(None)

    # ------------------------------------------------------------ 小工具
    def _tool(self, text: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setAutoRaise(True)
        b.clicked.connect(slot)
        return b

    def apply_theme(self, c: dict | None) -> None:
        """跟随主窗口的主题（深浅两套）。"""
        self._c = c or self._c
        if not self._c:
            return
        c = self._c
        self.setStyleSheet(f"""
QFrame#dual {{ background:{c['alt_bg']}; border-left:1px solid {c['border']}; }}
QFrame#dualHead {{ background:{c['alt_bg']}; border-bottom:1px solid {c['border']}; }}
QFrame#dualFoot {{ background:{c['alt_bg']}; border-top:1px solid {c['border']}; }}
QLineEdit#dualPath {{ color:{c['fg']}; font-size:12px; background:transparent;
    border:1px solid transparent; border-radius:4px; padding:1px 4px; }}
QLineEdit#dualPath:hover {{ background:{c['bg']}; border-color:{c['border']}; }}
QLineEdit#dualPath:focus {{ background:{c['bg']}; border-color:{c['accent2']};
    color:{c['fg']}; }}
QLabel#dualInfo {{ color:{c['muted']}; font-size:11px; }}
QTableWidget {{ background:{c['bg']}; color:{c['fg']}; border:none;
    gridline-color:{c['grid']}; alternate-background-color:{c['alt_bg']}; }}
QTableWidget::item {{ padding:2px 4px; }}
QTableWidget::item:selected {{ background:{c['accent_bg']}; color:{c['sel_fg']}; }}
QHeaderView::section {{ background:{c['alt_bg']}; color:{c['dim']};
    border:none; border-bottom:1px solid {c['border']}; padding:3px 4px; }}
QToolButton {{ border:none; background:transparent; color:{c['dim']};
    padding:2px 5px; border-radius:4px; font-size:13px; }}
QToolButton:hover {{ background:{c['hover']}; color:{c['fg']}; }}
""")
        try:
            self.computer.apply_theme(c)
        except (AttributeError, RuntimeError):
            pass

    def set_show_hidden(self, flag: bool) -> None:
        if flag != self._show_hidden:
            self._show_hidden = flag
            self.reload()

    # ------------------------------------------------------------ 导航
    def resolve(self, raw: str) -> str:
        """把用户输入变成绝对路径。

        相对路径按**本栏当前目录**解析（不是进程工作目录）；
        顺手去掉粘贴时带上的引号和首尾空白。
        """
        text = (raw or "").strip().strip('"').strip("'").strip()
        if not text:
            return ""
        text = os.path.expandvars(os.path.expanduser(text))
        text = text.replace("/", "\\")
        if not os.path.isabs(text):
            text = os.path.join(self.cwd, text)
        return os.path.abspath(text)

    def set_path(self, path: str, push: bool = True) -> None:
        path = self.resolve(path)
        if not path or not os.path.isdir(path):
            self.info.setText(f"目录不存在：{path or path}")
            return
        self.cwd = path
        self.touched = True
        self._at_drives = False
        self.body.setCurrentWidget(self.table)
        if push:
            self._hist = self._hist[: self._hist_index + 1]
            if not self._hist or self._hist[-1] != path:
                self._hist.append(path)
            self._hist_index = len(self._hist) - 1
        self.reload()

    def go_back(self) -> None:
        if self._hist_index > 0:
            self._hist_index -= 1
            self.set_path(self._hist[self._hist_index], push=False)

    def show_drives(self) -> None:
        """显示「此电脑」盘符页（盘符根再往上的那一层）。"""
        self._at_drives = True
        self.computer.reload()
        if self._c:
            self.computer.apply_theme(self._c)
        self.body.setCurrentWidget(self.computer)
        self.path_edit.setText("此电脑")
        self.path_edit.setToolTip("此电脑 · 单击分区进入")
        self.path_edit.setCursorPosition(0)
        self.btn_up.setEnabled(False)
        self.info.setText(f"{self.computer.row_count()} 个分区")

    def parent_path(self) -> str:
        """上一级：普通目录返回父目录；盘符根返回「此电脑」哨兵；已在盘符页返回空。"""
        if self._at_drives:
            return ""
        return core.parent_dir(self.cwd) or COMPUTER_TOKEN

    def go_up(self) -> None:
        if self._at_drives:
            return
        parent = core.parent_dir(self.cwd)
        if parent:
            self.set_path(parent)
        else:
            # 盘符根再往上 = 选盘符
            self.show_drives()

    def _on_path_entered(self) -> None:
        text = self.path_edit.text()
        target = self.resolve(text)
        if target and os.path.isdir(target):
            self.set_path(target)
            self.table.setFocus()
        else:
            self.info.setText(f"目录不存在：{target or text}")
            self._revert_path()

    def _revert_path(self) -> None:
        text = "此电脑" if self._at_drives else self.cwd
        self.path_edit.setText(text)
        self.path_edit.setCursorPosition(len(text))

    def reload(self) -> None:
        if self._at_drives:
            self.computer.reload()
            if self._c:
                self.computer.apply_theme(self._c)
            self.btn_up.setEnabled(False)
            self.btn_back.setEnabled(self._hist_index > 0)
            self.info.setText(f"{self.computer.row_count()} 个分区")
            return
        res = core.scan_dir(self.cwd, show_hidden=self._show_hidden)
        self.path_edit.setText(self.cwd)
        self.path_edit.setToolTip(self.cwd)
        self.path_edit.setCursorPosition(len(self.cwd))   # 尾巴（当前文件夹名）优先可见
        self.btn_up.setEnabled(bool(self.parent_path()))

        rows = [(n, p, None, None) for n, p in sorted(res.dirs, key=lambda x: _natural_key(x[0]))]
        rows += [(n, p, s, m) for n, p, s, m in
                 sorted(res.files, key=lambda x: _natural_key(x[0]))]

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for r, (name, path, size, mtime) in enumerate(rows):
            is_dir = size is None
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.ItemDataRole.UserRole, path)
            try:
                name_item.setIcon(QIcon(core.icon_for(path, is_dir, 18)))
            except Exception:
                pass
            self.table.setItem(r, COL_NAME, name_item)

            size_item = QTableWidgetItem("" if is_dir else core.human_size(size))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(r, COL_SIZE, size_item)

            time_item = QTableWidgetItem("" if is_dir or not mtime else _fmt_time(mtime))
            self.table.setItem(r, COL_TIME, time_item)
        self.table.setUpdatesEnabled(True)

        self.btn_back.setEnabled(self._hist_index > 0)
        self.btn_up.setEnabled(bool(self.parent_path()))
        if res.error:
            self.info.setText(res.error)
        else:
            self.info.setText(f"{len(res.dirs)} 个文件夹，{len(res.files)} 个文件")
        self._update_info()

    # ------------------------------------------------------------ 选中 / 打开
    def selected_paths(self) -> list:
        rows = sorted({it.row() for it in self.table.selectedItems()})
        out = []
        for r in rows:
            item = self.table.item(r, COL_NAME)
            if item is not None:
                p = item.data(Qt.ItemDataRole.UserRole)
                if p:
                    out.append(p)
        return out

    def _update_info(self) -> None:
        paths = self.selected_paths()
        if not paths:
            return
        total = 0
        for p in paths:
            try:
                if os.path.isfile(p):
                    total += os.path.getsize(p)
            except OSError:
                pass
        if len(paths) == 1:
            self.info.setText(f"已选中 {os.path.basename(paths[0])}")
        else:
            self.info.setText(f"已选中 {len(paths)} 项，共 {core.human_size(total)}")

    def _on_double_click(self, index) -> None:
        item = self.table.item(index.row(), COL_NAME)
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if not path:
            return
        if os.path.isdir(path):
            self.set_path(path)
        else:
            try:
                os.startfile(path)
            except OSError as exc:
                self.info.setText(str(exc))

    def _on_dropped(self, paths: list, move: bool) -> None:
        self.transfer.emit(paths, self.cwd, move)

    # ------------------------------------------------------------ 右键菜单
    def _on_menu(self, pos) -> None:
        paths = self.selected_paths()
        menu = QMenu(self)
        if not paths:
            menu.addAction("刷新", self.reload)
            menu.addAction("上一级", self.go_up)
            menu.exec(self.table.viewport().mapToGlobal(pos))
            return

        menu.addAction("打开", lambda: self._open(paths))
        menu.addSeparator()
        menu.addAction("复制到左栏", lambda: self.copyToLeft.emit(paths, False))
        menu.addAction("移动到左栏", lambda: self.copyToLeft.emit(paths, True))
        menu.addSeparator()
        menu.addAction("在资源管理器中显示", lambda: core.open_in_explorer(paths[0]))
        menu.addAction("移到回收站", lambda: self._delete(paths))
        menu.addSeparator()
        menu.addAction("刷新", self.reload)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _open(self, paths: list) -> None:
        if len(paths) == 1 and os.path.isdir(paths[0]):
            self.set_path(paths[0])
            return
        for p in paths:
            try:
                os.startfile(p)
            except OSError as exc:
                self.info.setText(str(exc))

    def _delete(self, paths: list) -> None:
        names = "\n".join(os.path.basename(p) for p in paths[:6])
        if len(paths) > 6:
            names += f"\n… 等共 {len(paths)} 项"
        reply = QMessageBox.question(
            self, "移到回收站", f"确定把下列项目移到回收站吗？\n\n{names}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        bad = 0
        for p in paths:
            try:
                core.send2trash(p)
            except Exception:      # noqa: BLE001
                bad += 1
        self.reload()
        if bad:
            self.info.setText(f"{bad} 项删除失败")
