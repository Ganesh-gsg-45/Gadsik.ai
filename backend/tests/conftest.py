import sys
from pathlib import Path

# Ensure `backend/` is on sys.path so `from app...` works with plain `pytest`
_BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)
