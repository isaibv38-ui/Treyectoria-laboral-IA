from __future__ import annotations
from pathlib import Path
from datetime import date, datetime
import re
from calendar import monthrange
from .core import Record, amount, normalize

def parse_date(value):
    if isinstance(value,datetime): return value.date()
    if isinstance(value,date): return value
    for fmt in ("%d/%m/%Y","%Y-%m-%d","%d-%m-%Y"):
        try: return datetime.strptime(str(value).strip(),fmt).date()
        except ValueError: pass
    raise ValueError("Fecha inválida")

def read_rusp(path: Path):
    from openpyxl import load_workbook
    wb=load_workbook(path,read_only=True,data_only=True)
    records=[]; issues=[]
    try:
        rows=iter(wb.active.values)
        headers=next(rows,())
        keys=[normalize(str(x or "")).replace(" ","") for x in headers]
        for n,row in enumerate(rows,2):
            data=dict(zip(keys,row))
            def get(*names):
                return next((data[k] for k in names if data.get(k) is not None),None)
            if not any(x is not None for x in row): continue
            try:
                inst=get("INSTITUCION","NOMBREINSTITUCION","ENTIDAD")
                start=get("FECHAINICIO","FINICIO")
                end=get("FECHAFIN","FFIN","FECHATERMINO")
                if start is not None and end is not None:
                    start,end=parse_date(start),parse_date(end)
                else:
                    y,m,q=map(int,(get("ANIO","ANO"),get("MES"),get("QUINCENA")))
                    if q not in (1,2): raise ValueError("Quincena inválida")
                    start=date(y,m,1 if q==1 else 16)
                    end=date(y,m,15 if q==1 else monthrange(y,m)[1])
                base=amount(get("SUELDOBASETAB","SUELDOBASE","SUELDO"))
                comp=amount(get("COMPENSACIONGARANTIZADA","COMPENSACION"))
                salary=base+(comp or 0) if base is not None else None
                records.append(Record("RUSP",str(inst or ""),start,end,str(get("NOMBREPUESTO","PUESTO") or ""),str(get("PAGADURIA") or ""),salary,f"fila {n}"))
            except (ValueError,TypeError,OverflowError) as exc:
                issues.append(f"RUSP fila {n}: {exc}")
    finally: wb.close()
    return records,issues

def pdf_pages(path: Path, ocr_factory=None):
    import fitz
    import numpy as np
    engine=None
    with fitz.open(path) as doc:
        for n,page in enumerate(doc,1):
            text=page.get_text().strip()
            if len(text)<40:
                if engine is None:
                    if ocr_factory is None:
                        from rapidocr import RapidOCR
                        from rapidocr import LangRec
                        engine=RapidOCR(params={"Global.intra_op_num_threads":2,"Global.inter_op_num_threads":1,"Rec.lang_type":LangRec.LATIN})
                    else: engine=ocr_factory()
                pix=page.get_pixmap(dpi=180,colorspace=fitz.csRGB,alpha=False)
                arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
                output=engine(arr)
                text="\n".join(output.txts or ())
            yield n,text

def read_pdf(path: Path, source: str):
    # Preserve raw text and require verification rather than guessing table associations.
    records=[]; issues=[]; raw=[]
    for n,text in pdf_pages(path):
        raw.append({"source":source,"page":n,"text":text})
        issues.append(f"{source} página {n}: verificar institución, fechas y sueldo en la vista de captura.")
    return records,issues,raw
