"""What the decoupling buys: how often the hole lane now RUNS, and what it places."""
from __future__ import annotations
import sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision"): sys.path.insert(0,str(p))
import pypdfium2 as pdfium, httpx
OCR="http://192.168.2.69:8829/ocr"
import pipeline_a
from engineering_parser import parse_drawing_page
from collections import Counter
DPI=200.0
base=Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings")
tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
tiers={"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
tally=Counter(); placed=Counter(); why=Counter()
for tier,folder in tiers.items():
    for pdf in sorted((base/folder).rglob("*.pdf")):
        doc=pdfium.PdfDocument(str(pdf))
        png=tmp/"h.png"
        try: doc[0].render(scale=DPI/72.0).to_pil().convert("L").save(png)
        except Exception: continue
        try:
            with open(png,"rb") as fh:
                items=httpx.post(OCR,files={"file":("p.png",fh.read(),"image/png")},
                                 data={"language":"japan"},timeout=240.0).json().get("results") or []
            text=" ".join(str(i.get("text") or "") for i in items)
            regions=[{"id":f"r{n}","page":1,"bbox":i.get("bbox"),"text":i.get("text"),"confidence":1.0}
                     for n,i in enumerate(items) if i.get("bbox")]
            parse=parse_drawing_page(png, regions=regions, ocr_text=text)
            _b,h=pipeline_a._extent_binding_hint([png],png,parse,ocr_text=text)
        except Exception as e:
            tally["error"]+=1; continue
        if h is None:
            tally["lane_not_reached"]+=1; continue
        src=next((n.split("=")[1] for n in h.notes if n.startswith("source=")),"?")
        tally[src]+=1
        if h.features: placed[src]+=1
        for n in h.notes:
            if n in ("no_scale","no_ink_holes","bad_frame"): why[n]+=1
sys.stdout.write("hole lane, per file (page 1):\n")
for k,v in tally.most_common():
    sys.stdout.write("   %-18s %3d   placed holes on %d\n"%(k,v,placed[k]))
sys.stdout.write("\ntotal files reaching the lane: %d\n"%sum(v for k,v in tally.items() if k not in ("lane_not_reached","error")))
