# -*- coding: utf-8 -*-
"""测试公用前置：把用户配置目录指到临时目录。

Explorer 现在会记住"上次的目录 / 显示模式"，如果测试读到真实用户的
%APPDATA%\\QtExplorer\\state.json，行为就取决于"上一次谁跑过"——
测试会互相污染，也很容易把用户配置写成测试用的目录。
所以每个测试在导入 main_window 之前先 `import test_support`，把配置目录隔离掉。
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile

_SANDBOX = tempfile.mkdtemp(prefix="qtexp_test_cfg_")
os.environ["APPDATA"] = _SANDBOX
os.environ["XDG_CONFIG_HOME"] = _SANDBOX


@atexit.register
def _cleanup() -> None:
    shutil.rmtree(_SANDBOX, ignore_errors=True)
