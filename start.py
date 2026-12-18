"""03 本地工作台入口，支持隔离模式及 --no-browser。"""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from app.server import main

    main()
