"""Where does 1150 disappear? OCR -> parsed dimensions -> constraint graph."""
from __future__ import annotations
import sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision"): sys.path.insert(0,str(p))
import pypdfium2 as pdfium, httpx
from engineering_parser import parse_drawing_page
from factory_kernel.constraint_graph import build_constraint_graph
OCR="http://192.168.2.69:8829/ocr"
pdf=Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl/normaldrawing_1.pdf")
tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
doc=pdfium.PdfDocument(str(pdf)); png=tmp/"n1.png"
doc[0].render(scale=200/72.0).to_pil().convert("L").save(png)
with open(png,"rb") as fh:
    items=httpx.post(OCR,files={"file":("p.png",fh.read(),"image/png")},data={"language":"japan"},timeout=300).json().get("results") or []
text=" ".join(str(i.get("text") or "") for i in items)
regions=[{"id":f"r{n}","page":1,"bbox":i.get("bbox"),"text":i.get("text"),"confidence":1.0}
         for n,i in enumerate(items) if i.get("bbox")]

# 1. OCR
hits=[i for i in items if "1150" in str(i.get("text") or "")]
sys.stdout.write("1) OCR items containing '1150': %d\n"%len(hits))
for h in hits[:4]: sys.stdout.write("     text=%r bbox=%s\n"%(h.get("text"),[round(v) for v in (h.get("bbox") or [])]))
big=[str(i.get("text")) for i in items if any(t.isdigit() for t in str(i.get("text") or "")) ]
sys.stdout.write("   biggest numeric-looking OCR texts: %s\n"%sorted({t for t in big if t.strip().replace('.','').isdigit()}, key=lambda s:-float(s))[:8])

# 2. parsed dimensions
parse=parse_drawing_page(png, regions=regions, ocr_text=text)
dims=parse.dimensions or []
vals=sorted({float(getattr(d,'value',0) or 0) for d in dims}, reverse=True)
sys.stdout.write("2) parsed dimensions: %d ; distinct values (top 10): %s\n"%(len(dims),vals[:10]))
sys.stdout.write("   is 1150 among them? %s\n"%(1150.0 in vals))

# 3. constraint graph
graph=build_constraint_graph(parse, ocr_text=text)
lv=sorted(set(graph.linear_values()), reverse=True)
sys.stdout.write("3) graph.linear_values() (top 10): %s\n"%lv[:10])
sys.stdout.write("   is 1150 among them? %s\n"%(1150.0 in lv))
