"""
Data Acquisition Engine
数据获取引擎 - 自动监控和采集行业数据

职责：
- 定期监控数据源
- 自动采集最新内容
- 质量校验和去重
- 新鲜度自动标注
- 通知机制
"""

import sqlite3
import json
import logging
import hashlib
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass
import subprocess
import re

logger = logging.getLogger(__name__)


@dataclass
class DataSource:
    """数据源配置"""
    id: str
    industry: str
    source_name: str
    source_url: Optional[str]
    source_type: str  # api/crawler/subscription
    freshness_tier: str
    monitor_enabled: bool
    check_frequency: str
    keywords: List[str]
    last_checked_at: Optional[str]
    last_success_at: Optional[str]
    last_failure_at: Optional[str]
    failure_count: int


@dataclass
class FetchResult:
    """获取结果"""
    config_id: str
    items_found: int
    items_new: int
    items_updated: int
    status: str  # success/partial/failed
    error_message: Optional[str]
    items: List[Dict[str, Any]]


class DataAcquisitionEngine:
    """数据获取引擎"""

    # 质量阈值
    SIMILARITY_THRESHOLD = 0.85  # 相似度阈值，超过则跳过
    MIN_CONTENT_LENGTH = 100  # 最小内容长度

    # 来源可信度评分
    SOURCE_CREDIBILITY = {
        'government': 1.0,
        'association': 0.9,
        'research': 0.85,
        'media': 0.7,
        'blog': 0.5,
        'social': 0.3
    }

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path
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

    def get_enabled_sources(self) -> List[DataSource]:
        """获取所有启用的数据源"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM data_source_config
            WHERE monitor_enabled = 1
            ORDER BY industry, source_name
        """)

        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_source(row) for row in rows]

    def _row_to_source(self, row: sqlite3.Row) -> DataSource:
        return DataSource(
            id=row['id'],
            industry=row['industry'],
            source_name=row['source_name'],
            source_url=row['source_url'],
            source_type=row['source_type'],
            freshness_tier=row['freshness_tier'],
            monitor_enabled=bool(row['monitor_enabled']),
            check_frequency=row['check_frequency'],
            keywords=json.loads(row['keywords']) if row['keywords'] else [],
            last_checked_at=row['last_checked_at'],
            last_success_at=row['last_success_at'],
            last_failure_at=row['last_failure_at'],
            failure_count=row['failure_count']
        )

    def add_source(
        self,
        industry: str,
        source_name: str,
        source_url: Optional[str] = None,
        source_type: str = 'crawler',
        freshness_tier: str = 'WARM',
        check_frequency: str = 'daily',
        keywords: Optional[List[str]] = None
    ) -> DataSource:
        """添加数据源配置"""
        conn = self._get_conn()
        cursor = conn.cursor()

        source_id = str(datetime.now().timestamp())

        cursor.execute("""
            INSERT INTO data_source_config (
                id, industry, source_name, source_url, source_type,
                freshness_tier, monitor_enabled, check_frequency, keywords,
                last_checked_at, failure_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source_id, industry, source_name, source_url, source_type,
            freshness_tier, 1, check_frequency,
            json.dumps(keywords) if keywords else None,
            None, 0
        ))

        conn.commit()
        conn.close()

        return self.get_source(source_id)

    def get_source(self, config_id: str) -> Optional[DataSource]:
        """获取数据源配置"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM data_source_config WHERE id = ?
        """, (config_id,))

        row = cursor.fetchone()
        conn.close()

        return self._row_to_source(row) if row else None

    def check_due_sources(self) -> List[DataSource]:
        """获取需要检查的数据源"""
        conn = self._get_conn()
        cursor = conn.cursor()

        now = datetime.now()

        # 根据频率判断是否到期
        cursor.execute("""
            SELECT * FROM data_source_config
            WHERE monitor_enabled = 1
            AND (
                last_checked_at IS NULL
                OR (
                    check_frequency = 'daily'
                    AND datetime(last_checked_at) < datetime('now', '-1 day')
                )
                OR (
                    check_frequency = 'weekly'
                    AND datetime(last_checked_at) < datetime('now', '-7 day')
                )
                OR (
                    check_frequency = 'monthly'
                    AND datetime(last_checked_at) < datetime('now', '-30 day')
                )
            )
        """)

        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_source(row) for row in rows]

    def fetch_from_web(self, source: DataSource) -> FetchResult:
        """
        从网页获取内容

        使用minimax-mcp进行网页内容抓取
        """
        items = []

        try:
            # 导入MCP工具（这里需要实际集成）
            # 由于是在终端环境，我们通过subprocess调用mcporter

            if not source.source_url:
                return FetchResult(
                    config_id=source.id,
                    items_found=0,
                    items_new=0,
                    items_updated=0,
                    status='failed',
                    error_message='No URL configured',
                    items=[]
                )

            # 使用curl抓取（简单实现）
            cmd = f'curl -s "{source.source_url}" | head -c 50000'
            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode == 0:
                content = result.stdout

                # 提取正文（简单实现，实际需要更复杂的HTML解析）
                text = self._extract_text(content)

                if len(text) > self.MIN_CONTENT_LENGTH:
                    items.append({
                        'content': text,
                        'title': self._extract_title(content) or source.source_name,
                        'url': source.source_url,
                        'published_at': datetime.now().isoformat(),
                        'source_type': 'web_page'
                    })

            # 更新检查时间
            self._update_check_time(source.id, success=(len(items) > 0))

            return FetchResult(
                config_id=source.id,
                items_found=len(items),
                items_new=len(items),
                items_updated=0,
                status='success' if items else 'partial',
                error_message=None,
                items=items
            )

        except Exception as e:
            self._update_check_time(source.id, success=False)
            logger.error(f"抓取失败 {source.source_name}: {e}")

            return FetchResult(
                config_id=source.id,
                items_found=0,
                items_new=0,
                items_updated=0,
                status='failed',
                error_message=str(e),
                items=[]
            )

    def _extract_text(self, html: str) -> str:
        """简单HTML正文提取"""
        # 移除script和style标签
        text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
        # 移除HTML标签
        text = re.sub(r'<[^>]+>', '', text)
        # 清理空白
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def _extract_title(self, html: str) -> Optional[str]:
        """提取标题"""
        match = re.search(r'<title[^>]*>([^<]+)</title>', html, re.IGNORECASE)
        return match.group(1).strip() if match else None

    def search_keywords(self, keywords: List[str], limit: int = 10) -> List[Dict[str, Any]]:
        """
        通过关键词搜索最新内容

        使用minimax-mcp web_search
        """
        results = []

        try:
            # 构建搜索查询
            query = ' '.join(keywords[:5])

            # 调用minimax-mcp搜索
            # 这里需要通过subprocess调用mcporter
            cmd = f'mcporter search "{query}" --limit {limit}'
            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=60
            )

            if result.returncode == 0:
                # 解析结果（JSON格式）
                try:
                    data = json.loads(result.stdout)
                    for item in data.get('results', []):
                        results.append({
                            'title': item.get('title'),
                            'url': item.get('url'),
                            'snippet': item.get('snippet'),
                            'published_at': item.get('published_at'),
                            'source_type': 'search_result'
                        })
                except json.JSONDecodeError:
                    logger.warning(f"搜索结果解析失败: {result.stdout[:200]}")

        except Exception as e:
            logger.error(f"关键词搜索失败: {e}")

        return results

    def _compute_content_hash(self, content: str) -> str:
        """计算内容哈希"""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()

    def _is_duplicate(self, content_hash: str) -> bool:
        """检查是否重复"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT 1 FROM source_layer
            WHERE content_hash = ?
            LIMIT 1
        """, (content_hash,))

        exists = cursor.fetchone() is not None
        conn.close()

        return exists

    def _update_check_time(self, config_id: str, success: bool):
        """更新检查时间"""
        conn = self._get_conn()
        cursor = conn.cursor()

        now = datetime.now().isoformat()

        if success:
            cursor.execute("""
                UPDATE data_source_config
                SET last_checked_at = ?,
                    last_success_at = ?,
                    failure_count = 0
                WHERE id = ?
            """, (now, now, config_id))
        else:
            cursor.execute("""
                UPDATE data_source_config
                SET last_checked_at = ?,
                    last_failure_at = ?,
                    failure_count = failure_count + 1
                WHERE id = ?
            """, (now, now, config_id))

        conn.commit()
        conn.close()

    def run_monitor_cycle(self) -> Dict[str, Any]:
        """
        运行一次监控周期

        Returns:
            统计信息
        """
        due_sources = self.check_due_sources()

        stats = {
            'total_sources': len(due_sources),
            'success': 0,
            'partial': 0,
            'failed': 0,
            'total_items': 0,
            'new_items': 0
        }

        for source in due_sources:
            # 根据类型选择获取方式
            if source.source_type == 'api':
                # API获取（待实现）
                result = self._fetch_from_api(source)
            else:
                # 网页抓取
                result = self.fetch_from_web(source)

            # 统计
            if result.status == 'success':
                stats['success'] += 1
            elif result.status == 'partial':
                stats['partial'] += 1
            else:
                stats['failed'] += 1

            stats['total_items'] += result.items_found
            stats['new_items'] += result.items_new

            # 记录日志
            self._log_fetch(result)

            # 通知
            if result.status == 'failed':
                self._notify(
                    f"❌ 数据获取失败: {source.source_name} - {result.error_message}",
                    "WARNING"
                )

        return stats

    def _fetch_from_api(self, source: DataSource) -> FetchResult:
        """从API获取（待实现）"""
        return FetchResult(
            config_id=source.id,
            items_found=0,
            items_new=0,
            items_updated=0,
            status='failed',
            error_message='API fetch not implemented',
            items=[]
        )

    def _log_fetch(self, result: FetchResult):
        """记录获取日志"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO auto_fetch_log (
                id, config_id, fetched_at, items_found,
                items_new, items_updated, status, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(datetime.now().timestamp()),
            result.config_id,
            datetime.now().isoformat(),
            result.items_found,
            result.items_new,
            result.items_updated,
            result.status,
            result.error_message
        ))

        conn.commit()
        conn.close()

    def get_fetch_stats(self, days: int = 7) -> Dict[str, Any]:
        """获取获取统计"""
        conn = self._get_conn()
        cursor = conn.cursor()

        since = (datetime.now() - timedelta(days=days)).isoformat()

        stats = {}

        # 总体统计
        cursor.execute("""
            SELECT
                COUNT(*) as total,
                SUM(items_found) as total_items,
                SUM(items_new) as new_items,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed
            FROM auto_fetch_log
            WHERE fetched_at >= ?
        """, (since,))

        row = cursor.fetchone()
        stats['period'] = f'{days} days'
        stats['total_runs'] = row['total']
        stats['total_items_found'] = row['total_items'] or 0
        stats['total_new_items'] = row['new_items'] or 0
        stats['success_rate'] = round(row['success'] / row['total'] * 100, 1) if row['total'] > 0 else 0

        # 按源统计
        cursor.execute("""
            SELECT
                d.source_name,
                d.industry,
                COUNT(*) as runs,
                SUM(l.items_new) as new_items
            FROM auto_fetch_log l
            JOIN data_source_config d ON l.config_id = d.id
            WHERE l.fetched_at >= ?
            GROUP BY d.source_name
            ORDER BY new_items DESC
            LIMIT 10
        """, (since,))

        stats['top_sources'] = [
            {
                'source_name': row['source_name'],
                'industry': row['industry'],
                'runs': row['runs'],
                'new_items': row['new_items'] or 0
            }
            for row in cursor.fetchall()
        ]

        conn.close()

        return stats


if __name__ == "__main__":
    engine = DataAcquisitionEngine("bcms_test.db")

    # 初始化一些数据源
    sources = [
        {
            'industry': '新能源汽车',
            'source_name': '中国汽车工业协会',
            'source_url': 'https://www.caam.org.cn/',
            'freshness_tier': 'HOT',
            'keywords': ['新能源汽车销量', '产量数据']
        },
        {
            'industry': '餐饮',
            'source_name': '国家统计局',
            'source_url': 'https://www.stats.gov.cn/',
            'freshness_tier': 'HOT',
            'keywords': ['餐饮收入', '社会消费品零售']
        }
    ]

    for src in sources:
        existing = engine.add_source(**src)
        print(f"添加数据源: {existing.source_name}")

    print("\n获取统计:")
    print(engine.get_fetch_stats())
