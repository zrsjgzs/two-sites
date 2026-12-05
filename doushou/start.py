import os
import sys

# 嵌入式 Python（python311._pth 发行版）不会把脚本目录加进 sys.path，
# 直接 uvicorn.run("main:app") 会报 Could not import module "main"。
# 这里显式把本目录置于 sys.path 首位，保证「命令行/双击」两种启动方式都能找到 main。
BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import uvicorn  # noqa: E402

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8600"))
    print("赛安馆吉祥堂 · 择日系统启动中：http://127.0.0.1:%d/app/" % port, flush=True)
    uvicorn.run("main:app", host="0.0.0.0", port=port, log_level="info")
