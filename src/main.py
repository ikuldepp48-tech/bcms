"""
BCMS - Business Consulting Memory System
Main Entry Point
"""

import argparse
import logging
import sys
from pathlib import Path

from .source_manager import SourceManager
from .knowledge_unit import KnowledgeUnitManager
from .freshness_manager import FreshnessManager
from .query_pipeline import QueryPipeline
from .data_acquisition import DataAcquisitionEngine
from .vector_store import VectorStore

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class BCMS:
    """BCMS主类"""

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path

        # 初始化各个管理器
        self.source_mgr = SourceManager(db_path)
        self.ku_mgr = KnowledgeUnitManager(db_path)
        self.freshness_mgr = FreshnessManager(db_path)
        self.query_pipeline = QueryPipeline(db_path)
        self.data_engine = DataAcquisitionEngine(db_path)
        self.vector_store = VectorStore(db_path)

    def stats(self):
        """获取系统统计"""
        stats = {
            'source_layer': self.source_mgr.get_stats(),
            'knowledge_units': {
                'total': self.ku_mgr.count(),
                'hot': len(self.ku_mgr.get_hot(100))
            },
            'freshness': self.freshness_mgr.get_freshness_report(),
            'vector': self.vector_store.health_check(),
            'data_fetch': self.data_engine.get_fetch_stats()
        }
        return stats

    def run_freshness_cycle(self):
        """运行新鲜度管理周期"""
        logger.info("开始新鲜度衰减...")
        decay_result = self.freshness_mgr.decay_all()
        logger.info(f"新鲜度衰减完成: {decay_result}")

        logger.info("开始过期检测...")
        expired = self.freshness_mgr.check_expired()
        logger.info(f"检测到 {len(expired)} 条过期数据")

        if expired:
            logger.info("开始过期处理...")
            process_result = self.freshness_mgr.process_expired()
            logger.info(f"过期处理完成: {process_result}")

    def run_data_acquisition_cycle(self):
        """运行数据获取周期"""
        logger.info("开始数据获取...")
        stats = self.data_engine.run_monitor_cycle()
        logger.info(f"数据获取完成: {stats}")
        return stats

    def query(self, question: str, **kwargs):
        """查询"""
        return self.query_pipeline.query(question, **kwargs)

    def add_source(self, content: str, source_type: str, **kwargs):
        """添加原文"""
        return self.source_mgr.add_source(content, source_type, **kwargs)

    def search(self, query: str, **kwargs):
        """搜索"""
        return self.source_mgr.search(query, **kwargs)


def main():
    parser = argparse.ArgumentParser(description='BCMS - Business Consulting Memory System')
    parser.add_argument('command', choices=['stats', 'query', 'add', 'search', 'freshness', 'acquire', 'serve'],
                        help='命令')
    parser.add_argument('--db', default='bcms.db', help='数据库路径')
    parser.add_argument('--query', help='查询内容')
    parser.add_argument('--content', help='原文内容')
    parser.add_argument('--type', default='article', choices=['article', 'video', 'audio', 'image', 'doc', 'data_report'],
                        help='内容类型')
    parser.add_argument('--title', help='标题')
    parser.add_argument('--url', help='来源URL')
    parser.add_argument('--author', help='作者')

    args = parser.parse_args()

    bcms = BCMS(args.db)

    if args.command == 'stats':
        import json
        print(json.dumps(bcms.stats(), indent=2, ensure_ascii=False))

    elif args.command == 'query':
        if not args.query:
            print("错误: --query 是必填参数")
            sys.exit(1)
        result = bcms.query(args.query)
        print(f"\n置信度: {result.confidence}")
        print(f"\n答案:\n{result.answer}")
        print(f"\n溯源 ({len(result.sources)}条):")
        for s in result.sources:
            print(f"  - {s.get('title', '无标题')} ({s.get('source_type', 'unknown')})")
        if result.hallucination_flags:
            print("\n⚠️ 风险提示:")
            for flag in result.hallucination_flags:
                print(f"  - {flag}")

    elif args.command == 'add':
        if not args.content:
            print("错误: --content 是必填参数")
            sys.exit(1)
        source = bcms.add_source(
            args.content,
            args.type,
            title=args.title,
            source_url=args.url,
            author=args.author
        )
        print(f"已添加原文: {source.id}")

    elif args.command == 'search':
        if not args.query:
            print("错误: --query 是必填参数")
            sys.exit(1)
        results = bcms.search(args.query)
        print(f"找到 {len(results)} 条结果:")
        for r in results:
            print(f"  - [{r.source_type}] {r.title or '无标题'} (freshness: {r.freshness_score:.2f})")

    elif args.command == 'freshness':
        bcms.run_freshness_cycle()

    elif args.command == 'acquire':
        bcms.run_data_acquisition_cycle()

    else:
        print(f"未知命令: {args.command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
