"""
Knowledge Unit Manager
知识单元管理器

职责：
- 从原文提取知识单元
- 管理知识单元元数据（标签、行业、框架等）
- 关联时序模式、历史经验、方法论
"""

import sqlite3
import json
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from pathlib import Path

from .source_manager import SourceManager


@dataclass
class KnowledgeUnit:
    """知识单元"""
    id: str
    source_id: str
    extraction: str
    tags: List[str] = None
    frameworks: List[str] = None
    industries: List[str] = None
    use_cases: List[str] = None
    temporal_pattern_id: Optional[str] = None
    experience_id: Optional[str] = None
    principle_ids: List[str] = None
    freshness_tier: str = 'WARM'
    valid_until: Optional[str] = None
    freshness_score: float = 1.0
    citation_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


class KnowledgeUnitManager:
    """知识单元管理器"""

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path
        self.source_mgr = SourceManager(db_path)

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_ku(
        self,
        source_id: str,
        extraction: str,
        tags: Optional[List[str]] = None,
        frameworks: Optional[List[str]] = None,
        industries: Optional[List[str]] = None,
        use_cases: Optional[List[str]] = None,
        temporal_pattern_id: Optional[str] = None,
        experience_id: Optional[str] = None,
        principle_ids: Optional[List[str]] = None,
        freshness_tier: str = 'WARM',
        valid_until: Optional[str] = None
    ) -> KnowledgeUnit:
        """创建知识单元"""
        # 验证source存在
        source = self.source_mgr.get_source(source_id)
        if source is None:
            raise ValueError(f"Source not found: {source_id}")

        ku_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO knowledge_unit (
                id, source_id, extraction, tags, frameworks, industries,
                use_cases, temporal_pattern_id, experience_id, principle_ids,
                freshness_tier, valid_until, freshness_score, citation_count,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            ku_id, source_id, extraction,
            json.dumps(tags) if tags else None,
            json.dumps(frameworks) if frameworks else None,
            json.dumps(industries) if industries else None,
            json.dumps(use_cases) if use_cases else None,
            temporal_pattern_id, experience_id,
            json.dumps(principle_ids) if principle_ids else None,
            freshness_tier, valid_until, 1.0, 0, now, now
        ))

        conn.commit()
        conn.close()

        return self.get_ku(ku_id)

    def get_ku(self, ku_id: str) -> Optional[KnowledgeUnit]:
        """获取知识单元"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM knowledge_unit WHERE id = ?", (ku_id,))
        row = cursor.fetchone()
        conn.close()

        if row is None:
            return None

        return self._row_to_ku(row)

    def _row_to_ku(self, row: sqlite3.Row) -> KnowledgeUnit:
        """行转知识单元"""
        return KnowledgeUnit(
            id=row['id'],
            source_id=row['source_id'],
            extraction=row['extraction'],
            tags=json.loads(row['tags']) if row['tags'] else [],
            frameworks=json.loads(row['frameworks']) if row['frameworks'] else [],
            industries=json.loads(row['industries']) if row['industries'] else [],
            use_cases=json.loads(row['use_cases']) if row['use_cases'] else [],
            temporal_pattern_id=row['temporal_pattern_id'],
            experience_id=row['experience_id'],
            principle_ids=json.loads(row['principle_ids']) if row['principle_ids'] else [],
            freshness_tier=row['freshness_tier'],
            valid_until=row['valid_until'],
            freshness_score=row['freshness_score'],
            citation_count=row['citation_count'],
            created_at=row['created_at'],
            updated_at=row['updated_at']
        )

    def update_ku(
        self,
        ku_id: str,
        extraction: Optional[str] = None,
        tags: Optional[List[str]] = None,
        frameworks: Optional[List[str]] = None,
        industries: Optional[List[str]] = None,
        use_cases: Optional[List[str]] = None,
        principle_ids: Optional[List[str]] = None
    ) -> KnowledgeUnit:
        """更新知识单元"""
        ku = self.get_ku(ku_id)
        if ku is None:
            raise ValueError(f"KnowledgeUnit not found: {ku_id}")

        updates = []
        params = []

        if extraction is not None:
            updates.append("extraction = ?")
            params.append(extraction)
        if tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps(tags))
        if frameworks is not None:
            updates.append("frameworks = ?")
            params.append(json.dumps(frameworks))
        if industries is not None:
            updates.append("industries = ?")
            params.append(json.dumps(industries))
        if use_cases is not None:
            updates.append("use_cases = ?")
            params.append(json.dumps(use_cases))
        if principle_ids is not None:
            updates.append("principle_ids = ?")
            params.append(json.dumps(principle_ids))

        if updates:
            updates.append("updated_at = ?")
            params.append(datetime.now().isoformat())
            params.append(ku_id)

            conn = self._get_conn()
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE knowledge_unit SET {', '.join(updates)} WHERE id = ?",
                params
            )
            conn.commit()
            conn.close()

        return self.get_ku(ku_id)

    def increment_citation(self, ku_id: str) -> int:
        """增加引用计数"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE knowledge_unit
            SET citation_count = citation_count + 1,
                last_used_at = ?
            WHERE id = ?
        """, (datetime.now().isoformat(), ku_id))

        conn.commit()
        conn.close()

        ku = self.get_ku(ku_id)
        return ku.citation_count if ku else 0

    def search(
        self,
        query: Optional[str] = None,
        tags: Optional[List[str]] = None,
        industries: Optional[List[str]] = None,
        frameworks: Optional[List[str]] = None,
        min_citation: int = 0,
        limit: int = 20
    ) -> List[KnowledgeUnit]:
        """搜索知识单元"""
        conn = self._get_conn()
        cursor = conn.cursor()

        conditions = ["1=1"]
        params = []

        if query:
            conditions.append("extraction LIKE ?")
            params.append(f"%{query}%")

        if tags:
            for tag in tags:
                conditions.append("tags LIKE ?")
                params.append(f"%\"{tag}\"%")

        if industries:
            for ind in industries:
                conditions.append("industries LIKE ?")
                params.append(f"%\"{ind}\"%")

        if frameworks:
            for fw in frameworks:
                conditions.append("frameworks LIKE ?")
                params.append(f"%\"{fw}\"%")

        if min_citation > 0:
            conditions.append("citation_count >= ?")
            params.append(min_citation)

        params.append(limit)

        cursor.execute(f"""
            SELECT * FROM knowledge_unit
            WHERE {' AND '.join(conditions)}
            ORDER BY citation_count DESC, freshness_score DESC
            LIMIT ?
        """, params)

        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_ku(row) for row in rows]

    def get_by_source(self, source_id: str) -> List[KnowledgeUnit]:
        """获取某原文的所有知识单元"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM knowledge_unit
            WHERE source_id = ?
            ORDER BY created_at DESC
        """, (source_id,))

        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_ku(row) for row in rows]

    def get_hot(self, limit: int = 20) -> List[KnowledgeUnit]:
        """获取高引用知识单元"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM knowledge_unit
            ORDER BY citation_count DESC, freshness_score DESC
            LIMIT ?
        """, (limit,))

        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_ku(row) for row in rows]

    def count(self) -> int:
        """统计知识单元数量"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM knowledge_unit")
        count = cursor.fetchone()[0]
        conn.close()
        return count


if __name__ == "__main__":
    mgr = KnowledgeUnitManager("bcms_test.db")

    print(f"当前知识单元数量: {mgr.count()}")
    print(f"高引用知识单元: {mgr.get_hot(5)}")
