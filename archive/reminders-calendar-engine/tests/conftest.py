import sys
from pathlib import Path

# Make `jarvis_reminders` importable no matter which directory pytest is started from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
