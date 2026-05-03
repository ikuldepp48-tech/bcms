"""
Freshness Manager
新鲜度管理器 - 自动追踪和衰减

职责：
- 每日新鲜度扫描
- 过期数据自动处理
- 升级转化：过期数据 → 历史经验
- 提醒机制
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Callable
from pathlib import Path

from .source_manager import SourceManager, Source

logger = logging.getLogger(__name__)


class FreshnessManager:
    """新鲜度管理器"""

    # 衰减率配置
    DECAY_RATES = {
        'HOT': 0.01,      # 每日降1%
        'WARM': 0.005,    # 每日降0.5%
        'COLD': 0.0,      # 不衰减
        'HISTORICAL': 0.0 # 不衰减
    }

    # 过期触发阈值（新鲜度分数）
    FRESHNESS_THRESHOLD = 0.3

    # 即将过期提醒天数
    EXPIRY_WARNING_DAYS = 30

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path
        self.source_mgr = SourceManager(db_path)
        self._notification_callbacks: List[Callable] = []

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def add_notification_callback(self, callback: Callable):
        """添加通知回调"""
        self._notification_callbacks.append(callback)

    def _notify(self, message: str, level: str = "INFO"):
        """触发通知"""
        logger.log(
            logging.INFO if level == "INFO" else logging.WARNING,
            message
        )
        for callback in self._notification_callbacks:
            try:
                callback(message, level)
            except Exception as e:
                logger.error(f"通知回调失败: {e}")

    def decay_all(self) -> Dict[str, int]:
        """
        对所有source执行新鲜度衰减

        Returns:
            处理的source数量统计
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        stats = {
            'total_processed': 0,
            'decayed': 0,
            'unchanged': 0,
            'errors': 0
        }

        try:
            # 获取所有非废弃且非HISTORICAL的source
            cursor.execute("""
                SELECT id, freshness_tier, freshness_score
                FROM source_layer
                WHERE deprecated = 0
                AND freshness_tier NOT IN ('COLD', 'HISTORICAL')
            """)

            for row in cursor.fetchall():
                stats['total_processed'] += 1
                try:
                    source_id = row['id']
                    tier = row['freshness_tier']
                    current_score = row['freshness_score']

                    # 计算衰减
                    decay_rate = self.DECAY_RATES.get(tier, 0.0)
                    new_score = max(0.1, current_score - decay_rate)

                    if new_score != current_score:
                        cursor.execute("""
                            UPDATE source_layer
                            SET freshness_score = ?
                            WHERE id = ?
                        """, (new_score, source_id))
                        stats['decayed'] += 1
                    else:
                        stats['unchanged'] += 1

                except Exception as e:
                    logger.error(f"衰减source失败 {row['id']}: {e}")
                    stats['errors'] += 1

            conn.commit()

        finally:
            conn.close()

        logger.info(f"新鲜度衰减完成: {stats}")
        return stats

    def check_expiring(self, days: int = 30) -> List[Source]:
        """
        检查即将过期的source

        Args:
            days: 多少天内即将过期

        Returns:
            即将过期的source列表
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        cutoff_date = (datetime.now() + timedelta(days=days)).isoformat()
        now = datetime.now().isoformat()

        cursor.execute("""
            SELECT id FROM source_layer
            WHERE deprecated = 0
            AND valid_until IS NOT NULL
            AND valid_until <= ?
            AND valid_until > ?
        """, (cutoff_date, now))

        ids = [row['id'] for row in cursor.fetchall()]
        conn.close()

        return [self.source_mgr.get_source(id) for id in ids if self.source_mgr.get_source(id)]

    def check_expired(self) -> List[Source]:
        """检查已过期的source"""
        conn = self._get_conn()
        cursor = conn.cursor()

        now = datetime.now().isoformat()

        cursor.execute("""
            SELECT id FROM source_layer
            WHERE deprecated = 0
            AND valid_until IS NOT NULL
            AND valid_until < ?
        """, (now,))

        ids = [row['id'] for row in cursor.fetchall()]
        conn.close()

        return [self.source_mgr.get_source(id) for id in ids if self.source_mgr.get_source(id)]

    def process_expired(self, auto_promote: bool = True) -> Dict[str, Any]:
        """
        处理已过期的source

        Args:
            auto_promote: 是否自动转化为历史经验

        Returns:
            处理结果统计
        """
        expired_sources = self.check_expired()

        stats = {
            'total_expired': len(expired_sources),
            'promoted': 0,
            'deprecated': 0,
            'errors': 0
        }

        for source in expired_sources:
            try:
                if auto_promote:
                    # 检查是否有足够的关联数据形成历史经验
                    related_count = self._count_related_sources(source)

                    if related_count >= 3:
                        # 有足够数据，可以转化为历史经验
                        self.source_mgr.deprecate_source(
                            source.id,
                            f"已转化为历史经验（关联{related_count}条数据）",
                            auto_promote_to_historical=True
                        )
                        stats['promoted'] += 1

                        self._notify(
                            f"✅ 知识升级：'{source.title}' 已转化为历史经验",
                            "INFO"
                        )
                    else:
                        # 数据不足，标记为废弃
                        self.source_mgr.deprecate_source(
                            source.id,
                            f"数据不足（仅{related_count}条关联），保留作为历史参考",
                            auto_promote_to_historical=False
                        )
                        stats['deprecated'] += 1
                else:
                    self.source_mgr.deprecate_source(
                        source.id,
                        "有效期已过",
                        auto_promote_to_historical=False
                    )
                    stats['deprecated'] += 1

            except Exception as e:
                logger.error(f"处理过期source失败 {source.id}: {e}")
                stats['errors'] += 1

        logger.info(f"过期处理完成: {stats}")
        return stats

    def _count_related_sources(self, source: Source) -> int:
        """统计关联的source数量（同一主题/行业）"""
        if not source.title:
            return 0

        conn = self._get_conn()
        cursor = conn.cursor()

        # 简单实现：通过标题关键词匹配
        keywords = source.title.split()[:3]  # 取前3个词

        if not keywords:
            conn.close()
            return 0

        pattern = '%' + '%'.join(keywords) + '%'

        cursor.execute("""
            SELECT COUNT(*) FROM source_layer
            WHERE title LIKE ?
            AND id != ?
            AND deprecated = 0
        """, (pattern, source.id))

        count = cursor.fetchone()[0]
        conn.close()

        return count

    def get_freshness_report(self) -> Dict[str, Any]:
        """获取新鲜度报告"""
        conn = self._get_conn()
        cursor = conn.cursor()

        report = {
            'timestamp': datetime.now().isoformat(),
            'total_sources': 0,
            'freshness_distribution': {},
            'expiring_soon': 0,
            'expired': 0,
            'avg_freshness_score': 0.0
        }

        # 总数
        cursor.execute("SELECT COUNT(*) FROM source_layer WHERE deprecated = 0")
        report['total_sources'] = cursor.fetchone()[0]

        # 新鲜度分布
        cursor.execute("""
            SELECT freshness_tier, COUNT(*), AVG(freshness_score)
            FROM source_layer
            WHERE deprecated = 0
            GROUP BY freshness_tier
        """)
        for row in cursor.fetchall():
            report['freshness_distribution'][row['freshness_tier']] = {
                'count': row[1],
                'avg_score': round(row[2], 3) if row[2] else 0
            }

        # 即将过期数量
        cutoff = (datetime.now() + timedelta(days=30)).isoformat()
        now = datetime.now().isoformat()
        cursor.execute("""
            SELECT COUNT(*) FROM source_layer
            WHERE deprecated = 0
            AND valid_until IS NOT NULL
            AND valid_until <= ?
            AND valid_until > ?
        """, (cutoff, now))
        report['expiring_soon'] = cursor.fetchone()[0]

        # 已过期数量
        cursor.execute("""
            SELECT COUNT(*) FROM source_layer
            WHERE deprecated = 0
            AND valid_until IS NOT NULL
            AND valid_until < ?
        """, (now,))
        report['expired'] = cursor.fetchone()[0]

        # 平均新鲜度分数
        cursor.execute("""
            SELECT AVG(freshness_score)
            FROM source_layer
            WHERE deprecated = 0
        """)
        avg = cursor.fetchone()[0]
        report['avg_freshness_score'] = round(avg, 3) if avg else 0

        conn.close()

        return report

    def set_validity_period(
        self,
        source_id: str,
        valid_from: Optional[str] = None,
        valid_until: Optional[str] = None
    ) -> Source:
        """设置有效期"""
        source = self.source_mgr.get_source(source_id)
        if source is None:
            raise ValueError(f"Source not found: {source_id}")

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE source_layer
            SET valid_from = ?, valid_until = ?
            WHERE id = ?
        """, (valid_from, valid_until, source_id))

        conn.commit()
        conn.close()

        return self.source_mgr.get_source(source_id)


# 测试代码
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    mgr = FreshnessManager("bcms_test.db")

    # 新鲜度报告
    print("新鲜度报告:")
    print(mgr.get_freshness_report())

    # 执行衰减
    print("\n执行新鲜度衰减:")
    print(mgr.decay_all())

    # 检查过期
    print("\n已过期:")
    print(mgr.check_expired())

    print("\n即将过期（30天内）:")
    print(mgr.check_expiring(30))
