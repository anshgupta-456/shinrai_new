"""shinrai-box-mutate.py — mutation runs on the GPU box's test copy, not on the laptop.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Run from the laptop (the code must already be synced with ops/shinrai-box-tests.sh sync):
    SPEC=$(base64 -w0 spec.json) ; ssh BOX "cd ~/temp_data/shinrai-check/projects/shinrai && SPEC=$SPEC python3 -" < ops/shinrai-box-mutate.py
spec.json: {"test": "<shell command, run in projects/shinrai>", "cases": [{"name": "...", "file": "BE/src/x.ts", "old": "...", "new": "..."}]}
Each case: the exact text must occur exactly once (else NOT APPLIED), the test runs against the mutant, the file is
restored and its hash checked. A mutant is "red" when the test command fails.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys

spec = json.loads(base64.b64decode(os.environ["SPEC"]).decode("utf-8"))
ok = True
for case in spec["cases"]:
    path = case["file"]
    with open(path, "rb") as fh:
        original = fh.read()
    text = original.decode("utf-8")
    # The laptop's working copy may use CRLF (git on Windows); the spec is written with LF. Match the file.
    if "\r\n" in text:
        case = {**case, "old": case["old"].replace("\r\n", "\n").replace("\n", "\r\n"), "new": case["new"].replace("\r\n", "\n").replace("\n", "\r\n")}
    if text.count(case["old"]) != 1:
        print(f"NOT APPLIED: {case['name']} (found {text.count(case['old'])} times)")
        ok = False
        continue
    digest = hashlib.sha1(original).hexdigest()
    try:
        with open(path, "wb") as fh:
            fh.write(text.replace(case["old"], case["new"], 1).encode("utf-8"))
        run = subprocess.run(case.get("test", spec["test"]), shell=True, capture_output=True, text=True, timeout=1200)
        verdict = "red" if run.returncode != 0 else "SURVIVED"
        if verdict == "SURVIVED":
            ok = False
        print(f"{case['name']}: {verdict}")
    finally:
        with open(path, "wb") as fh:
            fh.write(original)
        with open(path, "rb") as fh:
            if hashlib.sha1(fh.read()).hexdigest() != digest:
                print(f"RESTORE FAILED: {path}")
                ok = False
print("all restored" if ok else "see above")
sys.exit(0 if ok else 1)
