"""Reconstrucción conservadora por estados, intervalos y evidencia de origen.

Las fechas RUSP ajustadas son la base. Las fechas propuestas nunca reemplazan
los datos de origen. No valida identidad ni certifica nombramientos.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..domain.models import Result
from ..common.text_normalization import identifier_key, position_key
from ..rusp.records import Report, RuspData
from .models import Block, Contribution, Episode, Trajectory
from .normalization import norm, link_reason, Equivalence
from .current_employment import validate_current
from .catalogo_institucional import CatalogoInstitucional

DAY = timedelta(days=1)
SFP = "secretaria de la funcion publica"
SABG = "secretaria anticorrupcion y buen gobierno"
LINEAGE = {SFP, SABG, "secretaria de anticorrupcion y buen gobierno"}


# Nombre histórico del punto de entrada del motor.
role = position_key

def rusp_key(r: Report) -> tuple[str, ...]:
    inst = norm(r.institution)
    if inst in LINEAGE and r.ramo == "27":
        inst = "sfp/sabg"
    # Código, UR, alta y sueldo no delimitan por sí solos un puesto.
    return (inst or f"sin-institucion-{r.ramo}-{r.reported_ur_code}",
            role(r.get("nombre_puesto")), identifier_key(r.get("nivel_tab_pagado")),
            norm(r.get("tipo_plaza")), norm(r.get("tipo_personal")),
            norm(r.get("tipo_contratacion")))


def refs(items) -> str:
    return "; ".join(dict.fromkeys(item.ref for item in items))


def overlap(a: date, b: date, c: date, d: date) -> bool:
    return a <= d and c <= b


def union(intervals):
    result = []
    for start, end in sorted(intervals):
        if start > end:
            continue
        if result and start <= result[-1][1] + DAY:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def subtract(start, end, intervals):
    cursor = start
    for lo, hi in union((max(start, a), min(end, b)) for a, b in intervals):
        if cursor < lo:
            yield cursor, lo - DAY
        cursor = max(cursor, hi + DAY)
    if cursor <= end:
        yield cursor, end


def _episodes(result: Result, cutoff: date, issues, events):
    grouped = defaultdict(list)
    for number, p in enumerate(result.periods, 1):
        ref = f"S{number}"
        end = p.end_date or cutoff
        if p.start_date > end or end == date.max or not norm(p.institution):
            issues.append(("PERIODO_SINAVID_INVALIDO", p.start_date, p.end_date, ref,
                           "Consultar la extracción original; no se inventarán fechas."))
            continue
        grouped[(norm(p.institution), norm(p.payroll_unit))].append(Contribution(ref, p, end))
    episodes = []
    for records in grouped.values():
        current = None
        for s in sorted(records, key=lambda x: (x.period.start_date, x.end, x.ref)):
            p = s.period
            if current and p.start_date == current.end + DAY:
                previous = current.members[-1].period
                old, new = previous.base_salary, p.base_salary
                detail = "Corte de cotización; sueldo no comparable."
                if old is not None and new is not None:
                    if old == new:
                        detail = "Corte de cotización sin variación salarial."
                    elif old > 0:
                        pct = (new - old) / old * 100
                        detail = f"Sueldo básico: {old} a {new}; variación {pct:+.2f}%. No prueba otro puesto."
                        if abs(new - old) <= Decimal("0.01"):
                            detail += " Diferencia de centavos."
                        if new == old * 10 or new * 10 == old:
                            issues.append(("ANOMALIA_SALARIAL", p.start_date, s.end, s.ref,
                                           "Factor diez; conservar el importe y verificar."))
                        if p.start_date.month == p.start_date.day == 1:
                            detail += " Posible ajuste anual, no exclusión de movimiento."
                        if abs(pct) >= 10:
                            detail += " Indicio salarial para revisión (umbral exploratorio, no regla de puesto)."
                    else:
                        detail = f"Sueldo básico: {old} a {new}; porcentaje indeterminado."
                events.append((p.start_date, "CORTE_SINAVID", s.ref, detail))
                current.members.append(s)
            else:
                if current:
                    if p.start_date <= current.end:
                        issues.append(("SOLAPAMIENTO_SINAVID", p.start_date, min(current.end, s.end),
                                       refs(current.members + [s]), "Conservar líneas de cotización separadas."))
                    else:
                        events.append((p.start_date, "REINGRESO_PAGADURIA", s.ref,
                                       f"{(p.start_date-current.end).days-1} días sin registro de esta pagaduría."))
                current = Episode([s])
                episodes.append(current)
                events.append((p.start_date, "INICIO_EPISODIO", s.ref, p.institution))
    episodes.sort(key=lambda e: (e.start, e.end, e.institution, e.unit))
    for i, a in enumerate(episodes):
        for b in episodes[i+1:]:
            if b.start > a.end:
                break
            if overlap(a.start, a.end, b.start, b.end):
                issues.append(("COTIZACIONES_SIMULTANEAS", b.start, min(a.end, b.end),
                               refs(a.members + b.members),
                               "Superposición documental; no confirma dos empleos efectivos."))
    return episodes


def _attribute_key(field: str, value: str) -> str:
    if field == "nombre_puesto":
        return role(value)
    if field in {"codigo_presupuestal", "id_ur_reportada", "fecha_ingreso_apf",
                 "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto"}:
        return identifier_key(value)
    return norm(value)


def _blocks(data: RuspData, issues, events):
    groups = defaultdict(list)
    for r in data.reports:
        groups[rusp_key(r)].append(r)
    result = []
    for items in groups.values():
        current = []
        for r in sorted(items, key=lambda a: (a.serial, a.number)):
            if current and r.serial > current[-1].serial + 1:
                result.append(Block(tuple(current)))
                current = []
            if current and r.serial != current[-1].serial:
                previous = current[-1]
                changes = [k for k in ("institucion", "nombre_puesto", "codigo_presupuestal",
                           "id_ur_reportada", "ur_reportada", "tipo_funcion",
                           "fecha_ingreso_apf", "fecha_ingreso_institucion",
                           "fecha_alta_ultimo_puesto") if _attribute_key(k, previous.get(k)) != _attribute_key(k, r.get(k))]
                if previous.salary != r.salary:
                    changes.append("remuneracion")
                if changes:
                    events.append((r.start, "ATRIBUTOS_RUSP", f"{previous.ref}; {r.ref}",
                                   "Cambios reportados sin división automática: " + ", ".join(changes)))
            current.append(r)
        if current:
            result.append(Block(tuple(current)))
    result.sort(key=lambda b: (b.start, b.end, b.first.number))
    for b in result:
        events.append((b.start, "ESTADO_RUSP", refs(b.reports[:1]),
                       b.first.get("nombre_puesto") or "Puesto no identificado"))
        if len({r.serial for r in b.reports}) == 1:
            issues.append(("ESTADO_DE_UNA_QUINCENA", b.start, b.end, refs(b.reports),
                           "No se elimina: posible movimiento breve, corrección o reporte provisional."))
        if any(not b.first.get(k) for k in ("nombre_puesto", "nivel_tab_pagado",
                                           "tipo_plaza", "tipo_contratacion")):
            issues.append(("ATRIBUTOS_INCOMPLETOS", b.start, b.end, refs(b.reports),
                           "No afirmar un nuevo nombramiento por datos ausentes."))
        by_q = defaultdict(list)
        for r in b.reports:
            by_q[r.serial].append(r)
        for qrows in by_q.values():
            if len(qrows) > 1:
                issues.append(("MULTIPLES_FILAS_RUSP", qrows[0].start, qrows[0].end, refs(qrows),
                               "Se conserva cada fila; no presupone empleos simultáneos."))
    for i, a in enumerate(result):
        for b in result[i+1:]:
            if b.start > a.end:
                break
            issues.append(("ESTADOS_RUSP_SUPERPUESTOS", b.start, min(a.end, b.end),
                           refs(a.reports + b.reports), "No resolver automáticamente configuraciones simultáneas."))
    return result


def _last_row(block: Block, issues) -> Report | None:
    last = [r for r in block.reports if r.serial == block.last.serial]
    def signature(r):
        # Variaciones de denominación de la misma UR se conservan en evidencia.
        return (rusp_key(r), r.reported_ur_code, r.ur_code,
                norm(r.unit) if not r.reported_ur_code else "",
                identifier_key(r.get("codigo_presupuestal")), r.basic, r.compensation,
                r.get("fecha_ingreso_apf"), r.get("fecha_ingreso_institucion"),
                r.get("fecha_alta_ultimo_puesto"), norm(r.get("tipo_funcion")),
                r.get("id_tipo_puesto_estrategico"))
    if len({signature(r) for r in last}) != 1:
        issues.append(("CIERRE_RUSP_AMBIGUO", block.last.start, block.end, refs(last),
                       "Última quincena con datos incompatibles; remuneración y metadatos de cierre indeterminados."))
        return None
    # Determinista y trazable: no selecciona máximo ni combina filas.
    chosen = min(last, key=lambda r: r.number)
    if chosen.salary is None:
        issues.append(("SUELDO_RUSP_INCOMPLETO", chosen.start, chosen.end, chosen.ref,
                       "No se imputa cero ni se sustituye por SINAVID cuando hay RUSP."))
    return chosen


def _reason(e: Episode, b: Block, equivalences, catalog=None) -> str:
    lo, hi = max(e.start, b.start), min(e.end, b.end)
    if lo > hi or not norm(b.first.institution):
        return ""
    # Se requiere coincidencia institucional además de la intersección temporal.
    reasons = [link_reason(e, r, max(lo, r.start), min(hi, r.end), equivalences, catalog)
               for r in b.reports if overlap(lo, hi, r.start, r.end)]
    if reasons and all(reasons):
        return "; ".join(dict.fromkeys(reasons))
    if (not equivalences and norm(e.institution) in LINEAGE
            and all(norm(r.institution) in LINEAGE and r.ramo == "27" for r in b.reports)):
        return "Correspondencia de trabajo SFP/SABG ramo 27 (verificar equivalencia institucional)."
    return ""


@dataclass
class Link:
    block: Block
    episode: Episode | None
    reason: str
    representative: Report | None
    start: date
    end: date
    notes: list[str] = field(default_factory=list)
    ambiguous: bool = False

    @property
    def changed(self):
        return self.start != self.block.start or self.end != self.block.end


def _links(episodes, blocks, issues, equivalences, catalog=None):
    links = []
    for b in blocks:
        matches = [(e, reason) for e in episodes if (reason := _reason(e, b, equivalences, catalog))]
        temporal = [e for e in episodes if overlap(e.start, e.end, b.start, b.end)]
        chosen = matches[0] if len(matches) == 1 else (None, "")
        l = Link(b, chosen[0], chosen[1], _last_row(b, issues), b.start, b.end,
                 ambiguous=len(matches) > 1)
        if not l.episode:
            detail = ("Más de una cotización compatible; no asignar el puesto." if matches else
                      "Existe intersección temporal, pero no correspondencia institucional acreditada."
                      if temporal else "Sin período SINAVID simultáneo en el archivo.")
            issues.append(("VINCULO_RUSP_NO_RESUELTO", b.start, b.end, refs(b.reports), detail))
            l.notes.append(detail)
            if catalog is not None and not matches:
                # Solo candidatos del cruce temporal; se conserva el vínculo sin resolver.
                for episode in temporal:
                    candidates = {}
                    for r in b.reports:
                        lo, hi = max(episode.start, r.start), min(episode.end, r.end)
                        if lo > hi:
                            continue
                        note = catalog.review(episode.institution, r.institution,
                                              r.ramo, r.year, lo, hi)
                        if note:
                            candidates.setdefault(note, []).append(r)
                    for note, reports in candidates.items():
                        issues.append(("CANDIDATO_HOMOLOGACION_PEF",
                                       max(episode.start, reports[0].start),
                                       min(episode.end, reports[-1].end),
                                       refs([*episode.members, *reports]), note))
                        l.notes.append(note)
        links.append(l)

    # Solo conciliar límites dentro de una línea inequívoca y en orden cronológico.
    for e in episodes:
        related = sorted([l for l in links if l.episode is e], key=lambda x: x.block.start)
        cuts = {s.period.start_date for s in e.members}
        for i, l in enumerate(related):
            b = l.block
            p = related[i-1] if i else None
            following = related[i+1] if i+1 < len(related) else None
            alta_values = {r.alta for r in b.reports if r.serial == b.first.serial}
            alta = next(iter(alta_values)) if len(alta_values) == 1 else None
            conflicts = [x for x in links if x is not l and
                         overlap(x.block.start, x.block.end, b.start, b.end)]
            # Parallel lines are preserved; even one overlapping report makes a
            # retroactive boundary ambiguous.
            if conflicts:
                l.ambiguous = True
                l.notes.append("Otro estado RUSP se superpone; conservar límites base.")
            if alta is None:
                continue
            entry = e.start <= alta <= min(e.end, b.end)
            inherited = p is not None and p.block.first.alta == alta
            if not entry or inherited:
                if alta != b.start:
                    l.notes.append("Alta histórica, heredada o incompatible; no define por sí sola el inicio.")
                continue
            if alta == b.start:
                continue
            if alta not in cuts:
                l.notes.append(f"Alta candidata {alta:%d/%m/%Y} sin corte SINAVID coincidente.")
                issues.append(("ALTA_SIN_CORTE", alta, b.start, b.first.ref,
                               "Se conserva la fecha ajustada; alta declarada para revisión."))
                continue
            if conflicts:
                issues.append(("ALTA_CON_SUPERPOSICION", min(alta, b.start), max(alta, b.start),
                               b.first.ref, "Alta y SINAVID coinciden, pero existen estados simultáneos."))
                continue
            if p is not None:
                # No cubrir una quincena faltante ni atravesar otro movimiento.
                if (p.block.end + DAY != b.start or alta <= p.start or p.ambiguous
                        or (following is not None and alta >= following.start)):
                    issues.append(("ALTA_NO_CONCILIADA", min(alta, b.start), max(alta, b.start),
                                   b.first.ref, "El ajuste cruzaría otro tramo o una ausencia de reportes."))
                    continue
                p.end = alta - DAY
                p.notes.append("Término propuesto por alta y corte SINAVID del estado siguiente; ver evidencia original.")
            elif any(x is not l and overlap(alta, b.start, x.block.start, x.block.end)
                     for x in links):
                issues.append(("ALTA_NO_CONCILIADA", min(alta, b.start), max(alta, b.start),
                               b.first.ref, "Hay otro estado en el intervalo que se propone ajustar."))
                continue
            l.start = alta
            l.notes.append("Inicio propuesto por alta declarada y corte SINAVID; conserva quincena original.")
            issues.append(("DESFASE_CONCILIADO", min(alta, b.start), max(alta, b.start),
                           b.first.ref, f"Inicio base {b.start:%d/%m/%Y}; propuesto {alta:%d/%m/%Y}."))
    return links


def consolidate(sinavid: Result, rusp: RuspData, cutoff: date, *,
                equivalences: tuple[Equivalence, ...] = (),
                catalog: CatalogoInstitucional | None = None, reviewer=None) -> Trajectory:
    """No consulta red; corte explícito por el llamante para reproducibilidad."""
    if not isinstance(cutoff, date) or cutoff == date.max:
        raise ValueError("Fecha de corte inválida.")
    issues, events, evidence, rows = [], [], [], []
    issues.append(("IDENTIDAD_NO_VERIFICADA", None, None, "SINAVID / RUSP",
                   "Utilice documentos de una sola persona; no se verifica identidad."))
    issues.extend(("ADVERTENCIA_RUSP", None, None, ref, note) for ref, note in rusp.warnings)
    if sinavid.warnings:
        issues.append(("ADVERTENCIAS_EXTRACCION", None, None, "SINAVID",
                       f"{len(sinavid.warnings)} advertencias del extractor; verificar PDF."))
    episodes = _episodes(sinavid, cutoff, issues, events)
    blocks = _blocks(rusp, issues, events)
    links = _links(episodes, blocks, issues, equivalences, catalog)
    if reviewer is not None:
        try:
            issues.extend(reviewer.review(episodes, blocks, links))
        except Exception as exc:
            issues.append(("IA_NO_DISPONIBLE", None, None, "IA local",
                           f"No se pudo generar sugerencias ({type(exc).__name__}); se conserva el motor original."))

    # Ausencias: solo se informa falta de evidencia, nunca desempleo confirmado.
    for source, intervals in (
        ("SINAVID", [(e.start, e.end) for e in episodes]),
        ("RUSP", [(b.start, b.end) for b in blocks]),
        ("AMBAS", [(e.start, e.end) for e in episodes] + [(b.start, b.end) for b in blocks]),
    ):
        merged = union(intervals)
        for a, b in zip(merged, merged[1:]):
            issues.append(("SIN_REGISTROS_" + source, a[1]+DAY, b[0]-DAY, source,
                           f"{(b[0]-a[1]).days-1} días sin registros en el archivo."))
    # (inicio, término, episodio, vínculo); no separar por ajustes salariales.
    segments = []
    for l in links:
        if l.episode and overlap(l.start, l.end, l.episode.start, l.episode.end):
            lo, hi = max(l.start, l.episode.start), min(l.end, l.episode.end)
            segments.append((lo, hi, l.episode, l))
            for a, b in subtract(l.start, l.end, [(lo, hi)]):
                segments.append((a, b, None, l))
        else:
            segments.append((l.start, l.end, None, l))
    for e in episodes:
        covered = [(a, b) for a, b, ep, _ in segments if ep is e]
        for a, b in subtract(e.start, e.end, covered):
            segments.append((a, b, e, None))

    seen_s, seen_r = set(), set()
    for index, (start, end, e, l) in enumerate(sorted(
            segments, key=lambda x: (x[0], x[1], x[2].institution if x[2] else "",
                                     x[3].block.first.number if x[3] else 0)), 1):
        ident = f"T{index:04d}"
        ss = [s for s in e.members if overlap(start, end, s.period.start_date, s.end)] if e else []
        rr = l.block.reports if l else ()
        closing = l.representative if l else None
        notes = list(l.notes) if l else []
        if e and e.open:
            notes.append(f"SINAVID abierto; corte de cálculo {cutoff:%d/%m/%Y}, no fecha de emisión.")
        if l:
            first = l.block.first
            institution = closing.institution if closing else first.institution
            if not institution and e:
                institution = e.institution
            position = (closing or first).get("nombre_puesto") or "No identificado"
            salary = closing.salary if closing else None
            concept = "RUSP: sueldo base + compensación" if salary is not None else "RUSP: incompleto"
            meta = tuple(closing.get(k) for k in ("ur_reportada", "nivel_tab_pagado",
                         "fecha_ingreso_apf", "fecha_ingreso_institucion",
                         "fecha_alta_ultimo_puesto", "tipo_plaza", "tipo_contratacion")) if closing else ("",)*7
            if e:
                notes.append(l.reason)
                confidence = ("E" if l.ambiguous or closing is None else "B" if l.changed or
                              "verificar" in l.reason or "Homologación institucional PEF" in l.reason or
                              sinavid.warnings else "A")
                source = "SINAVID / RUSP"
                if confidence == "A":
                    notes.append("Concordancia documental temporal e institucional; puesto reportado por RUSP.")
            else:
                source, confidence = "RUSP", "E" if l.ambiguous or closing is None else "C"
                notes.append("Sin cotización SINAVID vinculada en este intervalo.")
            if closing:
                notes.append(f"Sueldo y metadatos: última quincena original {closing.month:02d}/{closing.year} Q{closing.q}, {closing.ref}.")
            else:
                notes.append("Cierre ambiguo; no combinar filas.")
        else:
            institution, position = e.institution, "No identificado"
            salary = ss[-1].period.base_salary if ss else None
            concept = "SINAVID: sueldo básico cotizable" if salary is not None else "SINAVID: incompleto"
            meta, source, confidence = ("",)*7, "SINAVID", "C"
            notes.append("Sin puesto RUSP vinculado; conservar cotización y no inferir denominación.")
        if any(other is not e and overlap(start, end, other.start, other.end)
               for other in episodes) and e:
            notes.append("Cotizaciones superpuestas; verificar adscripción.")
            if l:
                confidence = "E"
        # A LA FECHA solo refleja el período abierto en la fuente. El puesto
        # RUSP no se extiende más allá de su último reporte ajustado.
        end_display = "A LA FECHA" if e and e.open and end == cutoff else end
        row_refs = refs([*ss, *rr])
        rows.append((ident, "Público", institution, position, start, end_display, salary,
                     concept, source, " ".join(dict.fromkeys(notes)), *meta, confidence, row_refs))
        for s in ss:
            seen_s.add(s.ref)
            p = s.period
            evidence.append((ident, s.ref, "SINAVID", f"Página {p.source_page}",
                             p.start_date, p.end_date or "A LA FECHA", p.start_date, s.end,
                             start, end, p.institution, p.payroll_unit, "", "",
                             p.base_salary, None, "", "", "Cotización original"))
        for r in rr:
            seen_r.add(r.ref)
            evidence.append((ident, r.ref, "RUSP", f"Fila {r.number}", *r.nominal,
                             r.start, r.end, start, end, r.institution, r.unit,
                             r.get("nombre_puesto"), r.get("nivel_tab_pagado"), r.basic,
                             r.compensation, r.get("fecha_alta_ultimo_puesto"),
                             "Sí" if closing is r else "", "Fila del bloque; no acredita todos los días propuestos."))
    # Los registros inválidos se mantienen en la extracción, además de su referencia.
    for number, p in enumerate(sinavid.periods, 1):
        ref = f"S{number}"
        if ref not in seen_s:
            evidence.append(("", ref, "SINAVID", f"Página {p.source_page}", p.start_date,
                             p.end_date or "A LA FECHA", None, None, None, None,
                             p.institution, p.payroll_unit, "", "", p.base_salary, None, "", "",
                             "Sin vínculo; revisar extracción."))
    for number, *values in rusp.raw_rows:
        ref = f"R{number}"
        if ref not in seen_r:
            evidence.append(("", ref, "RUSP", f"Fila {number}", None, None, None, None,
                             None, None, "", "", "", "", None, None, "", "",
                             "Fila inválida o sin vínculo; consultar vista RUSP."))
    result = Trajectory(tuple(rows), tuple(sorted(events, key=lambda x: x[0])),
                        tuple(issues), tuple(evidence), cutoff)
    return validate_current(result, episodes, links)
