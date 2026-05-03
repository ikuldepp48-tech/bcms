"""
Source Layer Manager
原文层管理器 - 核心中的核心

原则：
- 原文层数据只可新增，不可修改
- 修改通过版本链实现
- 所有知识必须有原文锚点
"""

import sqlite3
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field, asdict
from pathlib import Path


@dataclass
class Source:
    """原文记录"""
    id: str
    content: str
    content_hash: str
    source_type: str
    source_url: Optional[str] = None
    title: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    ingested_at: Optional[str] = None
    freshness_tier: str = 'WARM'
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None
    freshness_score: float = 1.0
    deprecated: bool = False
    deprecation_note: Optional[str] = None
    version: int = 1
    parent_id: Optional[str] = None
    is_latest: bool = True
    metadata: Optional[Dict] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['deprecated'] = 1 if self.deprecated else 0
        d['is_latest'] = 1 if self.is_latest else 0
        return d


class SourceManager:
    """原文层管理器"""

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """初始化数据库，加载schema"""
        schema_path = Path(__file__).parent.parent / "schema.sql"
        with open(schema_path, 'r') as f:
            schema = f.read()
        
        conn = self._get_conn()
        conn.executescript(schema)
        conn.commit()
        conn.close()

    def _compute_hash(self, content: str) -> str:
        """计算内容SHA256哈希"""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()

    def _generate_id(self) -> str:
        """生成UUID"""
        return str(uuid.uuid4())

    def add_source(
        self,
        content: str,
        source_type: str,
        title: Optional[str] = None,
        source_url: Optional[str] = None,
        author: Optional[str] = None,
        published_at: Optional[str] = None,
        freshness_tier: str = 'WARM',
        valid_from: Optional[str] = None,
        valid_until: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> Source:
        """
        新增原文记录

        Args:
            content: 原始文本内容（一字不漏）
            source_type: video/article/audio/image/doc/data_report
            title: 标题
            source_url: 原始链接
            author: 作者
            published_at: 原始发布时间
            freshness_tier: 新鲜度等级 HOT/WARM/COLD/HISTORICAL
            valid_from: 有效期开始
            valid_until: 有效期结束，NULL=永不过期
            metadata: 扩展元数据

        Returns:
            Source对象
        """
        content_hash = self._compute_hash(content)
        
        # 检查是否已存在（相同哈希）
        if self._exists_by_hash(content_hash):
            raise ValueError(f"内容已存在: {content_hash[:16]}...")

        source_id = self._generate_id()
        now = datetime.now().isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO source_layer (
                id, content, content_hash, source_type, source_url, title,
                author, published_at, ingested_at, freshness_tier, valid_from,
                valid_until, freshness_score, deprecated, version, parent_id,
                is_latest, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source_id, content, content_hash, source_type, source_url, title,
            author, published_at, now, freshness_tier, valid_from, valid_until,
            1.0, 0, 1, None, 1, json.dumps(metadata) if metadata else None
        ))

        conn.commit()
        conn.close()

        return self.get_source(source_id)

    def _exists_by_hash(self, content_hash: str) -> bool:
        """检查内容哈希是否已存在"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM source_layer WHERE content_hash = ? LIMIT 1",
            (content_hash,)
        )
        exists = cursor.fetchone() is not None
        conn.close()
        return exists

    def get_source(self, source_id: str) -> Optional[Source]:
        """根据ID获取原文"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM source_layer WHERE id = ?",
            (source_id,)
        )
        row = cursor.fetchone()
        conn.close()

        if row is None:
            return None

        return Source(
            id=row['id'],
            content=row['content'],
            content_hash=row['content_hash'],
            source_type=row['source_type'],
            source_url=row['source_url'],
            title=row['title'],
            author=row['author'],
            published_at=row['published_at'],
            ingested_at=row['ingested_at'],
            freshness_tier=row['freshness_tier'],
            valid_from=row['valid_from'],
            valid_until=row['valid_until'],
            freshness_score=row['freshness_score'],
            deprecated=bool(row['deprecated']),
            deprecation_note=row['deprecation_note'],
            version=row['version'],
            parent_id=row['parent_id'],
            is_latest=bool(row['is_latest']),
            metadata=json.loads(row['metadata']) if row['metadata'] else None
        )

    def update_source(
        self,
        source_id: str,
        new_content: str,
        update_reason: str = None
    ) -> Source:
        """
        更新原文（实际上是新版本，原文不可修改）

        通过新增版本实现更新，保留历史版本链
        """
        old_source = self.get_source(source_id)
        if old_source is None:
            raise ValueError(f"Source not found: {source_id}")

        # 检查哈希是否相同
        new_hash = self._compute_hash(new_content)
        if new_hash == old_source.content_hash:
            raise ValueError("内容未变化，无需更新")

        now = datetime.now().isoformat()
        new_id = self._generate_id()

        conn = self._get_conn()
        cursor = conn.cursor()

        # 标记旧版本为非最新
        cursor.execute("""
            UPDATE source_layer SET is_latest = 0 WHERE id = ?
        """, (source_id,))

        # 插入新版本
        cursor.execute("""
            INSERT INTO source_layer (
                id, content, content_hash, source_type, source_url, title,
                author, published_at, ingested_at, freshness_tier, valid_from,
                valid_until, freshness_score, deprecated, version, parent_id,
                is_latest, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_id, new_content, new_hash, old_source.source_type,
            old_source.source_url, old_source.title, old_source.author,
            old_source.published_at, now, old_source.freshness_tier,
            old_source.valid_from, old_source.valid_until,
            old_source.freshness_score, 0, old_source.version + 1,
            source_id, 1, old_source.metadata
        ))

        conn.commit()
        conn.close()

        return self.get_source(new_id)

    def deprecate_source(
        self,
        source_id: str,
        deprecation_note: str,
        auto_promote_to_historical: bool = True
    ) -> Source:
        """
        废弃原文

        标记为deprecated，并可选地触发向历史经验的转化
        """
        source = self.get_source(source_id)
        if source is None:
            raise ValueError(f"Source not found: {source_id}")

        conn = self._get_conn()
        cursor = conn.cursor()

        if auto_promote_to_historical:
            # 转化为历史经验层
            new_tier = 'HISTORICAL'
            note = f"[HISTORICAL] {deprecation_note}"
        else:
            new_tier = source.freshness_tier
            note = deprecation_note

        cursor.execute("""
            UPDATE source_layer
            SET deprecated = 1,
                deprecation_note = ?,
                freshness_tier = ?
            WHERE id = ?
        """, (note, new_tier, source_id))

        conn.commit()
        conn.close()

        return self.get_source(source_id)

    def search(
        self,
        query: str,
        limit: int = 10,
        source_type: Optional[str] = None,
        freshness_tier: Optional[str] = None,
        include_deprecated: bool = False,
        since: Optional[str] = None,
        until: Optional[str] = None
    ) -> List[Source]:
        """
        全文检索原文

        使用FTS5进行高效检索
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        # FTS5查询
        fts_query = f'"{query}"' if ' ' in query else query

        sql = """
            SELECT s.* FROM source_layer s
            JOIN source_fts fts ON s.rowid = fts.rowid
            WHERE source_fts MATCH ?
        """
        params = [fts_query]

        if source_type:
            sql += " AND s.source_type = ?"
            params.append(source_type)

        if freshness_tier:
            sql += " AND s.freshness_tier = ?"
            params.append(freshness_tier)

        if not include_deprecated:
            sql += " AND s.deprecated = 0"

        if since:
            sql += " AND s.ingested_at >= ?"
            params.append(since)

        if until:
            sql += " AND s.ingested_at <= ?"
            params.append(until)

        sql += " ORDER BY rank LIMIT ?"
        params.append(limit)

        cursor.execute(sql, params)
        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_source(row) for row in rows]

    def _row_to_source(self, row: sqlite3.Row) -> Source:
        """将数据库行转换为Source对象"""
        return Source(
            id=row['id'],
            content=row['content'],
            content_hash=row['content_hash'],
            source_type=row['source_type'],
            source_url=row['source_url'],
            title=row['title'],
            author=row['author'],
            published_at=row['published_at'],
            ingested_at=row['ingested_at'],
            freshness_tier=row['freshness_tier'],
            valid_from=row['valid_from'],
            valid_until=row['valid_until'],
            freshness_score=row['freshness_score'],
            deprecated=bool(row['deprecated']),
            deprecation_note=row['deprecation_note'],
            version=row['version'],
            parent_id=row['parent_id'],
            is_latest=bool(row['is_latest']),
            metadata=json.loads(row['metadata']) if row['metadata'] else None
        )

    def get_version_history(self, source_id: str) -> List[Source]:
        """获取版本历史链"""
        history = []
        current_id = source_id

        while current_id:
            source = self.get_source(current_id)
            if source is None:
                break
            history.append(source)
            current_id = source.parent_id

        return history

    def count(self, **filters) -> int:
        """统计原文数量"""
        conn = self._get_conn()
        cursor = conn.cursor()

        sql = "SELECT COUNT(*) FROM source_layer WHERE 1=1"
        params = []

        for key, value in filters.items():
            if hasattr(value, '__name__') and value.__name__ == 'IS NULL':
                sql += f" AND {key} IS NULL"
            elif value is None:
                pass
            else:
                sql += f" AND {key} = ?"
                params.append(value)

        cursor.execute(sql, params)
        count = cursor.fetchone()[0]
        conn.close()

        return count

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        conn = self._get_conn()
        cursor = conn.cursor()

        stats = {}

        # 总数
        cursor.execute("SELECT COUNT(*) FROM source_layer")
        stats['total'] = cursor.fetchone()[0]

        # 按类型统计
        cursor.execute("""
            SELECT source_type, COUNT(*) 
            FROM source_layer 
            GROUP BY source_type
        """)
        stats['by_type'] = dict(cursor.fetchall())

        # 按新鲜度统计
        cursor.execute("""
            SELECT freshness_tier, COUNT(*) 
            FROM source_layer 
            GROUP BY freshness_tier
        """)
        stats['by_freshness'] = dict(cursor.fetchall())

        # 废弃统计
        cursor.execute("SELECT COUNT(*) FROM source_layer WHERE deprecated = 1")
        stats['deprecated'] = cursor.fetchone()[0]

        conn.close()

        return stats


# 测试代码
if __name__ == "__main__":
    mgr = SourceManager("bcms_test.db")

    # 测试添加
    source = mgr.add_source(
        content="这是测试原文内容，一字不漏存储。这是第二句话。",
        source_type="article",
        title="测试文章",
        source_url="https://example.com/test",
        author="测试作者",
        freshness_tier="WARM",
        valid_until="2027-12-31"
    )
    print(f"添加成功: {source.id}")
    print(f"内容哈希: {source.content_hash}")

    # 测试检索
    results = mgr.search("测试原文")
    print(f"检索到 {len(results)} 条结果")

    # 测试统计
    print(f"统计: {mgr.get_stats()}")

    # 测试版本历史
    source_v2 = mgr.update_source(source.id, "这是更新后的原文内容，一字不漏存储。这是修改后的第二句话。")
    print(f"更新成功: {source_v2.id}, 版本: {source_v2.version}")

    history = mgr.get_version_history(source_v2.id)
    print(f"版本历史: {len(history)} 个版本")
