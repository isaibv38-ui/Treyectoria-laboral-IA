"""Port conservador del parser imssIntegration.js de Extractor_RUSP."""
from bisect import bisect_right
import re
import unicodedata

from .models import ImssPage, ImssPeriod, ImssResult, PersonalSummary
from .validators import (CURRENT_PATTERN, DATE_PATTERN, DATE_RE, MONEY_PATTERN,
                         clean, parse_date, parse_entity, parse_registration, parse_salary)

_PATTERNS = {
    "employer": r"Nombre\s+del\s+patr[oó]n",
    "registration": r"Registro\s+Patronal",
    "entity": r"Entidad\s+federativa",
    "start": r"Fecha\s+de\s+alta",
    "end": r"Fecha\s+de\s+baja",
    "salary": r"Salario\s+Base\s+de\s+Cotizaci[oó]n",
}
_LABELS = re.compile("|".join(fr"(?P<{key}>{pattern})" for key, pattern in _PATTERNS.items()), re.I)
_HISTORY = re.compile(r"Tu\s+historia\s+laboral", re.I)
_STOP = re.compile(r"(?im)^\s*Importante\s*:?\s*$")
_REPORT = re.compile(r"Constancia\s+de\s+Semanas\s+Cotizadas", re.I)
_GROUPED = re.compile(fr"^\s*[:*]?\s*(?P<start>{DATE_PATTERN})\s+(?P<end>{DATE_PATTERN}|{CURRENT_PATTERN})\s+[*:]?\s*\$?\s*(?P<salary>{MONEY_PATTERN})(?=\s|$)", re.I)
_MONEY = re.compile(fr"^\s*[*:]?\s*\$?\s*({MONEY_PATTERN})(?=\s|$)")
_FOOTER = re.compile(r"(?im)^\s*(?:p[aá]gina\s+\d+\s+de\s+\d+|gob\.mx|www\.imss\.gob\.mx)\s*$")


def is_imss_report(text: str) -> bool:
    markers = (_HISTORY, re.compile(_PATTERNS["employer"], re.I),
               re.compile(_PATTERNS["start"], re.I),
               re.compile(_PATTERNS["salary"], re.I),
               re.compile(r"(?:NSS|CURP)\s*:", re.I))
    # Evitar aceptar cualquier documento de empleo por tener fechas y salarios.
    return bool((_REPORT.search(text) or _HISTORY.search(text)) and
                sum(bool(marker.search(text)) for marker in markers) >= 3 and
                re.search(_PATTERNS["employer"], text, re.I))


def _summary(source: str) -> PersonalSummary:
    nss = re.search(r"\bNSS\s*:\s*(\d{11})(?!\d)", source, re.I)
    curp = re.search(r"\bCURP\s*:\s*([A-Z0-9]{18})(?![A-Z0-9])", source, re.I)
    emission = re.search(r"Fecha\s+de\s+emisi[oó]n\s+del\s+reporte", source, re.I)
    report_date = None
    if emission:
        region = source[emission.end():emission.end() + 220]
        region = re.split(r"\b(?:NSS|CURP)\s*:", region, maxsplit=1, flags=re.I)[0]
        match = DATE_RE.search(region)
        report_date = parse_date(match.group()) if match else None
    total = re.search(r"Total\s+de\s+semanas\s+cotizadas", source, re.I)
    weeks = None
    if total:
        region = source[total.end():total.end() + 260]
        region = re.split(r"Tu\s+(?:detalle\s+de\s+semanas\s+cotizadas|historia\s+laboral)", region, maxsplit=1, flags=re.I)[0]
        # Excluir los identificadores personales antes de buscar un total.
        region = re.sub(r"\b(?:CURP|NSS)\s*:\s*[A-Z0-9]+", "", region, flags=re.I)
        match = re.search(r"(?<![\w/])\d{1,5}(?![\w/])", region)
        weeks = int(match.group()) if match else None
    name = ""
    greeting = re.search(r"Estimado\s*\(a\)\s*,([\s\S]{0,320}?)(?=NSS\s*:)", source, re.I)
    if greeting:
        region = re.sub(r"Fecha\s+de\s+emisi[oó]n\s+del\s+reporte", "", greeting.group(1), flags=re.I)
        region = DATE_RE.sub("", region)
        candidates = [clean(line) for line in region.splitlines()
                      if re.fullmatch(r"[A-ZÁÉÍÓÚÜÑ' .-]{5,}", clean(line))]
        if candidates:
            name = max(candidates, key=len)
    return PersonalSummary(name, nss.group(1) if nss else "",
                           curp.group(1).upper() if curp else "", report_date, weeks)


def _first_line(value: str) -> str:
    return value.strip(" \r\n\t:").splitlines()[0].strip() if value.strip(" \r\n\t:") else ""


def _date_value(value: str):
    match = DATE_RE.match(value.strip(" \r\n\t:"))
    return parse_date(match.group()) if match else None


def _period(block: str, page_numbers: tuple[int, ...], used_ocr: bool) -> ImssPeriod:
    fields: dict[str, str] = {}
    warnings: list[str] = []
    matches = list(_LABELS.finditer(block))
    for i, match in enumerate(matches):
        key = match.lastgroup
        end = matches[i + 1].start() if i + 1 < len(matches) else len(block)
        value = _FOOTER.sub("", block[match.end():end]).strip(" \r\n\t:")
        if key in fields:
            warnings.append(f"Etiqueta repetida: {key}; revisar página.")
            if fields[key] != value:
                fields[key] = ""  # No elegir entre valores incompatibles.
        else:
            fields[key] = value
    # Tablas con tres encabezados consecutivos y una fila con sus tres valores.
    keys = [m.lastgroup for m in matches]
    if any(keys[i:i+3] == ["start", "end", "salary"] for i in range(len(keys)-2)):
        if not fields.get("start") and not fields.get("end"):
            grouped = _GROUPED.match(fields.get("salary", ""))
            if grouped:
                fields.update(grouped.groupdict())

    employer = clean(fields.get("employer", ""))
    registration, corrected = parse_registration(fields.get("registration", ""))
    entity = parse_entity(_first_line(fields.get("entity", "")))
    start = _date_value(fields.get("start", ""))
    end_value = _first_line(fields.get("end", ""))
    end = _date_value(end_value)
    current = bool(re.fullmatch(CURRENT_PATTERN, clean(end_value), re.I)) and end is None
    salary_match = _MONEY.match(fields.get("salary", ""))
    salary = parse_salary(salary_match.group(1)) if salary_match else None

    if corrected:
        warnings.append("Registro patronal: OCR '(' interpretado como C; verificar original.")
    for label, present in (("Nombre del patrón", employer), ("Registro patronal", registration),
                           ("Entidad federativa", entity), ("Fecha de alta", start),
                           ("Fecha de baja o vigencia explícita", end or current),
                           ("SBC", salary is not None)):
        if not present:
            warnings.append(f"{label}: ausente o inválido.")
    if start and end and end < start:
        warnings.append("Fecha de baja anterior al alta; revisar original.")
    return ImssPeriod(employer, registration, entity, start, end, salary,
                      current, page_numbers, used_ocr, tuple(warnings))


def parse_imss_pages(pages: tuple[ImssPage, ...], warnings: tuple[str, ...] = ()) -> ImssResult:
    starts, chunks, offset = [], [], 0
    for page in pages:
        text = unicodedata.normalize("NFC", page.text)
        starts.append(offset)
        chunks.append(text + "\n")
        offset += len(text) + 1
    source = "".join(chunks)
    if not is_imss_report(source):
        raise ValueError("El PDF no fue reconocido como Constancia de Semanas Cotizadas del IMSS.")
    history = _HISTORY.search(source)
    lo = history.end() if history else 0
    stop = _STOP.search(source, lo)
    hi = stop.start() if stop else len(source)
    blocks = list(re.finditer(_PATTERNS["employer"], source[lo:hi], re.I))
    periods = []
    for i, block in enumerate(blocks):
        start = lo + block.start()
        end = lo + blocks[i+1].start() if i+1 < len(blocks) else hi
        first_page = bisect_right(starts, start) - 1
        last_page = bisect_right(starts, max(start, end - 1)) - 1
        involved = pages[first_page:last_page+1]
        periods.append(_period(source[start:end], tuple(p.number for p in involved),
                               any(p.used_ocr for p in involved)))
    if not periods:
        raise ValueError("No se encontraron bloques laborales IMSS; revise el PDF.")
    return ImssResult(_summary(source[:lo] if history else source), tuple(periods), pages, warnings)
