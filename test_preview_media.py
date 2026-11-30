# -*- coding: utf-8 -*-
"""预览窗格「文本 / 视频 / 音频」测试

    python test_preview_media.py

覆盖：文本解码（UTF-8 / GBK / 二进制拒绝）、编码与行数提示、
音频可加载出时长、视频可加载并识别为视频轨、播放/暂停、切走后停止播放。
需要真实显示环境（多媒体后端要初始化）。
"""
from __future__ import annotations

import glob
import os
import shutil
import struct
import sys
import tempfile
import wave
import math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_support  # noqa: E402,F401  测试配置隔离，必须在导入 main_window 之前

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import core  # noqa: E402
from main_window import MEDIA_OK, Explorer  # noqa: E402

FAILED: list[str] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {extra}")
    if not ok:
        FAILED.append(name)


def pump(ms: int = 200) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_until(predicate, timeout_ms: int = 6000) -> bool:
    waited = 0
    while waited < timeout_ms:
        if predicate():
            return True
        pump(120)
        waited += 120
    return predicate()


def make_wav(path: str, seconds: float = 1.2) -> None:
    rate = 22050
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(7000 * math.sin(2 * math.pi * 440 * i / rate)))
            for i in range(int(rate * seconds)))
        w.writeframes(frames)


def main() -> int:
    app = QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 9))

    tmp = tempfile.mkdtemp(prefix="qtmedia_")
    try:
        # ---------- 文本样本 ----------
        utf8_txt = os.path.join(tmp, "说明.md")
        with open(utf8_txt, "w", encoding="utf-8") as f:
            f.write("# 标题\n这是一段中文内容\n第二行\n")

        gbk_txt = os.path.join(tmp, "gbk.txt")
        with open(gbk_txt, "wb") as f:
            f.write("中文编码测试：你好，世界".encode("gb18030"))

        bin_txt = os.path.join(tmp, "伪文本.txt")
        with open(bin_txt, "wb") as f:
            f.write(b"PK\x03\x04\x00\x00\x00\x00binary\x00stuff")

        log_txt = os.path.join(tmp, "app.log")
        with open(log_txt, "w", encoding="utf-8") as f:
            f.write("[INFO] started\n[ERROR] boom\n")

        # ---------- 音频 / 视频样本 ----------
        wav_path = os.path.join(tmp, "音调.wav")
        make_wav(wav_path)

        mp4_path = os.path.join(tmp, "sample.mp4")
        candidates = sorted(glob.glob(r"C:/Windows/WinSxS/*/oobe-intro.mp4"))
        if candidates:
            shutil.copy2(candidates[0], mp4_path)

        # ---------- 类型识别 ----------
        check("识别视频类型", core.preview_kind("a.mp4") == "video")
        check("识别音频类型", core.preview_kind("a.FLAC") == "audio")
        check("识别文本类型", core.preview_kind("a.log") == "text")
        check("未知扩展不误判", core.preview_kind("a.zip") == "",
              repr(core.preview_kind("a.zip")))

        win = Explorer()
        win.resize(1180, 720)
        win.show()
        pump(500)
        pane = win.preview

        # ---------- 文本 ----------
        win._dispatch_preview(utf8_txt)
        pump(300)
        check("文本面板可见", pane.text_panel.isVisible())
        check("UTF-8 内容正确", "这是一段中文内容" in pane.text_view.toPlainText(),
              pane.text_view.toPlainText()[:20].replace("\n", " "))
        check("显示编码与行数", "utf-8" in pane.text_meta.text(), pane.text_meta.text())

        win._dispatch_preview(gbk_txt)
        pump(300)
        check("GBK 文件能正确解码",
              "你好，世界" in pane.text_view.toPlainText(),
              pane.text_view.toPlainText()[:20])

        win._dispatch_preview(bin_txt)
        pump(300)
        check("二进制不硬当文本", "二进制" in pane.text_meta.text(),
              pane.text_meta.text())

        win._dispatch_preview(log_txt)
        pump(300)
        check("日志文件也走文本预览",
              "[ERROR] boom" in pane.text_view.toPlainText())

        # ---------- 音频 ----------
        win._dispatch_preview(wav_path)
        pump(300)
        # 选中即播放：趁着 1.2 秒的样本还没放完先看状态
        check("音频选中即播放",
              MEDIA_OK and pane._player is not None
              and pane._player.playbackState().name == "PlayingState",
              pane._player.playbackState().name if pane._player else "-")
        check("音频面板可见", pane.media_panel.isVisible())
        check("音频显示唱片图、不显示画面区",
              pane.audio_art.isVisible() and not pane.stage.isVisible())
        if MEDIA_OK:
            ok = wait_until(lambda: pane._player is not None and pane._player.duration() > 0)
            check("音频读出时长", ok and pane._player.duration() >= 1000,
                  f"duration={pane._player.duration() if pane._player else -1}")
            check("时长显示在界面上", "00:0" in pane.time_label.text(),
                  pane.time_label.text())

            pane._toggle_play()          # 点一下暂停
            pump(300)
            check("音频播放/暂停按钮可用",
                  pane._player.playbackState().name == "PausedState",
                  pane._player.playbackState().name)
            pane._toggle_play()
            pump(200)

        # ---------- 视频 ----------
        if os.path.isfile(mp4_path):
            win._dispatch_preview(mp4_path)
            pump(500)
            check("视频面板可见", pane.media_panel.isVisible())
            if MEDIA_OK:
                check("视频画面区显示", pane.stage.isVisible())
                check("识别为视频轨", wait_until(lambda: pane._player.hasVideo(), 5000),
                      str(pane._player.hasVideo() if pane._player else None))
                ok = wait_until(lambda: pane._player.duration() > 0)
                check("视频读出时长", ok, f"duration={pane._player.duration()}")

                # 选中即播放：不再预热停首帧
                pump(900)
                check("选中视频直接开始播放",
                      pane._player.playbackState().name == "PlayingState",
                      pane._player.playbackState().name)
                check("画面区已是真画面（不是深色占位）",
                      pane.stage.currentWidget() is pane.video_widget,
                      str(pane.stage.currentWidget()))
                check("从头开始放", pane._player.position() < 1500,
                      f"pos={pane._player.position()}")

                pane._toggle_play()          # 再点一下暂停
                pump(300)
                check("播放/暂停按钮仍可用",
                      pane._player.playbackState().name == "PausedState",
                      pane._player.playbackState().name)
                pane._toggle_play()
                pump(200)

                # 全屏播放
                check("视频模式有全屏按钮", pane.btn_full.isVisible())
                pane.enter_fullscreen()
                pump(700)
                check("全屏窗口已打开", pane._fs is not None and pane._fs.isVisible(),
                      str(pane._fs))
                check("全屏时视频输出切到全屏窗口",
                      pane._player.videoOutput() is pane._fs.video)
                fs = pane._fs
                check("全屏时鼠标指针可见（不是空白指针）",
                      fs.cursor().shape() != Qt.CursorShape.BlankCursor,
                      fs.cursor().shape().name)
                check("全屏画面铺满整个窗口",
                      fs.video.width() >= fs.width() - 2
                      and fs.video.height() >= fs.height() - 2,
                      f"video={fs.video.size()} window={fs.size()}")
                # 底部控制条
                check("进全屏后控制条自动亮出", fs.bar.isVisible())
                # 后面的"自动收起"要保证轮询不把控制条又拉出来，
                # 所以先冻住 near_bottom（真实环境下鼠标可能就停在底边）
                _orig_near = fs.near_bottom
                fs.near_bottom = lambda *a, **k: False
                check("控制条高度是一条(44px)",
                      fs.bar.height() == 44, f"h={fs.bar.height()}")
                check("进度条不会被压成 0 宽",
                      fs.bar.seek.width() > 120, f"w={fs.bar.seek.width()}")
                # 只有靠近屏幕底边才浮出，扫过画面中间不应该弹
                from PySide6.QtCore import QPoint
                scr_geo = fs.geometry()
                check("画面中间不弹控制条",
                      not fs.near_bottom(QPoint(scr_geo.center().x(),
                                                scr_geo.center().y())))
                check("光标轮询已启动（不依赖视频表面事件）",
                      fs._cursor_timer.isActive())
                fs.bar.hide()
                fs.near_bottom = lambda *a, **k: True     # 假装光标到底边
                fs._poll_cursor()
                pump(120)
                check("轮询到光标在底部会弹控制条", fs.bar.isVisible())
                check("贴近底边才弹控制条",
                      _orig_near(QPoint(scr_geo.center().x(),
                                        scr_geo.bottom() - 20)))
                check("画面中间不弹（原始判定）",
                      not _orig_near(QPoint(scr_geo.center().x(),
                                            scr_geo.center().y())))
                fs._cursor_timer.stop()          # 测试期间别让轮询干扰
                fs._show_bar()
                pump(2800)
                check("静止 2.5 秒后自动收起", not fs.bar.isVisible())
                fs._cursor_timer.start()
                fs._show_bar()
                pump(200)
                check("鼠标动一下弹出控制条", fs.bar.isVisible())
                check("控制条进度条范围=视频时长",
                      fs.bar.seek.maximum() > 0, f"max={fs.bar.seek.maximum()}")

                # 上面等了 2.8 秒，4 秒的样本可能已经放完，先回到开头再测暂停
                pane._player.setPosition(0)
                pane._player.play()
                pump(300)

                fs.toggle_play()
                pump(300)
                check("控制条能暂停",
                      pane._player.playbackState().name == "PausedState",
                      pane._player.playbackState().name)
                fs.toggle_play()
                pump(300)
                check("控制条能继续播放",
                      pane._player.playbackState().name == "PlayingState",
                      pane._player.playbackState().name)

                fs.bar.seek.setValue(1200)
                fs._on_seek_released()
                pump(400)
                check("拖进度条能跳转", abs(pane._player.position() - 1200) < 1000,
                      f"pos={pane._player.position()}")
                check("控制条上有退出按钮", fs.bar.btn_exit.isVisible())

                pane._fs.close()
                pump(600)
                check("退出全屏后视频输出接回预览",
                      pane._fs is None
                      and pane._player.videoOutput() is pane.video_widget)
        else:
            print("[SKIP] 系统里没有可用的 mp4 样本，跳过视频解码断言")

        # ---------- 切走后停止播放 ----------
        win._dispatch_preview(wav_path)
        pump(300)
        if MEDIA_OK:
            pane._toggle_play()
            pump(300)
            win._dispatch_preview(utf8_txt)
            pump(400)
            check("切到文本后播放已停止",
                  pane._player.playbackState().name != "PlayingState",
                  pane._player.playbackState().name)
            check("文本面板接管显示",
                  pane.text_panel.isVisible() and not pane.media_panel.isVisible(),
                  f"text={pane.text_panel.isVisible()} media={pane.media_panel.isVisible()} "
                  f"win={win.isVisible()}")

        # ---------- 自动播放下一个 ----------
        live = os.path.join(tmp, "连播")
        os.makedirs(live, exist_ok=True)
        for name in ("a.wav", "b.wav", "c.wav"):
            make_wav(os.path.join(live, name), 0.4)
        with open(os.path.join(live, "说明.txt"), "w", encoding="utf-8") as f:
            f.write("不该被当成媒体")

        win.navigate(live)
        pump(700)
        a_wav = os.path.join(live, "a.wav")
        b_wav = os.path.join(live, "b.wav")
        c_wav = os.path.join(live, "c.wav")

        check("按列表顺序找到下一个媒体", win._next_media_path(a_wav) == b_wav,
              win._next_media_path(a_wav))
        check("跳过非媒体文件", win._next_media_path(b_wav) == c_wav,
              win._next_media_path(b_wav))
        check("最后一个之后没有了", win._next_media_path(c_wav) == "",
              repr(win._next_media_path(c_wav)))

        if MEDIA_OK:
            win.preview.path = None
            win._dispatch_preview(a_wav)
            pump(400)
            win.preview.play_media()
            moved = wait_until(
                lambda: os.path.normcase(win.preview.path or "") == os.path.normcase(b_wav),
                8000)
            check("播完自动播下一个", moved, str(win.preview.path))
            check("列表选中跟着走",
                  any(os.path.normcase(p) == os.path.normcase(b_wav)
                      for p in win.selected_paths()),
                  str(win.selected_paths()))

            # 继续切到第三个，并确认过程中界面没被卡死（曾经在 stop() 上死锁）
            ticks = [0]
            beat = QTimer()
            beat.setInterval(100)
            beat.timeout.connect(lambda: ticks.__setitem__(0, ticks[0] + 1))
            beat.start()
            reached_c = wait_until(
                lambda: os.path.normcase(win.preview.path or "") == os.path.normcase(c_wav),
                8000)
            check("继续自动切到第三个", reached_c, str(win.preview.path))
            # 死锁回归：切换之后事件循环必须还在转（卡死时 pump 根本回不来）
            before = ticks[0]
            pump(600)
            beat.stop()
            check("切播后界面仍然响应", ticks[0] - before >= 3,
                  f"{before} -> {ticks[0]}")

            # 关掉开关就不再自动切
            win.preview.stop_media()
            win.preview.chk_auto_next.setChecked(False)
            pump(150)
            win.preview.path = None
            win._dispatch_preview(a_wav)
            pump(300)
            win.preview.play_media()
            pump(2000)
            check("关掉开关后不自动切",
                  os.path.normcase(win.preview.path or "") == os.path.normcase(a_wav),
                  str(win.preview.path))
            win.preview.chk_auto_next.setChecked(True)
            win.preview.stop_media()
            pump(150)

        # ---------- 主题 ----------
        win._apply_theme("dark")
        pump(400)
        check("文本视图跟随深色主题", "#1e2429" in pane.text_view.styleSheet().lower(),
              pane.text_view.styleSheet()[:60])
        win._apply_theme("light")
        pump(300)

        win.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n结果：", "全部通过" if not FAILED else f"{len(FAILED)} 项失败 -> {FAILED}")
    sys.stdout.flush()
    os._exit(1 if FAILED else 0)


if __name__ == "__main__":
    raise SystemExit(main())
