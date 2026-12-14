"""在本地启动原版界面和定时任务。"""
import sys
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".deps"))

if __name__ == "__main__":
    os.chdir(ROOT)
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)

