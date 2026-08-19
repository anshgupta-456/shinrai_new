import socket
import urllib.request

for p in (8900, 8080, 8081, 8082, 8910, 8210, 8801, 3001, 8209):
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect(("127.0.0.1", p))
        print(f"{p} open")
    except OSError:
        print(f"{p} closed")
    finally:
        s.close()

for u in (
    "http://127.0.0.1:8080/health",
    "http://127.0.0.1:8081/health",
    "http://127.0.0.1:8082/health",
    "http://127.0.0.1:8210/health",
    "http://127.0.0.1:8801/health",
    "http://127.0.0.1:3001/health",
):
    try:
        r = urllib.request.urlopen(u, timeout=6)
        print(r.status, u, r.read()[:90])
    except Exception as e:
        print("FAIL", u, type(e).__name__)
