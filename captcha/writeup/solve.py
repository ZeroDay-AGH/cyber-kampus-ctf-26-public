import json
import sys

import requests

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
answers = json.load(open("hashes.json"))  # {"<token>": "ANSWER", ...}

r = requests.post(f"{URL}/api/new").json()
tokens = [video.split("/")[-1] for video in r["videos"]]
print(requests.post(f"{URL}/api/submit", json={"id": r["id"], "answers": [answers[t] for t in tokens]}).json())
