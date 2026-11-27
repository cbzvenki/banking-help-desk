import os

# The evaluation questions were written for the day of the incident logs ("failed at 9:23 today"),
# so every evaluation run uses that day's clock. The live app uses the real date and time.
os.environ.setdefault("DEMO_NOW", "2026-11-20T15:42")
