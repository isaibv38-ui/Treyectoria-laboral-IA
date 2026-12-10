from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, asdict
from datetime import date
from decimal import Decimal, InvalidOperation
from rapidfuzz.fuzz import ratio

def normalize(value: str) -> str:
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", s.upper()).split())

def position_key(value: str) -> str:
    s = normalize(value)
    for a, b in {"DEPTO":"DEPARTAMENTO","DIR":"DIRECTOR","GRAL":"GENERAL","SUBDIRETOR":"SUBDIRECTOR"}.items():
        s = re.sub(r"\b"+a+r"\b", b, s)
    return s

def hierarchy(value: str) -> str:
    s = position_key(value)
    return next((x for x in ("SUBDIRECTOR","DIRECTOR","JEFE","ANALISTA","COORDINADOR") if x in s.split()), "")

def amount(value: object) -> Decimal | None:
    try:
        d = Decimal(str(value).replace("$","").replace(",","").strip())
        return d if d.is_finite() and d >= 0 else None
    except (InvalidOperation, ValueError):
        return None

@dataclass(frozen=True)
class Record:
    source: str
    institution: str
    start: date
    end: date
    position: str = ""
    payroll: str = ""
    salary: Decimal | None = None
    evidence: str = ""

    def __post_init__(self):
        if self.end < self.start or not self.institution.strip():
            raise ValueError("Periodo o institución inválidos")

    def serialize(self):
        return {k: str(v) if isinstance(v,(date,Decimal)) else v for k,v in asdict(self).items()}

def compare_positions(a: str, b: str, semantic=None) -> dict:
    x,y = position_key(a),position_key(b)
    if not x or not y:
        return {"status":"sin evidencia","lexical":None,"semantic":None}
    lexical = ratio(x,y)/100
    score = semantic(x,y) if semantic else None
    if hierarchy(x) and hierarchy(y) and hierarchy(x)!=hierarchy(y):
        status="diferente"
    elif x==y:
        status="coincidencia textual"
    else:
        status="revisar"
    return {"status":status,"lexical":lexical,"semantic":score}

def review_pairs(records: list[Record], semantic=None) -> list[dict]:
    groups={}
    for r in records:
        groups.setdefault((r.source,normalize(r.institution),normalize(r.payroll)),[]).append(r)
    result=[]
    for group in groups.values():
        group.sort(key=lambda r:(r.start,r.end))
        for a,b in zip(group,group[1:]):
            gap=(b.start-a.end).days-1
            delta=float((b.salary-a.salary)/a.salary) if a.salary and b.salary is not None else None
            cmp=compare_positions(a.position,b.position,semantic)
            flags=[]
            if gap>0: flags.append("intervalo sin registros")
            if gap<0: flags.append("solapamiento")
            if delta is not None and abs(delta)>=0.2: flags.append("variación salarial >=20% (indicio)")
            if cmp["status"]=="diferente": flags.append("jerarquía distinta")
            result.append({"anterior":a.serialize(),"posterior":b.serialize(),"dias_sin_registro":gap,"variacion_salarial":delta,"comparacion":cmp,"indicios":flags})
    return result

def cross_sources(records: list[Record]) -> list[dict]:
    result=[]
    for i,a in enumerate(records):
        for b in records[i+1:]:
            if a.source==b.source: continue
            overlap=(min(a.end,b.end)-max(a.start,b.start)).days+1
            if overlap<=0: continue
            similarity=ratio(normalize(a.institution),normalize(b.institution))/100
            if similarity>=0.65:
                result.append({"a":a.serialize(),"b":b.serialize(),"dias_solapados":overlap,"similitud_institucion":similarity,"estado":"candidato para revisión"})
    return result
