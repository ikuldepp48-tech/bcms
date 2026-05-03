#!/usr/bin/env python3
"""
BCMS Phase 1 验收测试
测试所有核心模块的基本功能
"""

import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.source_manager import SourceManager, Source
from src.knowledge_unit import KnowledgeUnitManager
from src.query_pipeline import QueryPipeline
from src.freshness_manager import FreshnessManager


DB_PATH = Path(__file__).parent.parent / "data" / "bcms.db"


def test_source_manager():
    """测试SourceManager: 存入原文并验证"""
    print("\n[Test] SourceManager")
    
    mgr = SourceManager(str(DB_PATH))
    
    # 存入一条测试原文（用时间戳保证唯一）
    import time
    unique_content = f"这是测试内容，一字不漏。2024年中国新能源汽车销量突破1000万辆。时间戳: {time.time()}"
    result = mgr.add_source(
        content=unique_content,
        source_type="article",
        title="新能源汽车市场报告",
        source_url="https://example.com/ev-report",
        author="测试作者"
    )
    
    assert result is not None and result.id is not None, "add_source应返回Source对象"
    source_id = result.id
    assert isinstance(source_id, str), "source_id应为字符串"
    assert len(source_id) > 0, "source_id不应为空"
    print(f"  [OK] 存入原文: {source_id}")
    
    # 读取验证
    source = mgr.get_source(source_id)
    assert source is not None, "get_source应返回数据"
    assert isinstance(source, Source), "get_source应返回Source对象"
    assert "这是测试内容" in source.content, "内容应完全一致"
    print(f"  [OK] 读取验证: content_hash={source.content_hash[:16]}...")
    
    # 统计
    stats = mgr.get_stats()
    assert stats["total"] >= 1, f"应有至少1条原文, 实际: {stats['total']}"
    print(f"  [OK] 统计: total={stats['total']}")
    
    return source_id


def test_knowledge_unit(source_id):
    """测试KnowledgeUnit: 从原文提取知识单元"""
    print("\n[Test] KnowledgeUnitManager")
    
    ku_mgr = KnowledgeUnitManager(str(DB_PATH))
    
    result = ku_mgr.create_ku(
        source_id=source_id,
        extraction="2024年中国新能源汽车销量突破1000万辆",
        tags=["新能源汽车", "市场数据"],
        industries=["汽车"]
    )
    
    assert result is not None and result.id is not None, "create_ku应返回KnowledgeUnit对象"
    ku_id = result.id
    assert isinstance(ku_id, str), "ku_id应为字符串"
    print(f"  [OK] 创建知识单元: {ku_id}")
    
    count = ku_mgr.count()
    assert count >= 1, f"应有至少1个知识单元, 实际: {count}"
    print(f"  [OK] 统计: total={count}")
    
    return ku_id


def test_query_pipeline(source_id):
    """测试QueryPipeline: 语义检索"""
    print("\n[Test] QueryPipeline")
    
    pipe = QueryPipeline(str(DB_PATH))
    
    # 测试查询
    result = pipe.query("新能源汽车销量")
    assert hasattr(result, 'answer'), "query应返回QueryResult对象"
    assert hasattr(result, 'confidence'), "QueryResult应有confidence属性"
    print(f"  [OK] 语义检索: confidence={result.confidence}")
    
    return True


def test_freshness_manager():
    """测试FreshnessManager: 新鲜度管理"""
    print("\n[Test] FreshnessManager")
    
    fm = FreshnessManager(str(DB_PATH))
    
    # 测试新鲜度报告
    report = fm.get_freshness_report()
    assert "freshness_distribution" in report, "报告应包含新鲜度分布"
    print(f"  [OK] 新鲜度报告: avg_score={report.get('avg_freshness_score', 0)}")
    
    # 测试过期检查
    expiring = fm.check_expiring(days=30)
    assert isinstance(expiring, list), "check_expiring应返回列表"
    print(f"  [OK] 即将过期: {len(expiring)} 条")
    
    expired = fm.check_expired()
    assert isinstance(expired, list), "check_expired应返回列表"
    print(f"  [OK] 已过期: {len(expired)} 条")
    
    return True


def main():
    print("=" * 50)
    print("BCMS Phase 1 验收测试")
    print("=" * 50)
    
    try:
        source_id = test_source_manager()
        test_knowledge_unit(source_id)
        test_query_pipeline(source_id)
        test_freshness_manager()
        
        print("\n" + "=" * 50)
        print("[PASS] Phase 1 验收测试全部通过")
        print("=" * 50)
        return 0
        
    except Exception as e:
        print(f"\n[FAIL] {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
