import json
import os
import sys
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def test_api():
    base = "http://localhost:8000/api/v1/parking"
    token = os.environ.get("ALPR_API_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    
    # 1. Stats
    with urllib.request.urlopen(urllib.request.Request(f"{base}/stats", headers=headers)) as r:
        stats = json.loads(r.read())
        print("1. /stats ->", stats)
        
    # 2. Cameras
    with urllib.request.urlopen(urllib.request.Request(f"{base}/cameras", headers=headers)) as r:
        cameras = json.loads(r.read())
        print(f"2. /cameras -> {len(cameras)} cameras (clean / 0 records)")
        
    # 3. Sessions
    with urllib.request.urlopen(urllib.request.Request(f"{base}/sessions", headers=headers)) as r:
        sessions = json.loads(r.read())
        print(f"3. /sessions -> {len(sessions)} sessions")
        
if __name__ == "__main__":
    test_api()
