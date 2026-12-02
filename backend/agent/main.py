"""Voice agent runtime.

Run locally (from backend/agent):
    uv run python -m livekit.agents start main.py --log-format colored
"""

from dotenv import load_dotenv

from runtime.config import ENV_FILE

# LiveKit reads LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET and the plugins read their
# API keys straight from the environment, so load the repo-root .env into it before anything else.
# Variables already set (as in Docker) win over the file.
if ENV_FILE is not None:
    load_dotenv(ENV_FILE)

from livekit.agents import AgentServer, JobProcess  # noqa: E402
from livekit.plugins import silero  # noqa: E402

from runtime.config import get_settings  # noqa: E402
from runtime.session import run_call  # noqa: E402


def prewarm(proc: JobProcess) -> None:
    # Loaded once per process, not once per call.
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)
server.rtc_session(run_call, agent_name=get_settings().agent_name)
