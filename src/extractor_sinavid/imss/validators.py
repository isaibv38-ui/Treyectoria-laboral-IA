"""Validaciones estrictas: no inferir fechas ni convertir el SBC a mensual."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

DATE_PATTERN = r"(?<!\d)\d{1,2}\s*[/\-]\s*\d{1,2}\s*[/\-]\s*\d{4}(?!\d)"
DATE_RE = re.compile(DATE_PATTERN)
CURRENT_PATTERN = r"(?:vigente|a\s+la\s+fecha)"
MONEY_PATTERN = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?![\d.,])"
ENTITIES = ("Aguascalientes", "Baja California", "Baja California Sur", "Campeche",
            "Coahuila", "Colima", "Chiapas", "Chihuahua", "Ciudad de México",
            "Durango", "Guanajuato", "Guerrero", "Hidalgo", "Jalisco", "México",
            "Michoacán", "Morelos", "Nayarit", "Nuevo León", "Oaxaca", "Puebla",
            "Querétaro", "Quintana Roo", "San Luis Potosí", "Sinaloa", "Sonora",
            "Tabasco", "Tamaulipas", "Tlaxcala", "Veracruz", "Yucatán", "Zacatecas")


def clean(value: str) -> str:
    return " ".join(value.split())


def normalized(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", clean(value).casefold())
                   if not unicodedata.combining(c))


def parse_date(value: str) -> date | None:
    if not DATE_RE.fullmatch(value.strip()):
        return None
    day, month, year = map(int, re.split(r"\s*[/\-]\s*", value.strip()))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_salary(value: str) -> Decimal | None:
    token = value.strip().removeprefix("$").strip()
    if not re.fullmatch(MONEY_PATTERN, token):
        return None
    try:
        return Decimal(token.replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def parse_registration(value: str) -> tuple[str, bool]:
    token = value.strip().split(maxsplit=1)[0].upper() if value.strip() else ""
    # Regla de compatibilidad del extractor JS; dejar constancia de la corrección.
    corrected = bool(re.fullmatch(r"\(\d{9}", token))
    if corrected:
        token = "C" + token[1:]
    return (token if re.fullmatch(r"[A-Z0-9-]{8,14}", token) else "", corrected)


def parse_entity(value: str) -> str:
    key = normalized(value)
    aliases = {"estado de mexico": "México", "distrito federal": "Distrito Federal",
               "cdmx": "Ciudad de México", "coahuila de zaragoza": "Coahuila de Zaragoza",
               "michoacan de ocampo": "Michoacán de Ocampo", "veracruz de ignacio de la llave": "Veracruz de Ignacio de la Llave"}
    return aliases.get(key, next((entity for entity in ENTITIES if normalized(entity) == key), ""))
