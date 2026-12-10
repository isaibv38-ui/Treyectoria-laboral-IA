from __future__ import annotations
import os
from pathlib import Path

class SemanticMatcher:
    def __init__(self, model_dir: Path):
        if not model_dir.is_dir(): raise FileNotFoundError(model_dir)
        os.environ.setdefault("HF_HUB_OFFLINE","1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
        from sentence_transformers import SentenceTransformer
        import torch
        torch.set_num_threads(2)
        self.model=SentenceTransformer(str(model_dir),device="cpu",local_files_only=True,trust_remote_code=False)
    def __call__(self,a: str,b: str) -> float:
        v=self.model.encode([a,b],normalize_embeddings=True,show_progress_bar=False)
        return float(v[0] @ v[1])

FEATURES=("gap","salary_delta","lexical","semantic","hierarchy_changed")
def train_catboost(rows: list[dict], labels: list[str], output: Path):
    from catboost import CatBoostClassifier
    if len(rows)!=len(labels) or len(set(labels))<2:
        raise ValueError("Se requieren ejemplos etiquetados de al menos dos clases")
    model=CatBoostClassifier(iterations=200,depth=4,thread_count=2,verbose=False,allow_writing_files=False,random_seed=42)
    model.fit([[float(r.get(k,float("nan"))) if r.get(k) is not None else float("nan") for k in FEATURES] for r in rows],labels)
    model.save_model(str(output))

def predict_catboost(path: Path, row: dict):
    from catboost import CatBoostClassifier
    model=CatBoostClassifier(thread_count=2)
    model.load_model(str(path))
    values=[float(row[k]) if row.get(k) is not None else float("nan") for k in FEATURES]
    return dict(zip(map(str,model.classes_),map(float,model.predict_proba([values])[0])))
