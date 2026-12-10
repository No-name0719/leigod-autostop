"""PyInstaller 打包入口（避免直接以 __main__.py 作为脚本运行）。"""

from leigod_autostop.__main__ import main

raise SystemExit(main())
