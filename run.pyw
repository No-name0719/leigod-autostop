"""源码方式开机自启入口（无控制台窗口）。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from leigod_autostop.__main__ import main  # noqa: E402

raise SystemExit(main())
