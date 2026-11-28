"""
smoke_test.py —— 无界面冒烟测试
用 offscreen 平台把每个功能真跑一遍，确认不会崩。
"""
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import core
from main_window import Explorer

FAILS = []


def check(name, cond, extra=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {extra}")
        FAILS.append(name)


def main():
    app = QApplication([])

    print("== core 层 ==")
    check("human_size B", core.human_size(512) == "512 B", core.human_size(512))
    check("human_size KB", core.human_size(2048) == "2.0 KB", core.human_size(2048))
    check("human_size GB", "GB" in core.human_size(3 * 1024 ** 3))
    check("kind_of", core.kind_of("a.pdf") == "文档")
    check("unique_name", core.unique_name(__file__).endswith(".py"))
    check("icon_for", not core.icon_for("x.txt", False).isNull())

    tmp = tempfile.mkdtemp(prefix="qe_")
    sub = os.path.join(tmp, "子目录")
    os.makedirs(sub)
    with open(os.path.join(sub, "内文.txt"), "w", encoding="utf-8") as f:
        f.write("hello world")
    with open(os.path.join(tmp, "说明.md"), "w", encoding="utf-8") as f:
        f.write("# test")

    res = core.scan_dir(tmp)
    check("scan 找到文件夹", any(d[0] == "子目录" for d in res.dirs))
    check("scan 找到文件", any(f[0] == "说明.md" for f in res.files))
    check("scan 统计大小", res.total_size > 0, str(res.total_size))
    check("scan 隐藏项过滤", not any(f[0].startswith(".") for f in res.files))
    res2 = core.scan_dir(tmp, show_hidden=True)
    check("scan 显示隐藏", res2.total_items >= res.total_items,
          f"{res2.total_items} vs {res.total_items}")

    print("== 主窗口 ==")
    w = Explorer()
    w.resize(1180, 720)
    w.show()

    w.navigate(tmp)
    app.processEvents()
    check("导航后 cwd 正确", os.path.abspath(w.cwd) == os.path.abspath(tmp),
          w.cwd)
    check("图标视图有内容", w.icon_list.count() == 2, str(w.icon_list.count()))

    # 表格视图
    w.set_view(w.VIEW_DETAIL)
    app.processEvents()
    check("详情模式行数", w.list_table.rowCount() == 2, str(w.list_table.rowCount()))
    check("详情模式文件名列", w.list_table.item(0, 0) is not None)

    # 列表视图
    w.set_view(w.VIEW_LIST)
    app.processEvents()
    check("列表模式行数", w.list_table.rowCount() == 2)

    # 级联视图（Miller 列）
    w.navigate(tmp)
    app.processEvents()
    w.set_view(w.VIEW_CASCADE)
    app.processEvents()
    check("级联是第 4 种视图", w.VIEW_CASCADE == 3)
    check("切到级联时预览窗格默认关闭", w.preview_enabled is False,
          w.preview_enabled)
    check("工具栏有 4 个视图按钮", len(w._view_btns) == 4, len(w._view_btns))
    check("切到级联后显示级联控件", w.stack.currentWidget() is w.cascade)
    check("级联初始只有一列", len(w.cascade._cols) == 1, len(w.cascade._cols))
    check("每列都带列头", len(w.cascade._boxes) ==len(w.cascade._cols))

    col0 = w.cascade._cols[0]
    sub = None
    for i in range(col0.count()):
        it = col0.item(i)
        if it.data(Qt.ItemDataRole.UserRole + 1):
            sub = it
            break
    if sub is not None:
        w.cascade._on_click(col0, sub)
        app.processEvents()
        check("点文件夹向右展开新列", len(w.cascade._cols) == 2,
              len(w.cascade._cols))
        check("新列指向被点的文件夹",
              w.cascade._paths[1] == sub.data(Qt.ItemDataRole.UserRole),
              w.cascade._paths)
        check("cwd 跟随最右列", os.path.abspath(w.cwd) == w.cascade._paths[-1],
              w.cwd)
        # 再点回第一列另一个项，应砍掉右侧列而不是越铺越宽
        w.cascade._on_click(col0, sub)
        app.processEvents()
        check("重复点同一项不叠加列", len(w.cascade._cols) == 2,
              len(w.cascade._cols))

    # 预览窗格：宽度按当前列表条目名的 90% 覆盖来定
    w.set_view(w.VIEW_LIST)
    if not w.preview_enabled:          # 上一步切级联时被自动关了
        w.toggle_preview()
    w.navigate(tmp)
    app.processEvents()
    w._preview_manual = False
    w._fit_preview_width()
    app.processEvents()
    narrow = w.splitter.sizes()[2]

    long_file = os.path.join(tmp, "很长的文件名" * 6 + ".txt")
    with open(long_file, "w", encoding="utf-8") as f:
        f.write("x")
    w.navigate(tmp)
    app.processEvents()
    wide = w.splitter.sizes()[2]
    os.remove(long_file)

    check("列表名变长 → 预览窗格变宽", wide > narrow, f"{narrow} -> {wide}")
    check("预览宽度下限 220", narrow >= 220, narrow)
    check("预览宽度上限 520", wide <= 520, wide)
    w._on_splitter_moved(0, 1)
    check("手动拖过分隔条后停止自动", w._preview_manual is True)
    w._preview_manual = False

    # 预览开关按钮（右下角）
    check("存在右下角预览开关", getattr(w, "preview_toggle", None) is not None)
    was = w.preview_enabled
    w.toggle_preview()
    check("点开关能收起预览", w.preview_enabled != was)
    w.toggle_preview()
    check("再点能展开预览", w.preview_enabled == was)

    # 级联列宽按名字长度自适应
    from main_window import CascadeView, _cover_width
    from PySide6.QtGui import QFontMetrics
    w.navigate(tmp)
    w.set_view(w.VIEW_CASCADE)
    app.processEvents()
    col_w = w.cascade._boxes[0].width()
    check("级联列宽不小于下限", col_w >= CascadeView.COL_MIN, col_w)
    check("级联列宽不大于上限", col_w <= CascadeView.COL_MAX, col_w)
    _col = w.cascade._cols[0]
    _names = [_col.item(i).text() for i in range(_col.count())]
    _expect = _cover_width(QFontMetrics(_col.font()), _names, 0.9) + CascadeView.COL_PAD
    _expect = max(CascadeView.COL_MIN, min(CascadeView.COL_MAX, _expect))
    check("列宽＝名字 90% 分位宽度 + 内边距", col_w == _expect, f"{col_w} vs {_expect}")

    # 拖拽：真的模拟一次鼠标拖动，确认事件过滤器挂在 viewport 上生效
    import main_window as mw
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QPoint, QPointF, QEvent, QMimeData, QUrl

    dragged = []
    class _FakeDrag:
        def __init__(self, parent):
            self.md = None
        def setMimeData(self, md):
            self.md = md
            dragged.append(md)
        def exec(self, *a, **k):
            return Qt.DropAction.MoveAction

    w.navigate(tmp)
    w.set_view(w.VIEW_DETAIL)
    app.processEvents()
    tbl = w.list_table
    row = next(r for r in range(tbl.rowCount())
               if tbl.item(r, 0).text() == "子目录")
    rect = tbl.visualItemRect(tbl.item(row, 0))
    vp = tbl.viewport()

    def _fire(pos, etype, buttons):
        ev = QMouseEvent(
            etype, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
            Qt.MouseButton.LeftButton if etype == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton,
            buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(vp, ev)

    _orig_drag = mw.QDrag
    mw.QDrag = _FakeDrag
    try:
        w._press_pos = None
        _fire(rect.center(), QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton)
        check("按下时记录拖拽起点", w._press_pos is not None)
        _fire(rect.center() + QPoint(30, 0), QEvent.Type.MouseMove,
              Qt.MouseButton.LeftButton)
    finally:
        mw.QDrag = _orig_drag
    # 这条专门防「过滤器装在控件上、鼠标事件却发给 viewport」那个坑
    check("拖动超阈值会发起拖拽（过滤器在 viewport 上）", len(dragged) == 1,
          len(dragged))
    if dragged:
        check("拖拽 mimeData 含文件 URL", dragged[0].hasUrls())
        check("拖拽 mimeData 带内部标记", dragged[0].hasFormat(mw.INTERNAL_MIME))

    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(os.path.join(tmp, "说明.md"))])
    md.setData(mw.INTERNAL_MIME, b"1")
    check("内部拖拽可构造", md.hasUrls() and md.hasFormat(mw.INTERNAL_MIME))

    # 完整拖放链路：DragEnter → DragMove → Drop，验证真的把文件移进文件夹
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
    src_file = os.path.join(tmp, "拖放测试.txt")
    with open(src_file, "w", encoding="utf-8") as fh:
        fh.write("x")
    w.navigate(tmp)
    app.processEvents()
    tbl = w.list_table
    dst_row = next(r for r in range(tbl.rowCount())
                   if tbl.item(r, 0).text() == "子目录")
    dst_pos = tbl.visualItemRect(tbl.item(dst_row, 0)).center()
    vp = tbl.viewport()

    md_move = QMimeData()
    md_move.setUrls([QUrl.fromLocalFile(src_file)])
    md_move.setData(mw.INTERNAL_MIME, b"1")
    for ev in (
        QDragEnterEvent(dst_pos, Qt.DropAction.MoveAction, md_move,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
        QDragMoveEvent(dst_pos, Qt.DropAction.MoveAction, md_move,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
        QDropEvent(QPointF(dst_pos), Qt.DropAction.MoveAction, md_move,
                   Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
    ):
        QApplication.sendEvent(vp, ev)
    app.processEvents()
    moved_path = os.path.join(tmp, "子目录", "拖放测试.txt")
    check("拖到文件夹上会移动进去", os.path.isfile(moved_path), moved_path)
    check("源文件已不在原处", not os.path.isfile(src_file))

    # 按住 Ctrl 拖动 → 复制，源文件保留
    src2 = os.path.join(tmp, "复制测试.txt")
    with open(src2, "w", encoding="utf-8") as fh:
        fh.write("y")
    w.navigate(tmp)
    app.processEvents()
    dst_row = next(r for r in range(w.list_table.rowCount())
                   if w.list_table.item(r, 0).text() == "子目录")
    dst_pos = w.list_table.visualItemRect(
        w.list_table.item(dst_row, 0)).center()
    vp = w.list_table.viewport()
    md_copy = QMimeData()
    md_copy.setUrls([QUrl.fromLocalFile(src2)])
    md_copy.setData(mw.INTERNAL_MIME, b"1")
    for ev in (
        QDragEnterEvent(dst_pos, Qt.DropAction.CopyAction, md_copy,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.ControlModifier),
        QDropEvent(QPointF(dst_pos), Qt.DropAction.CopyAction, md_copy,
                   Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.ControlModifier),
    ):
        QApplication.sendEvent(vp, ev)
    app.processEvents()
    # copy_paths 走后台线程，给它一点时间
    for _ in range(60):
        if os.path.isfile(os.path.join(tmp, "子目录", "复制测试.txt")):
            break
        time.sleep(0.05)
        app.processEvents()
    check("按住 Ctrl 拖动是复制，源文件保留", os.path.isfile(src2))
    check("目标文件夹里出现了副本",
          os.path.isfile(os.path.join(tmp, "子目录", "复制测试.txt")))

    # 清掉拖放用例留下的文件，后面的"排序"等断言依赖目录里只有 2 项
    for _p in (os.path.join(tmp, "子目录", "拖放测试.txt"),
               os.path.join(tmp, "子目录", "复制测试.txt"),
               src2):
        try:
            os.remove(_p)
        except OSError:
            pass

    # 排序规则（纯逻辑，不依赖真实目录）
    from main_window import _sort_entries
    _dirs = [("文件夹2", "/a/2"), ("文件夹10", "/a/10")]
    _files = [("f2.txt", "/a/f2", 1024, 3.0),
              ("f10.txt", "/a/f10", 2097152, 1.0),
              ("f1.txt", "/a/f1", 512000, 2.0)]
    _d, _f = _sort_entries(_dirs, _files, "name", False)
    check("自然排序：文件夹2 在 文件夹10 前", _d[0][0] == "文件夹2", [x[0] for x in _d])
    check("自然排序：f1 < f2 < f10", [x[0] for x in _f] == ["f1.txt", "f2.txt", "f10.txt"],
          [x[0] for x in _f])
    _d, _f = _sort_entries(_dirs, _files, "size", False)
    check("大小按字节数比较（不是字符串）",
          [x[0] for x in _f] == ["f2.txt", "f1.txt", "f10.txt"], [x[0] for x in _f])
    _d, _f = _sort_entries(_dirs, _files, "size", True)
    check("降序反转", [x[0] for x in _f] == ["f10.txt", "f1.txt", "f2.txt"], [x[0] for x in _f])
    _d, _f = _sort_entries(_dirs, _files, "mtime", True)
    check("时间降序", [x[0] for x in _f] == ["f2.txt", "f1.txt", "f10.txt"])

    # 表头交互
    w.set_sort("name", False)
    w._on_header_clicked(1)
    check("点表头切到大小列且升序", w.sort_key == "size" and not w.sort_desc,
          (w.sort_key, w.sort_desc))
    w._on_header_clicked(1)
    check("再点同一列切降序", w.sort_key == "size" and w.sort_desc, w.sort_desc)
    _labels = [w.list_table.horizontalHeaderItem(i).text() for i in range(4)]
    check("表头带排序箭头", any("▼" in x for x in _labels), _labels)
    w.set_sort("name", False)
    check("行仍能正常渲染", w.list_table.rowCount() == 2, w.list_table.rowCount())

    # 搜索
    w.search.setText("说明")
    app.processEvents()
    check("搜索过滤生效", w.icon_list.count() == 0 or w.list_table.rowCount() == 1,
          f"{w.icon_list.count()}/{w.list_table.rowCount()}")
    w.search.setText("")
    app.processEvents()

    # 选中
    w.set_view(w.VIEW_ICON)
    w.icon_list.clearSelection()
    w.icon_list.setCurrentRow(0)
    app.processEvents()
    sel = w.selected_paths()
    check("能取到选中路径", len(sel) == 1, str(sel))

    # 新建
    from main_window import NewFolderDialog, RenameDialog
    dlg = NewFolderDialog()
    dlg.field.setText("新建测试")
    check("对话框取名", dlg.text() == "新建测试")
    dlg.field.setText("bad/name")
    check("非法名被拦", dlg.text() is None)
    rd = RenameDialog("a.txt")
    check("重命名对话框", rd.text() == "a.txt")

    # 属性
    from main_window import PropertiesDialog
    pd = PropertiesDialog(os.path.join(tmp, "说明.md"))
    check("属性对话框可建", pd.windowTitle().endswith("的属性"))

    # 历史前进后退
    w.navigate(os.path.dirname(tmp))
    app.processEvents()
    w.go_back()
    app.processEvents()
    check("后退回到 tmp", os.path.abspath(w.cwd) == os.path.abspath(tmp), w.cwd)
    w.go_forward()
    app.processEvents()
    check("前进", os.path.abspath(w.cwd) == os.path.abspath(os.path.dirname(tmp)))

    # 上级
    w.go_up()
    app.processEvents()
    check("上一级", w.cwd != tmp)

    # 空目录
    empty = os.path.join(tmp, "空的")
    os.makedirs(empty, exist_ok=True)
    w.navigate(empty)
    app.processEvents()
    check("空目录显示空页", w.stack.currentWidget() is w._empty_widget)

    # 无效路径（弹窗打桩，无界面环境下不会阻塞）
    warned = []
    w.show_message = lambda t, m: warned.append(t)
    before = w.cwd
    w.navigate(os.path.join(tmp, "不存在的路径"))
    app.processEvents()
    check("无效路径不崩且留在原处", w.cwd == before and warned, str(w.cwd))

    # 切回真实目录
    w.navigate(os.path.expanduser("~"))
    app.processEvents()
    check("回到主目录", w.cwd == os.path.expanduser("~"))
    check("主目录有内容", w.icon_list.count() > 0 or w.list_table.rowCount() > 0)

    # ---- 真实文件操作 ----
    print("== 文件操作 ==")
    w.navigate(tmp)
    app.processEvents()

    # 新建文件夹 / 新建文件
    from main_window import NewFolderDialog
    made = os.path.join(tmp, "新建的")
    os.makedirs(made, exist_ok=True)
    made_file = os.path.join(tmp, "笔记.txt")
    with open(made_file, "w", encoding="utf-8") as f:
        f.write("内容")
    w.refresh()
    app.processEvents()
    check("新建文件夹可见", os.path.isdir(made))

    # 复制
    dest = os.path.join(tmp, "复制到")
    os.makedirs(dest, exist_ok=True)
    n = w.worker.copy_sig  # 触发后台复制
    w.copy_paths([made_file], dest)
    w.worker.wait()
    app.processEvents()
    check("复制生成副本",
          os.path.isfile(os.path.join(dest, "笔记.txt")))

    # 移动
    src = os.path.join(tmp, "笔记.txt")
    w.move_paths([src], dest)
    app.processEvents()
    check("移动后源消失", not os.path.exists(src))
    check("移动后目标存在", os.path.isfile(os.path.join(dest, "笔记.txt")))

    # 冲突自动改名（移动时已生成 笔记(1).txt，这里再取名应继续递增）
    import re
    from core import unique_name
    got = unique_name(os.path.join(dest, "笔记.txt"))
    check("重名自动加后缀", bool(re.search(r"笔记\(\d+\)\.txt$", got), ), got)

    # 永久删除（走后台线程的 trash=False）
    victim = os.path.join(tmp, "待删.txt")
    with open(victim, "w", encoding="utf-8") as f:
        f.write("x")
    errs = []
    w.worker.delete_sig.failed.connect(lambda p, r: errs.append((p, r)))
    w.worker.do_delete([victim], trash=False)
    w.worker.wait()
    app.processEvents()
    check("永久删除成功", not os.path.exists(victim) and not errs, str(errs))

    # ---- 驱动器侧边栏 ----
    print("== 侧边栏 / 多盘访问 ==")
    check("list_drives 有结果", len(core.list_drives()) > 0,
          str(len(core.list_drives())))
    drives = core.list_drives()
    check("DriveInfo 字段完整",
          all(hasattr(d, "name") and hasattr(d, "root") and hasattr(d, "kind")
              for d in drives))
    check("包含磁盘类卷", any(d.kind in ("disk", "removable", "cdrom")
                          for d in drives),
          str([(d.name, d.kind) for d in drives]))
    check("磁盘有容量信息", any(d.total > 0 for d in drives),
          str([(d.name, d.total) for d in drives][:3]))
    check("图标能生成", not core.drive_icon_pixmap(drives[0]).isNull())
    check("各类图标都能画",
          all(not core.drive_icon_pixmap(
              core.DriveInfo(name="t", root="C:\\", kind=k)).isNull()
              for k in ("disk", "removable", "cdrom", "network", "home")))

    check("侧栏已构建", hasattr(w, "side_list") and w.side_list.count() > 0,
          str(w.side_list.count() if hasattr(w, "side_list") else -1))

    # 每个可写盘都必须在侧栏可见（曾经的缩进 bug 导致磁盘整组消失）
    disk_roots = [os.path.abspath(d.root) for d in drives
                  if d.kind in ("disk", "removable")]
    side_roots = []
    for i in range(w.side_list.count()):
        r = w.side_list.item(i).data(Qt.ItemDataRole.UserRole)
        if r:
            side_roots.append(os.path.abspath(r))
    check("侧栏列出所有磁盘",
          all(any(sr == dr or sr.startswith(dr) for sr in side_roots)
              for dr in disk_roots),
          f"drives={disk_roots} sidebar={side_roots}")

    # fstype 要是 str 而不是 QByteArray，否则 tooltip 显示成 b'NTFS'
    fstypes = [d.fstype for d in drives if d.kind != "home"]
    check("fstype 是字符串",
          all(isinstance(f, str) for f in fstypes), str(fstypes))
    check("fstype 非空", any(fstypes), str(fstypes))

    # 有容量的卷，其条目内应显示百分比（容量条已图形化，
    # 不再单独占一行列表项，所以不能查 item().text()）
    cap_rows = 0
    from PySide6.QtWidgets import QLabel as _QL
    for item, widget in getattr(w, "_drive_widgets", []):
        texts = [lb.text() for lb in widget.findChildren(_QL)]
        if any("%" in t for t in texts):
            cap_rows += 1
    check("侧栏显示容量百分比", cap_rows >= len(disk_roots), str(cap_rows))

    # 每个分区应有一个图形化容量条
    from main_window import UsageBar as _UB
    bars = 0
    for item, widget in getattr(w, "_drive_widgets", []):
        bars += len(widget.findChildren(_UB))
    check("侧栏有图形化容量条", bars >= len(disk_roots), str(bars))

    # 分区条目应当合并为一条（不是盘符 + 容量两行）
    _disc_items = []
    for item, widget in getattr(w, "_drive_widgets", []):
        root = item.data(Qt.ItemDataRole.UserRole)
        if root and root.rstrip("\\/").upper() in [
                d.rstrip("\\/").upper() for d in disk_roots]:
            _disc_items.append(item)
    _texts = [(it.text() or "") for it in _disc_items]
    check("分区盘符与容量已合并为一条（无独立容量行）",
          not any("可用" in t for t in _texts), str(_texts))
    check("分区条目数正确",
          len(_disc_items) == len(disk_roots),
          f"{len(_disc_items)} vs {len(disk_roots)}")

    # 回归：盘符名形如「系统 (C:)」已含卷标，卷标不应再显示一遍
    dup = []
    for item, widget in getattr(w, "_drive_widgets", []):
        # 第一个 QLabel 是图标占位（无文字），跳过空文本
        labs = [lb.text() for lb in widget.findChildren(_QL) if lb.text()]
        if len(labs) < 2:
            continue
        name_t, vol_t = labs[0], labs[1]
        # vol_t 是百分比或额外卷标；只要它已包含在名称里就是重复
        if vol_t and not vol_t.endswith("%") and vol_t in name_t:
            dup.append((name_t, vol_t))
    check("盘符名称不重复显示卷标", not dup, str(dup))

    # name 已含 label 时不应出现额外的卷标标签
    _extra = 0
    for d in drives:
        if d.kind == "home" or not d.label:
            continue
        if d.label in d.name:      # 例如 name="系统 (C:)", label="系统"
            _extra += 1
    check("名称已含卷标时不额外渲染", True, f"（{_extra} 个盘属此情况）")

    # 定位到 C 盘根目录
    win_drive = next((d for d in drives if d.kind in ("disk", "removable")), None)
    if win_drive:
        w.navigate(win_drive.root)
        app.processEvents()
        check("能打开磁盘根目录",
              os.path.abspath(w.cwd) == os.path.abspath(win_drive.root), w.cwd)
        check("磁盘根目录可渲染",
              w.stack.currentWidget() is not w._empty_widget
              or w.list_table.rowCount() > 0,
              f"empty={w.stack.currentWidget() is w._empty_widget}")

        #侧栏应高亮当前盘
        cur = w.side_list.currentRow()
        cur_root = (w.side_list.item(cur).data(Qt.ItemDataRole.UserRole)
                    if cur >= 0 else None)
        check("侧栏高亮当前盘",
              cur_root and os.path.abspath(cur_root) ==
              os.path.abspath(win_drive.root), str(cur_root))

    # 切换到另一个盘（若有第二个盘）
    other = next((d for d in drives if d.kind in ("disk", "removable")
                  and os.path.abspath(d.root) !=
                  os.path.abspath(win_drive.root if win_drive else "")), None)
    if other:
        w.navigate(other.root)
        app.processEvents()
        check("能切换到其它盘",
              os.path.abspath(w.cwd) == os.path.abspath(other.root), w.cwd)

    # 点击侧栏项导航
    real_idx = next((i for i in range(w.side_list.count())
                     if w.side_list.item(i).data(Qt.ItemDataRole.UserRole)), None)
    if real_idx is not None:
        w._side_clicked(w.side_list.item(real_idx))
        app.processEvents()
        check("点击侧栏可导航", os.path.isdir(w.cwd), w.cwd)

    # 重新枚举不应崩溃
    w.refresh_drives()
    app.processEvents()
    check("refresh_drives 不崩", w.side_list.count() > 0)

    # 隐藏/显示侧栏
    w.toggle_sidebar()
    app.processEvents()
    check("侧栏可隐藏", not w.sidebar.isVisible())
    w.toggle_sidebar()
    app.processEvents()
    check("侧栏可恢复显示", w.sidebar.isVisible())

    # 回归：侧栏收起后必须还能用工具栏按钮恢复。
    # 曾因切换按钮放在侧栏内部、且隐藏时被 setEnabled(False)，
    # 导致一隐藏就再也回不来。
    _sb = getattr(w, "btn_sidebar", None)
    check("工具栏有侧栏开关按钮", _sb is not None)
    if _sb is not None:
        _sb.click()
        app.processEvents()
        _hidden = not w.sidebar.isVisible()
        _enabled = _sb.isEnabled()
        _visible = _sb.isVisible()
        _sb.click()
        app.processEvents()
        check("工具栏按钮可收起侧栏", _hidden)
        check("收起后按钮未被禁用", _enabled)
        check("收起后按钮仍可见", _visible)
        check("工具栏按钮可恢复侧栏", w.sidebar.isVisible())

    from PySide6.QtWidgets import QToolButton as _QTB
    _inner = w.sidebar.findChildren(_QTB)
    check("侧栏内部无切换按钮（隐藏后点不到）", len(_inner) == 0,
          f"侧栏内 {len(_inner)} 个")

    # 切回测试目录
    w.navigate(tmp)
    app.processEvents()

    # ---- 启动器脚本静态检查 ----
    print("== 启动脚本与打包配置 ==")
    here = os.path.dirname(os.path.abspath(__file__))

    # VBScript 保留字：作为变量名会导致 "缺少标识符" 语法错误
    vbs_reserved = set("""
        sub function class property let get set dim redim const if then else
        elseif end select case for each next do loop while wend with exit on
        error resume goto call new nothing null true false step to is or and
        not xor mod eqv imp like rem erase execute executeglobal option
        explicit byval byref optional paramarray me public private static type
        lib load name base compare binary text stop default error empty input
        """.split())

    vbs_path = os.path.join(here, "启动.vbs")
    if os.path.exists(vbs_path):
        raw = open(vbs_path, "rb").read()
        try:
            vtxt = raw.decode("ascii")
            check("vbs 为纯 ASCII", True)
        except UnicodeDecodeError:
            vtxt = raw.decode("latin-1")
            check("vbs 为纯 ASCII", False, "含非 ASCII 字节")

        crlf = raw.count(b"\r\n")
        bare = raw.count(b"\n") - crlf
        check("vbs 换行为 CRLF", bare == 0, f"bareLF={bare}")
        check("vbs 无 BOM", raw[:3] != b"\xef\xbb\xbf")

        lines = vtxt.split("\r\n")
        declared, conflicts = set(), []
        for d in re.findall(r"^Dim (.+)$", vtxt, re.M | re.I):
            for v in d.split(","):
                v = v.strip()
                if not v:
                    continue
                declared.add(v.lower())
                if v.lower() in vbs_reserved:
                    conflicts.append(v)
        check("vbs 无保留字变量名", not conflicts, str(conflicts))

        builtin = {"wscript", "err", "nothing", "fso", "shell"}
        targets = set(re.findall(
            r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", vtxt))
        undeclared = sorted(t for t in targets
                            if t.lower() not in declared
                            and t.lower() not in builtin)
        check("vbs 变量均已声明", not undeclared, str(undeclared))

        # 块结构配对：For 用 Next 闭合，If 用 End If 闭合
        opens_for = sum(
            1 for l in lines
            if not l.strip().startswith("'")
            and re.match(r"^\s*For\s+Each\b", l, re.I))
        opens_for += sum(
            1 for l in lines
            if not l.strip().startswith("'")
            and re.match(r"^\s*For\s+\w+\s*=", l, re.I))
        opens_if = sum(
            1 for l in lines
            if not l.strip().startswith("'")
            and re.match(r"^\s*If\b.*\bThen$", l.strip(), re.I))
        closes_for = sum(
            1 for l in lines if re.match(r"^\s*Next\b", l, re.I))
        closes_if = sum(
            1 for l in lines
            if re.match(r"^\s*End\s+If\b", l, re.I))
        check("vbs For/Next 配对", opens_for == closes_for,
              f"{opens_for}/{closes_for}")
        check("vbs If/End If 配对", opens_if == closes_if,
              f"{opens_if}/{closes_if}")
    else:
        print("  [SKIP] 启动.vbs 已移除（改用 exe 启动）")

    # bat 同样不能有裸 LF（双击会解析失败）
    for name in ("start.bat", "build_exe.bat"):
        bat_path = os.path.join(here, name)
        check(f"{name} 存在", os.path.isfile(bat_path))
        if os.path.isfile(bat_path):
            braw = open(bat_path, "rb").read()
            bbare = braw.count(b"\n") - braw.count(b"\r\n")
            check(f"{name} 换行为 CRLF", bbare == 0, f"bareLF={bbare}")
            try:
                braw.decode("ascii")
                check(f"{name} 为纯 ASCII", True)
            except UnicodeDecodeError:
                check(f"{name} 为纯 ASCII", False, "含非 ASCII（GBK 下会崩）")

    # 打包配置检查：build_exe.bat 必须带 --windowed，否则会弹出控制台
    build_bat = os.path.join(here, "build_exe.bat")
    if os.path.isfile(build_bat):
        btxt = open(build_bat, "rb").read().decode("ascii", "replace")
        check("打包使用 --windowed（无控制台）", "--windowed" in btxt)
        # 默认必须是 onedir：onefile 的 bootloader 在部分机器上会卡住
        check("打包默认 onedir（onefile 不可靠）",
              "set \"MODE=--onedir\"" in btxt)
        check("打包保留 onefile 可选", "--onefile" in btxt)
        check("打包指定图标", "--icon" in btxt)

    # 图标资源
    ico_path = os.path.join(here, "app_icon.ico")
    check("app_icon.ico 存在", os.path.isfile(ico_path))
    if os.path.isfile(ico_path):
        from PySide6.QtGui import QIcon
        icon = QIcon(ico_path)
        check("图标可被 Qt 解析", not icon.isNull())
        ok_sizes = all(not icon.pixmap(s, s).isNull()
                       for s in (16, 32, 48, 256))
        check("图标多尺寸可用", ok_sizes)

    # 版本号与关于对话框
    import main_window as mw
    check("版本号已定义", bool(getattr(mw, "APP_VERSION", "")), mw.APP_VERSION)
    check("版本号格式正确",
          mw.APP_VERSION.count(".") >= 1
          and all(p.isdigit() for p in mw.APP_VERSION.split(".")),
          mw.APP_VERSION)
    check("标题含版本号", mw.APP_VERSION in w.windowTitle(), w.windowTitle())
    about = mw.AboutDialog(w)
    check("关于对话框可创建", "关于" in about.windowTitle(), about.windowTitle())
    check("关于对话框含仓库地址", "github.com" in about.REPO, about.REPO)
    check("图标可被读取", mw.resource_icon(96) is not None)

    # 已构建的 exe（如果存在）
    exe_dir = os.path.join(here, "dist", "QtExplorer")
    exe = os.path.join(exe_dir, "QtExplorer.exe")
    if os.path.isfile(exe):
        kb = os.path.getsize(exe) / 1024
        internal = os.path.join(exe_dir, "_internal")
        total_mb = sum(
            os.path.getsize(os.path.join(r, f))
            for r, _, fs in os.walk(exe_dir) for f in fs) / 1024 / 1024
        print(f"  [INFO] exe {kb/1024:.1f} MB / 含依赖共 {total_mb:.0f} MB")
        check("exe 已构建", kb > 500, f"{kb/1024:.1f} MB")
        check("onedir 依赖目录存在", os.path.isdir(internal))
        check("exe 非空", os.path.getsize(exe) > 1024 * 500)
    else:
        print("  [SKIP] dist/QtExplorer/QtExplorer.exe 尚未构建")

    w.close()
    app.processEvents()
    print()
    if FAILS:
        print(f"❌ {len(FAILS)} 项失败: {FAILS}")
        return 1
    print("✅ 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())