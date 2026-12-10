"""Formato de etiquetas en la presentación, nunca en las fuentes del motor."""
import re
import unicodedata
from functools import lru_cache

from ..common.text_normalization import clean_spaces, correct_word

# No aplicar a observaciones, evidencias, referencias, códigos o fechas.
_LABELS = frozenset({"sector", "emp-inst", "puesto", "ur reportada",
                     "tipo de plaza", "tipo de contratación", "institucion",
                     "pagaduria", "ur_reportada", "nombre_puesto", "tipo_plaza",
                     "tipo_personal", "tipo_contratacion", "tipo_funcion", "patrón", "entidad federativa"})
_INSTITUTION_LABELS = frozenset({"emp-inst", "institucion", "pagaduria",
                                 "ur reportada", "ur_reportada", "patrón"})
_CONNECTORS = frozenset("a al ante bajo con contra de del desde durante e el en entre hacia hasta la las los o para por según sin sobre tras u un una unos unas y".split())
_ACRONYMS = frozenset("APF ASF BANXICO CFE CJF CONADE CONAFOR CONAGUA CONAHCYT CONACYT CONALEP CONAPO CONAVI CONEVAL COFEPRIS CURP DIF DOF FGR FONACOT FOVISSSTE IMSS INAI INAH INBAL INE INEGI INFONAVIT INPI IPN ISSSTE LFT OIC PEMEX PGR RFC RUSP SABG SAT SCT SE SECTUR SEDATU SEDENA SEGOB SEMAR SEMARNAT SENER SEP SFP SHCP SIAP SICT SINAVID SRE SSA STPS UNAM UAM UR UMA I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split())
_SHORT_WORDS = frozenset("ano año bien de dos eje fin gas ley luz mar mes mil no paz pie red rol sal ser sol sur tres uno uso vía via vez voz".split())

# Conservar códigos compuestos con dígitos y abreviaturas con puntos.
_TOKEN = re.compile(r"(?=[\w/-]*\d)\w+(?:[-/]\w+)*|(?:[^\W\d_]\.){2,}|\w+", re.UNICODE)


@lru_cache(maxsize=4096)
def _format_label(value: str, institution: bool) -> str:
    # No tocar direcciones ni valores que puedan ser fórmulas.
    if not value.strip() or "@" in value or "://" in value or value.lstrip().startswith(("=", "+", "-")):
        return value
    value = clean_spaces(unicodedata.normalize("NFC", value)).rstrip(",").rstrip()
    # Quitar punto final redundante, pero respetar abreviaturas (S.A., C.V.).
    if value.endswith(".") and not re.search(r"(?:[^\W\d_]\.){2,}$", value):
        # Mantener abreviaturas de una sola palabra y códigos con dígitos.
        last_word = value.rsplit(" ", 1)[-1][:-1]
        if last_word.casefold() not in {"lic", "ing", "dr", "dra", "mtro", "mtra", "gral", "depto", "sr", "sra"} and not any(c.isdigit() for c in last_word):
            value = value.rstrip(".").rstrip()
    first = True

    def replace(match: re.Match) -> str:
        nonlocal first
        word = match.group(0)
        initial, first = first, False
        if not word.isalpha():
            return word
        key = word.casefold()
        if word.upper() in _ACRONYMS:
            return word.upper()
        # No transformar siglas cortas desconocidas salvo palabras comunes.
        if word.isupper() and 1 <= len(word) <= 3 and key not in _CONNECTORS and key not in _SHORT_WORDS:
            return word
        # Mantener grafías mixtas de nombres y marcas desconocidas.
        if not (word.isupper() or word.islower() or word.istitle()):
            return word
        if institution and key in {"secretaria", "secretaría"}:
            key = "secretaría"
        else:
            key = correct_word(key)
        return key if not initial and key in _CONNECTORS else key.capitalize()

    return _TOKEN.sub(replace, value)


def format_rows(headers, rows) -> tuple[tuple, ...]:
    """Devuelve una proyección; conserva valores no textuales y otras columnas."""
    labels = tuple(header.casefold() for header in headers)
    return tuple(tuple(_format_label(value, labels[i] in _INSTITUTION_LABELS)
                       if i < len(labels) and labels[i] in _LABELS and isinstance(value, str)
                       else value for i, value in enumerate(row)) for row in rows)
