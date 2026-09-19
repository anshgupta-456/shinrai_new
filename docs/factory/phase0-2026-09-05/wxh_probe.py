from __future__ import annotations
import sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision",F/"eval"): sys.path.insert(0,str(p))
import pypdfium2 as pdfium, httpx
from factory_kernel.ir_from_constraints import _RE_WXH, _HOLE_MARK_AFTER_WXH, _wxh_callout
from stl_ground_truth import metrics
OCR="http://192.168.2.69:8829/ocr"
base=Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
for pdf in sorted(base.glob("*.pdf")):
    truth=sorted(metrics(pdf.with_suffix(".stl")).bounds_mm,reverse=True)[:2]
    doc=pdfium.PdfDocument(str(pdf)); png=tmp/"w.png"
    doc[0].render(scale=200/72.0).to_pil().convert("L").save(png)
    with open(png,"rb") as fh:
        items=httpx.post(OCR,files={"file":("p.png",fh.read(),"image/png")},data={"language":"japan"},timeout=300).json().get("results") or []
    text=" ".join(str(i.get("text") or "") for i in items)
    got=_wxh_callout(text)
    sys.stdout.write("%-20s picked=%-14s truth=%.0f x %.0f\n"%(pdf.stem,str(got),truth[0],truth[1]))
    for n,m in enumerate(_RE_WXH.finditer(text)):
        if n>=6: break
        ctx=text[max(0,m.start()-26):m.end()+26].replace("\n"," ")
        blocked=bool(_HOLE_MARK_AFTER_WXH.match(text[m.end():m.end()+4]))
        sys.stdout.write("     %-12s %-8s ...%s...\n"%(m.group(0),"BLOCKED" if blocked else "taken" if n==0 or True else "",ctx))
    sys.stdout.flush()
