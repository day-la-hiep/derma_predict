import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def get_ilds_ids() -> frozenset[str]:
    seed = Path(__file__).resolve().parents[3] / "graph_seed" / "ilds-baseline.json"
    return frozenset(term["id"] for term in json.loads(seed.read_bytes())["terms"])
