"""Revisión local de evidencia documental, sin decisiones laborales automáticas."""
from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import math
import os
import re
from typing import Callable
from rapidfuzz.fuzz import ratio
from ..common.text_normalization import comparison_key, position_key, identifier_key

def hierarchy(value: str) -> str:
    return next((word for word in ("subdirector", "director", "subsecretario",
                "secretario", "jefe", "coordinador", "analista", "asistente")
                if word in value.split()), "")

class LocalEmbeddings:
    def __init__(self, path: Path, prefix: str = "query: "):
        if not path.is_dir():
            raise FileNotFoundError("No se encontró el modelo local.")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        from sentence_transformers import SentenceTransformer
        import torch
        torch.set_num_threads(2)
        self.model = SentenceTransformer(str(path), device="cpu", local_files_only=True,
                                         trust_remote_code=False, model_kwargs={"use_safetensors": True})
        self.model.max_seq_length = 128
        self.prefix = prefix
        self.vectors = lru_cache(maxsize=1024)(self._encode)

    def _encode(self, value: str):
        return self.model.encode(self.prefix + value, normalize_embeddings=True,
                                 show_progress_bar=False)

    def __call__(self, a: str, b: str) -> float:
        return float(self.vectors(a) @ self.vectors(b))

class ReviewAssistant:
    def __init__(self, semantic: Callable[[str, str], float] | None = None):
        self.semantic = semantic
        self.warning = ""
        self._scores = {}

    @classmethod
    def from_environment(cls):
        assistant = cls()
        path = Path(os.getenv("TRAYECTORIA_AI_MODEL", "models/multilingual-e5-small"))
        if path.is_dir() or os.getenv("TRAYECTORIA_AI_MODEL"):
            try:
                assistant.semantic = LocalEmbeddings(path, os.getenv("TRAYECTORIA_AI_PREFIX", "query: "))
            except Exception as exc:
                assistant.warning = f"Modelo semántico no disponible ({type(exc).__name__}); se usa RapidFuzz."
        else:
            assistant.warning = "Modelo semántico no instalado; se usa RapidFuzz. Consulte INSTALL.md."
        return assistant

    def scores(self, a: str, b: str):
        key = tuple(sorted((a, b)))
        if key not in self._scores:
            lex, sem = ratio(a, b) / 100, None
            if self.semantic is not None and lex >= .40:
                try:
                    value = float(self.semantic(a, b))
                    if not math.isfinite(value):
                        raise ValueError("Puntaje no finito")
                    sem = max(-1., min(1., value))
                except Exception as exc:
                    self.warning = f"Falló la inferencia ({type(exc).__name__}); se conserva revisión textual."
                    self.semantic = None
            if len(self._scores) >= 4096:
                self._scores.clear()
            self._scores[key] = lex, sem
        return self._scores[key]

    @staticmethod
    def plausible(lex, sem):
        return lex >= .82 or (sem is not None and lex >= .40 and sem >= .90)

    @staticmethod
    def detail(a, b, lex, sem):
        extra = "" if sem is None else f"; similitud semántica {sem:.3f}"
        return (f"«{a}» / «{b}»: similitud textual {lex:.3f}{extra}. "
                "Candidato documental; no confirma equivalencia.")

    def review(self, episodes, blocks, links):
        issues = []
        for link in links:
            if link.episode is not None:
                continue
            block = link.block
            a = comparison_key(block.first.institution)
            if not a:
                continue
            candidates = []
            for episode in episodes:
                lo, hi = max(episode.start, block.start), min(episode.end, block.end)
                b = comparison_key(episode.institution)
                if lo > hi or not b or a == b:
                    continue
                lex, sem = self.scores(a, b)
                if self.plausible(lex, sem):
                    rank = .6 * lex + .4 * sem if sem is not None else lex
                    candidates.append((rank, lo, hi, episode, lex, sem))
            for _, lo, hi, episode, lex, sem in sorted(
                    candidates, key=lambda item: (-item[0], item[1], item[2]))[:3]:
                references = "; ".join(dict.fromkeys(
                    [x.ref for x in episode.members] + [x.ref for x in block.reports]))
                issues.append(("IA_CANDIDATO_INSTITUCION", lo, hi, references,
                    self.detail(block.first.institution, episode.institution, lex, sem) +
                    " Revisar institución, pagaduría, UR y vigencia antes de aprobar en config/equivalencias.json."))
        by_start = defaultdict(list)
        for block in blocks:
            by_start[block.first.serial].append(block)
        for previous in blocks:
            a = previous.last
            for following in by_start.get(a.serial + 1, ()):
                b = following.first
                if (b.start - a.end).days != 1:
                    continue
                metadata = ("institucion", "tipo_plaza", "tipo_personal", "tipo_contratacion")
                codes = ("nivel_tab_pagado", "id_ramo", "id_ur")
                if (not a.get("nivel_tab_pagado") or
                    any(comparison_key(a.get(k)) != comparison_key(b.get(k)) for k in metadata) or
                    any(identifier_key(a.get(k)) != identifier_key(b.get(k)) for k in codes)):
                    continue
                x, y = position_key(a.get("nombre_puesto")), position_key(b.get("nombre_puesto"))
                if not x or not y or x == y or hierarchy(x) != hierarchy(y):
                    continue
                if re.findall(r"\d+", x) != re.findall(r"\d+", y):
                    continue
                if any(a.get(k) and b.get(k) and a.get(k) != b.get(k)
                       for k in ("codigo_presupuestal", "fecha_alta_ultimo_puesto", "id_ur_reportada")):
                    continue
                lex, sem = self.scores(x, y)
                if self.plausible(lex, sem):
                    issues.append(("IA_CANDIDATO_VARIANTE_PUESTO", a.end, b.start, f"{a.ref}; {b.ref}",
                        self.detail(a.get("nombre_puesto"), b.get("nombre_puesto"), lex, sem) +
                        " Posible variante de escritura; se conservan ambos estados hasta revisión."))
        if self.warning:
            issues.append(("IA_ESTADO_MODELO", None, None, "IA local", self.warning))
        return issues
