import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_tmp = Path(tempfile.mkdtemp(prefix="sketch2site-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["SITES_DIR"] = str(_tmp / "sites")
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["EDIT_PACE_S"] = "0"
os.environ["PROJECTS_PER_HOUR"] = "100000"
os.environ["ORDERS_PER_MINUTE"] = "100000"
os.environ["CHATS_PER_MINUTE"] = "100000"
