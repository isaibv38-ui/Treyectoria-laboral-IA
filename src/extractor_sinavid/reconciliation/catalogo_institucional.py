"""Catálogo PEF: identificación presupuestaria, no identidad laboral por sí sola."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
import sys

from ..common.text_normalization import comparison_key

FILENAME = "catalogo_historico_ramos_pef_2000_2026.json"

# Nombres institucionales completos para denominaciones temáticas del PEF.
# Se aplican exclusivamente a la entrada identificada por su ramo y siglas.
_FULL_NAMES = {
    ("02", "OPR"): ("Oficina de la Presidencia de la República",),
    ("04", "SEGOB"): ("Secretaría de Gobernación",),
    ("05", "SRE"): ("Secretaría de Relaciones Exteriores",),
    ("06", "SHCP"): ("Secretaría de Hacienda y Crédito Público",),
    ("07", "SEDENA"): ("Secretaría de la Defensa Nacional",),
    ("08", "SAGAR"): ("Secretaría de Agricultura, Ganadería y Desarrollo Rural",),
    ("08", "SAGARPA"): ("Secretaría de Agricultura, Ganadería, Desarrollo Rural, Pesca y Alimentación",),
    ("08", "SADER"): ("Secretaría de Agricultura y Desarrollo Rural",),
    ("09", "SCT"): ("Secretaría de Comunicaciones y Transportes",),
    ("09", "SICT"): ("Secretaría de Infraestructura, Comunicaciones y Transportes",),
    ("10", "SECOFI"): ("Secretaría de Comercio y Fomento Industrial",),
    ("10", "SE"): ("Secretaría de Economía",),
    ("11", "SEP"): ("Secretaría de Educación Pública",),
    ("12", "SSA"): ("Secretaría de Salud",),
    ("13", "SEMAR"): ("Secretaría de Marina",),
    ("14", "STPS"): ("Secretaría del Trabajo y Previsión Social",),
    ("15", "SRA"): ("Secretaría de la Reforma Agraria",),
    ("15", "SEDATU"): ("Secretaría de Desarrollo Agrario, Territorial y Urbano",),
    ("16", "SEMARNAP"): ("Secretaría de Medio Ambiente, Recursos Naturales y Pesca",),
    ("16", "SEMARNAT"): ("Secretaría de Medio Ambiente y Recursos Naturales",),
    ("18", "SENER"): ("Secretaría de Energía",),
    ("20", "SEDESOL"): ("Secretaría de Desarrollo Social",),
    ("20", "BIENESTAR"): ("Secretaría de Bienestar",),
    ("21", "SECTUR"): ("Secretaría de Turismo",),
    ("27", "SECODAM"): ("Secretaría de Contraloría y Desarrollo Administrativo",),
    ("27", "SFP"): ("Secretaría de la Función Pública",),
    ("27", "SABG"): ("Secretaría Anticorrupción y Buen Gobierno",
                     "Secretaría de Anticorrupción y Buen Gobierno"),
    ("36", "SSP"): ("Secretaría de Seguridad Pública",),
    ("36", "SSPC"): ("Secretaría de Seguridad y Protección Ciudadana",),
    ("38", "CONAHCYT"): ("Consejo Nacional de Humanidades, Ciencias y Tecnologías",),
    ("38", "SECIHTI"): ("Secretaría de Ciencia, Humanidades, Tecnología e Innovación",),
    ("40", "INEGI"): ("Instituto Nacional de Estadística y Geografía",),
    ("48", "CULTURA"): ("Secretaría de Cultura",),
    ("54", "MUJERES"): ("Secretaría de las Mujeres",),
    ("56", "IMSS-BIENESTAR"): ("IMSS Bienestar",),
}
# Agrupaciones que no representan un empleador único.
_UMBRELLA = frozenset({"01", "03", "47"})


def _ramo(value: object) -> str:
    value = str(value).strip()
    return value.zfill(2) if re.fullmatch(r"[0-9]{1,2}", value) else ""


@dataclass(frozen=True)
class RamoPeriod:
    ramo: str
    inicio: int
    fin: int
    nombre: str
    siglas: str
    tipo: str
    aliases: frozenset[str]

    @property
    def label(self) -> str:
        return f"{self.nombre} ({self.siglas})" if self.siglas else self.nombre

    @property
    def automatic(self) -> bool:
        return self.ramo not in _UMBRELLA and self.tipo != "General"


class CatalogoInstitucional:
    """Índice local por ramo/ejercicio y denominación exacta normalizada."""

    def __init__(self, entries: tuple[RamoPeriod, ...], cutoff: int):
        self.entries = entries
        self.cutoff = cutoff
        self._by_year: dict[tuple[str, int], RamoPeriod] = {}
        self._by_alias: dict[str, list[RamoPeriod]] = {}
        for entry in entries:
            for year in range(entry.inicio, entry.fin + 1):
                key = entry.ramo, year
                if key in self._by_year:
                    raise ValueError(f"Vigencia PEF superpuesta: ramo {entry.ramo}, {year}.")
                self._by_year[key] = entry
            for alias in entry.aliases:
                self._by_alias.setdefault(alias, []).append(entry)

    @classmethod
    def read(cls, path: Path) -> CatalogoInstitucional:
        with Path(path).open(encoding="utf-8-sig") as stream:
            raw = json.load(stream)
        cutoff = raw["metadata"]["ejercicio_de_corte"]
        if type(cutoff) is not int or not 2000 <= cutoff <= 9999:
            raise ValueError("Ejercicio de corte PEF inválido.")
        entries = []
        seen = set()
        for item in raw["ramos"]:
            ramo = _ramo(item["id_ramo"])
            if not ramo or ramo in seen:
                raise ValueError("Clave PEF inválida o duplicada.")
            seen.add(ramo)
            tipo = item["tipo"]
            if not isinstance(tipo, str) or not tipo.strip() or not item["historial"]:
                raise ValueError(f"Tipo o historial PEF inválido: {ramo}.")
            for h in item["historial"]:
                start, end = h["inicio"], h["fin"]
                end = cutoff if end is None else end
                name, acronym = h["nombre"], h["siglas"]
                if (type(start) is not int or type(end) is not int
                        or not 2000 <= start <= end <= cutoff
                        or not isinstance(name, str) or not comparison_key(name)
                        or (acronym is not None and not isinstance(acronym, str))):
                    raise ValueError(f"Entrada histórica PEF inválida: ramo {ramo}.")
                acronym = acronym or ""
                names = [name, acronym, *_FULL_NAMES.get((ramo, acronym), ())]
                if re.fullmatch(r"[A-Z]{2,8}", acronym):
                    names.append(".".join(acronym))
                aliases = frozenset(key for n in names if (key := comparison_key(n)))
                entries.append(RamoPeriod(ramo, start, end, name, acronym, tipo, aliases))
        if not entries:
            raise ValueError("Catálogo PEF vacío.")
        return cls(tuple(entries), cutoff)

    def lookup(self, ramo: object, year: int) -> RamoPeriod | None:
        return self._by_year.get((_ramo(ramo), year))

    def search(self, name: object, year: int | None = None) -> tuple[RamoPeriod, ...]:
        entries = self._by_alias.get(comparison_key(name), ())
        return tuple(e for e in entries if year is None or e.inicio <= year <= e.fin)

    def match(self, sinavid: str, rusp: str, ramo: str, report_year: int,
              start: date, end: date) -> str:
        """Ambos nombres deben resolver a una única entrada en sus ejercicios."""
        entry = self.lookup(ramo, report_year)
        if entry is None or not entry.automatic or start > end:
            return ""
        if self.search(rusp, report_year) != (entry,):
            return ""
        # Una Q1 puede pertenecer al ejercicio siguiente al período ajustado.
        # Se respeta el año original RUSP y el año real del cruce SINAVID.
        if any(self.search(sinavid, year) != (entry,)
               for year in range(start.year, end.year + 1)):
            return ""
        return (f"Homologación institucional PEF: ramo {entry.ramo}, "
                f"ejercicio {report_year}, {entry.label}.")

    def review(self, sinavid: str, rusp: str, ramo: str, report_year: int,
               start: date, end: date) -> str:
        """Solo indica candidatos, no acredita un vínculo ni cambia el empleador."""
        a, b = self.search(sinavid), self.search(rusp)
        code = _ramo(ramo)
        if not a or not code or self.match(sinavid, rusp, code, report_year, start, end):
            return ""
        codes_a, codes_b = {e.ramo for e in a}, {e.ramo for e in b}
        entry = self.lookup(code, report_year)
        if code in codes_a:
            context = f"Ramo PEF {code}, ejercicio {report_year}."
            if entry is None:
                return context + " Sin entrada vigente; no extrapolar el catálogo."
            if not entry.automatic:
                return context + " Agrupación presupuestaria; no acredita el mismo empleador."
            if code in codes_b:
                return context + " Denominación histórica, año o siglas ambiguos; revisar continuidad institucional."
            return context + " SINAVID corresponde al ramo, pero el nombre RUSP no confirma la institución; revisar UR y pagaduría."
        if b and code in codes_b and codes_a.isdisjoint(codes_b):
            return (f"Denominaciones PEF de ramos distintos ({', '.join(sorted(codes_a))} y "
                    f"{code}); no se presume sucesión institucional. Revisar equivalencia explícita.")
        return ""


def local_catalog_path() -> Path | None:
    """Busca el JSON distribuido con el proyecto o junto al ejecutable."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "config" / FILENAME)
        if getattr(sys, "_MEIPASS", None):
            candidates.append(Path(sys._MEIPASS) / "config" / FILENAME)
    candidates.extend((Path.cwd() / "config" / FILENAME,
                       Path(__file__).resolve().parents[3] / "config" / FILENAME))
    return next((path for path in candidates if path.is_file()), None)
