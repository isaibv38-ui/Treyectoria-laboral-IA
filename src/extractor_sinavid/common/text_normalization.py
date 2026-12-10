"""Claves de comparación independientes de los datos originales y su presentación."""
from __future__ import annotations

from functools import lru_cache
import re
import unicodedata


def fold_accents(value: str, *, preserve_enye: bool = True) -> str:
    """Quita marcas diacríticas, sin confundir ñ con n en nombres laborales."""
    pieces = []
    for char in unicodedata.normalize("NFC", value):
        if preserve_enye and char in "ñÑ":
            pieces.append(char)
        else:
            pieces.append("".join(c for c in unicodedata.normalize("NFD", char)
                                  if not unicodedata.combining(c)))
    return "".join(pieces)


def clean_spaces(value: str) -> str:
    return " ".join(value.split())


_ACCENTED = """administración adscripción adquisición área áreas
atención auditoría auditorías básico básica básicos básicas capacitación
clasificación código códigos comisión comunicación compensación contratación construcción
coordinación dirección distribución división educación ejecución
evaluación economía económica económico energía estadística estadísticas estadístico
federación fiscalización función gestión información informática informático
inspección instalación integración investigación jurídico jurídica jurídicos jurídicas
licitación médico médica médicos médicas méxico misión organización operación pagaduría
pagadurías planeación planificación población policía policías producción programación protección público
pública públicos públicas recaudación regulación remuneración representación
revisión sección selección subdirección supervisión técnica técnico técnicas
técnicos tecnología tecnologías tesorería titulación unión verificación vinculación
órgano órganos autónomo autónoma autónomos autónomas según análisis logística logístico logística informática diplomático diplomática químico química académico académica político política república procuraduría defensoría tesorería oficialía subsecretaría contraloría ingeniería ingeniería electrónica difusión inclusión resolución resoluciones notificación notificaciones
adquisición adquisiciones jurisdicción jurisdiccional administración
contaduría contabilidad investigación investigación inspección inspecciones
asesoría asesorías consultoría consultorías diagnóstico diagnósticos
trámite trámites organización organizaciones atención coordinación
documentación participación autorización certificación revisión
sanción sanciones prevención administración análisis planificación
presupuestación presupuestario jurídico jurídica médica médico
hidráulica hidráulico química químico
comunicación comunicaciones extensión promoción promoción estadística estadístico""".split()


# Diccionario local de errores explícitos; no se usa similitud difusa.
_TYPOS = {
    "adminstracion": "administración", "admnistracion": "administración",
    "departameto": "departamento", "depatamento": "departamento",
    "direcion": "dirección", "dirreccion": "dirección",
    "subdirecion": "subdirección", "cordinacion": "coordinación",
    "coordiancion": "coordinación", "contratcion": "contratación",
    "institucion": "institución", "instituccion": "institución",
    "instituciones": "instituciones", "pagaduria": "pagaduría",
    "resursos": "recursos", "recusos": "recursos",
    "serivicios": "servicios", "servcios": "servicios",
    "humanoss": "humanos", "finazas": "finanzas",
    "tecnlogia": "tecnología", "informacón": "información",
    "jefatrua": "jefatura", "subdirectcion": "subdirección",
    "administracón": "administración", "investigacionn": "investigación",
    "investigacón": "investigación", "adqusicion": "adquisición",
    "coordinacón": "coordinación", "resolucionn": "resolución",
}
_ACCENTS = {fold_accents(word): word for word in _ACCENTED}
_KNOWN_TYPOS = {fold_accents(word): corrected for word, corrected in _TYPOS.items()}
# "Secretaria" puede ser un puesto. La tilde se restaura solo en etiquetas
# institucionales mediante el formateador, no de forma indiscriminada.
_ACCENTS.pop("secretaria", None)
_ACCENTS.pop("secretarias", None)


def correct_word(word: str) -> str:
    """Corrige únicamente palabras del diccionario; mantiene grafías desconocidas."""
    key = fold_accents(word.casefold())
    return _KNOWN_TYPOS.get(key, _ACCENTS.get(key, word.casefold()))


_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_PUNCTUATION = str.maketrans({".": " ", ",": " "})


@lru_cache(maxsize=8192)
def _comparison_key(value: str) -> str:
    value = fold_accents(value.casefold()).translate(_PUNCTUATION)
    value = _WORD.sub(lambda m: fold_accents(_KNOWN_TYPOS.get(m[0], m[0])), value)
    return clean_spaces(value)


def comparison_key(value: object) -> str:
    """Clave para campos descriptivos; los puntos y comas separan palabras."""
    return _comparison_key("" if value is None else str(value))


def identifier_key(value: object) -> str:
    """Compara códigos sin quitar signos, tildes ni espacios internos."""
    return unicodedata.normalize("NFC", "" if value is None else str(value)).strip().casefold()


def position_key(value: object) -> str:
    """Mantiene las equivalencias de cargos ya aprobadas por el motor."""
    value = comparison_key(value)
    value = re.sub(r"\b(jefe|director|subdirector|abogado)\s*\(a\)", r"\1", value)
    value = re.sub(r"\b(jefa|directora|subdirectora|abogada)\b",
                   lambda m: {"jefa": "jefe", "directora": "director",
                              "subdirectora": "subdirector", "abogada": "abogado"}[m[0]], value)
    return clean_spaces(re.sub(r"\binvestigaciones\b", "investigacion", value))
