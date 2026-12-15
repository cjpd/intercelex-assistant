"""The Streamlit app: secrets reach the settings, and setup problems show as messages."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Run in a fresh process: config.settings is created once, at import.
SCRIPT = """
from streamlit.testing.v1 import AppTest
at = AppTest.from_file("ui.py", default_timeout=60)
at.secrets["ANTHROPIC_API_KEY"] = "sk-ant-test"
at.secrets["INDEX_PATH"] = "./data/does-not-exist.pkl"
at.run()
assert not at.exception, at.exception
print("ERRORS:", [e.value for e in at.error])
"""


def test_streamlit_secrets_reach_settings():
    # Secrets must win over .env, so only real environment variables are removed.
    env = {k: v for k, v in os.environ.items() if k not in ("INDEX_PATH", "ANTHROPIC_API_KEY")}
    out = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    # The missing index comes from the INDEX_PATH secret, and the API key secret
    # got past the "not configured" check: both secrets reached config.settings.
    assert "No search index yet" in out.stdout
    assert "ANTHROPIC_API_KEY is missing" not in out.stdout
