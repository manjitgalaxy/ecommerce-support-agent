"""`support-agent-ui`: start the Streamlit chat page.

    support-agent-ui                          # provider from LLM_PROVIDER (.env)
    LLM_PROVIDER=offline support-agent-ui     # try the page with no model at all
    support-agent-ui --server.port 8502       # extra arguments go to `streamlit run`
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from support_agent.config import REPO_ROOT

APP = Path(__file__).with_name("app.py")


def main() -> None:
    try:
        import streamlit  # noqa: F401
    except ImportError:
        raise SystemExit('The chat page needs Streamlit: pip install -e ".[ui]"') from None
    env = dict(os.environ)
    # Run from the repo root so `evals` (the export button) is importable too.
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO_ROOT), env.get("PYTHONPATH")]))
    cmd = [sys.executable, "-m", "streamlit", "run", str(APP),
           "--browser.gatherUsageStats", "false", *sys.argv[1:]]
    raise SystemExit(subprocess.call(cmd, cwd=REPO_ROOT, env=env))


if __name__ == "__main__":
    main()
