import urllib.request

urls = [
    "http://127.0.0.1:8210/health",
    "http://127.0.0.1:8801/health",
    "http://127.0.0.1:8209/health",
]
for u in urls:
    try:
        r = urllib.request.urlopen(u, timeout=6)
        print(r.status, u, r.read()[:80])
    except Exception as e:
        print("FAIL", u, type(e).__name__, e)
