"""The refusal reason now comes from the code, not from an external re-implementation."""
from __future__ import annotations
import json, sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
from vision.engineering_parser.ink_faces import part_face
import pypdfium2 as pdfium
from collections import Counter
DPI=200.0
base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
tmp = Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
tiers = {"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
tally = Counter(); per_tier = {}
bests = []
for tier, folder in tiers.items():
    c = Counter()
    for pdf in sorted((base/folder).rglob("*.pdf")):
        doc = pdfium.PdfDocument(str(pdf))
        got_face = False; reasons=[]
        for pi in range(min(len(doc), 6)):
            png = tmp/"r.png"
            try: doc[pi].render(scale=DPI/72.0).to_pil().convert("L").save(png)
            except Exception: continue
            face, notes = part_face(png, dpi=DPI)
            if face: got_face=True; break
            reasons += [n for n in notes if n=="no_enclosed_candidate" or n.startswith(("below_band","above_band","no_thick_ink"))]
        if got_face:
            c["FACE_FOUND"]+=1; tally["FACE_FOUND"]+=1
        else:
            # the file's verdict = the most optimistic page reason
            if any(r.startswith("below_band") for r in reasons):
                key="below_band"
                for r in reasons:
                    if r.startswith("below_band"): bests.append(float(r.split("best=")[1].rstrip(")")))
            elif any(r.startswith("above_band") for r in reasons): key="above_band"
            elif "no_enclosed_candidate" in reasons: key="no_enclosed_candidate"
            elif any(r=="no_thick_ink" for r in reasons): key="no_thick_ink"
            else: key="other"
            c[key]+=1; tally[key]+=1
    per_tier[tier]=c
    sys.stdout.write(f"{tier:<9} {dict(c)}\n")
sys.stdout.write(f"\nTOTAL    {dict(tally)}\n")
if bests:
    bests.sort()
    sys.stdout.write(f"below_band best candidates: min={bests[0]:.5f} median={bests[len(bests)//2]:.5f} max={bests[-1]:.5f} (n={len(bests)})\n")
