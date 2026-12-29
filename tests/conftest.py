"""Shared by every test."""

import os

# No test may pay by accident. load_dotenv() finds the real keys in a parent folder's .env, but it
# never replaces a variable that is already set. So a call that slips past a fake is refused.
if not os.environ.get("RUN_LIVE_LLM"):
    os.environ["ANTHROPIC_API_KEY"] = os.environ["OPENAI_API_KEY"] = "no-paid-calls-in-tests"
