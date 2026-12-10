import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
WORKER = Path(__file__).resolve().parents[2] / "worker"
if str(WORKER) not in sys.path:
    sys.path.insert(0, str(WORKER))
