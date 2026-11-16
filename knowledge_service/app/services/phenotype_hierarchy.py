import asyncio
import logging
from collections import defaultdict, deque
from typing import Any, LiteralString

logger = logging.getLogger(__name__)

HPO_ROOT = "118"  # "Phenotypic abnormality"
# Người bệnh tự trả lời được: dấu hiệu da / móng / tóc ("Abnormality of the integument") và niêm mạc miệng, cộng vài triệu chứng toàn thân hay hỏi.
ASKABLE_ROOTS = ("1574", "11830")
ASKABLE_EXTRA = frozenset({"1945", "2829"})  # Fever, Arthralgia
MAX_CHILDREN = 20
_EDGES: LiteralString = """
MATCH (a:Entity {type: 'effect/phenotype'})-[:PHENOTYPE_PHENOTYPE]->(b:Entity {type: 'effect/phenotype'})
RETURN a.id AS a, b.id AS b
"""


class PhenotypeHierarchy:
    """Cây HPO dựng từ cạnh `PHENOTYPE_PHENOTYPE` của PrimeKG. Cạnh trong Neo4j có cả hai chiều nên không đọc cha / con theo chiều cạnh:
    độ sâu = khoảng cách BFS tới gốc HPO, cha = hàng xóm nông hơn đúng một bậc, con = hàng xóm sâu hơn đúng một bậc (đi theo cách này thì không gặp vòng)."""

    def __init__(self, edges: list[tuple[str, str]]) -> None:
        neighbors: dict[str, set[str]] = defaultdict(set)
        for a, b in edges:
            neighbors[a].add(b)
            neighbors[b].add(a)
        self.depth: dict[str, int] = {HPO_ROOT: 0}
        queue = deque([HPO_ROOT])
        while queue:
            node = queue.popleft()
            for n in neighbors.get(node, ()):
                if n not in self.depth:
                    self.depth[n] = self.depth[node] + 1
                    queue.append(n)
        self.parents: dict[str, list[str]] = {}
        self.children: dict[str, list[str]] = {}
        for node, d in self.depth.items():
            near = neighbors.get(node, set())
            self.parents[node] = sorted(n for n in near if self.depth.get(n) == d - 1)
            self.children[node] = sorted(n for n in near if self.depth.get(n) == d + 1)
        self.askable = frozenset(self.get_descendants(ASKABLE_ROOTS)) | ASKABLE_EXTRA

    def get_descendants(self, roots: tuple[str, ...]) -> set[str]:
        seen: set[str] = set()
        queue = deque(r for r in roots if r in self.depth)
        while queue:
            node = queue.popleft()
            if node in seen:
                continue
            seen.add(node)
            queue.extend(self.children.get(node, []))
        return seen

    def get_relatives(self, phenotype_id: str) -> dict[str, list[str]]:
        return {"parents": self.parents.get(phenotype_id, []), "children": self.children.get(phenotype_id, [])[:MAX_CHILDREN]}


_cache: PhenotypeHierarchy | None = None
_lock = asyncio.Lock()


async def get_phenotype_hierarchy(run: Any) -> PhenotypeHierarchy:
    """Dựng một lần mỗi process (37k cạnh, < 1 giây) rồi giữ trong RAM; `run` là `KnowledgeGraphService.run`."""
    global _cache
    async with _lock:
        if _cache is None:
            rows = await run(_EDGES)
            _cache = PhenotypeHierarchy([(str(r["a"]), str(r["b"])) for r in rows])
            logger.info("cây HPO: %d node có độ sâu, %d phenotype hỏi được", len(_cache.depth), len(_cache.askable))
        return _cache
