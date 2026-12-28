"""The public repository ships code only. The Screener and crypto captures (third-party data)
come with the app zip, not the repository, so tests that read them are skipped without them."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CAP = os.path.join(os.path.dirname(HERE), "raw_capture")
collect_ignore = []
if not os.path.exists(os.path.join(CAP, "TCS.txt")):
    collect_ignore += ["test_story.py", "test_pipeline.py"]
if not os.path.exists(os.path.join(CAP, "BTCUSDT_1w.csv")):
    collect_ignore += ["test_crypto.py"]
