import urllib.request
r = urllib.request.urlopen("http://127.0.0.1:3001/health", timeout=8)
print(r.status, r.read()[:180])
