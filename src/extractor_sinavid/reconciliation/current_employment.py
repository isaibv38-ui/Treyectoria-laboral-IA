"""Validación conservadora de cotización abierta frente al último estado RUSP."""
from dataclasses import replace
from datetime import date, timedelta

from .models import HEADERS, EVIDENCE_HEADERS, Trajectory

DAY = timedelta(days=1)
H = {name: i for i, name in enumerate(HEADERS)}
E = {name: i for i, name in enumerate(EVIDENCE_HEADERS)}


def validate_current(trajectory: Trajectory, episodes, links) -> Trajectory:
    """Une únicamente la cola SINAVID contigua a un último estado inequívoco.

    Conserva evidencia de intervalos originales; la vigencia es de cotización,
    no una certificación del puesto después de la última quincena.
    """
    rows = list(trajectory.rows)
    evidence = list(trajectory.evidence)
    issues = list(trajectory.issues)
    latest = max((link.block.last.serial for link in links), default=None)
    for episode in episodes:
        if not episode.open:
            continue
        ref = episode.members[-1].ref
        def warn(reason):
            issues.append(("VIGENCIA_SINAVID_NO_VALIDADA", episode.members[-1].period.start_date,
                           trajectory.cutoff, ref, reason))
        candidates = [link for link in links if link.episode is episode
                      and link.block.last.serial == latest]
        if len(candidates) != 1:
            warn("No existe un único vínculo con la última quincena RUSP disponible.")
            continue
        link = candidates[0]
        last = link.block.end
        if (link.ambiguous or link.representative is None
                or not link.representative.get("nombre_puesto").strip()
                or "verificar" in link.reason.casefold()
                or not episode.members[-1].period.start_date <= last <= trajectory.cutoff
                or link.end != last
                or any(other is not link and other.block.last.serial == latest for other in links)
                or any(other is not episode and other.start <= trajectory.cutoff
                       and other.end >= last for other in episodes)):
            warn("Último puesto ambiguo, sin cobertura del registro abierto o con cotizaciones simultáneas.")
            continue
        # Resolver las filas mediante referencias de evidencia, no solo por nombre.
        rref = link.representative.ref
        candidate_ids = {item[E["id_trayectoria"]] for item in evidence
                         if item[E["referencia"]] == rref and item[E["fuente"]] == "RUSP"
                         and item[E["fila_salarial_elegida"]] == "Sí"}
        open_ids = {item[E["id_trayectoria"]] for item in evidence
                    if item[E["referencia"]] == ref and item[E["fuente"]] == "SINAVID"}
        candidates_rows = [row for row in rows if row[H["ID"]] in candidate_ids & open_ids
                           and row[H["Fuente(s)"]] == "SINAVID / RUSP"
                           and row[H["F-Fin"]] == (last if last < trajectory.cutoff else "A LA FECHA")]
        if len(candidates_rows) != 1:
            warn("No se identificó un tramo final conciliado inequívoco.")
            continue
        old = candidates_rows[0]
        tail = [row for row in rows if row[H["ID"]] in open_ids
                and row[H["Fuente(s)"]] == "SINAVID"
                and row[H["F-Ini"]] == last + DAY and row[H["F-Fin"]] == "A LA FECHA"]
        if last < trajectory.cutoff and len(tail) != 1:
            warn("La cola abierta no es contigua al último tramo RUSP.")
            continue
        if old[H["Confiabilidad"]] == "E":
            warn("La conciliación previa contiene una ambigüedad.")
            continue
        ident = old[H["ID"]]
        note = (f"Vigencia de cotización SINAVID vinculada al último puesto RUSP "
                f"documentado hasta {last:%d/%m/%Y}. No acredita el puesto después de esa fecha.")
        new = list(old)
        new[H["F-Fin"]] = "A LA FECHA"
        new[H["Observaciones"]] = old[H["Observaciones"]] + " " + note
        if last < trajectory.cutoff:
            new[H["Confiabilidad"]] = "B"
        if tail:
            removed = tail[0]
            tail_id = removed[H["ID"]]
            refs = dict.fromkeys((old[H["ID evidencia"]] + "; " + removed[H["ID evidencia"]]).split("; "))
            new[H["ID evidencia"]] = "; ".join(ref for ref in refs if ref)
            rows.remove(removed)
            # Reasignar evidencia SINAVID sin extender las fechas propuestas de RUSP.
            for i, item in enumerate(evidence):
                if item[E["id_trayectoria"]] == tail_id:
                    changed = list(item)
                    changed[E["id_trayectoria"]] = ident
                    changed[E["detalle"]] += " Cola de cotización vigente; puesto no acreditado por RUSP."
                    evidence[i] = tuple(changed)
        rows[rows.index(old)] = tuple(new)
        issues.append(("VIGENCIA_SINAVID_VINCULADA", last, trajectory.cutoff,
                       f"{ref}; {rref}", note))
    return replace(trajectory, rows=tuple(rows), evidence=tuple(evidence), issues=tuple(issues))


def order_newest(trajectory: Trajectory) -> Trajectory:
    """Orden final estable descendente; fechas desconocidas al final."""
    def key(row):
        start = row[H["F-Ini"]]
        return (0, -start.toordinal()) if isinstance(start, date) else (1, 0)
    return replace(trajectory, rows=tuple(sorted(trajectory.rows, key=key)))
