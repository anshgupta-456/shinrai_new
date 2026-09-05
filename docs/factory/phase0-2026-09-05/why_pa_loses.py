"""Why Pipeline A's IR loses: which of the three conditions fails, per pair."""
from __future__ import annotations
import asyncio, sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision"): sys.path.insert(0,str(p))
import cv2, pypdfium2 as pdfium, httpx
import pipeline_a
OCR="http://192.168.2.69:8829/ocr"; DPI=200.0
base=Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
sys.stdout.write("MIN_CONF = %s\n\n"%pipeline_a.MIN_CONF)
for pdf in sorted(base.glob("*.pdf")):
    doc=pdfium.PdfDocument(str(pdf)); png=tmp/"pa.png"
    doc[0].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    with open(png,"rb") as fh:
        items=httpx.post(OCR,files={"file":("p.png",fh.read(),"image/png")},
                         data={"language":"japan"},timeout=300.0).json().get("results") or []
    text=" ".join(str(i.get("text") or "") for i in items)
    regions=[{"id":f"r{n}","page":1,"bbox":i.get("bbox"),"text":i.get("text"),"confidence":1.0}
             for n,i in enumerate(items) if i.get("bbox")]
    try:
        pa=asyncio.run(pipeline_a.run_pipeline_a(png, ocr_text=text,
                       payload={"regions":regions,"metadata":{}}, vision_images=[png]))
    except Exception as e:
        sys.stdout.write("%-22s EXCEPTION %s\n"%(pdf.stem,type(e).__name__)); continue
    ir=pa.validation.ir
    md=(ir.model_dump().get("metadata") or {}) if ir is not None else {}
    vr=md.get("verify_report") or {}
    qa=md.get("qa_drawing") or {}
    codes=[i.get("code") for i in (vr.get("issues") or []) if i.get("severity")=="error"]
    sys.stdout.write("%-22s skipped_vlm=%-5s conf=%.2f  verify.ok=%-5s qa.ok=%-5s qa.score=%s\n"%(
        pdf.stem, pa.skipped_vlm, pa.confidence, vr.get("ok"), qa.get("ok"), qa.get("score")))
    if codes: sys.stdout.write("      verify errors: %s\n"%codes[:6])
    if ir is not None:
        rect=next((e for e in ir.entities if e.kind=="rect"), None)
        sys.stdout.write("      IR: entities=%d features=%d plate=%s\n"%(
            len(ir.entities), len(ir.features), (rect.width,rect.height) if rect else None))
    sys.stdout.flush()
