"""
Query Pipeline
查询管道 - 多路召回 + 置信度评估 + 原文溯源

职责：
- 解析查询意图
- 多路召回（语义 + 关键词 + 时序）
- 置信度评估
- 原文溯源
- 输出结构化答案
"""

import sqlite3
import json
import hashlib
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass

from .source_manager import SourceManager, Source
from .knowledge_unit import KnowledgeUnitManager, KnowledgeUnit

logger = logging.getLogger(__name__)


@dataclass
class QueryResult:
    """查询结果"""
    answer: str
    confidence: str  # HIGH/MEDIUM/LOW/ZERO
    sources: List[Dict[str, Any]]  # 溯源信息
    reasoning_chain: List[str]  # 推理链路
    knowledge_units_used: List[str]  # 使用的知识单元ID
    hallucination_flags: List[str]  # 幻觉风险提示
    needs_more_data: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            'answer': self.answer,
            'confidence': self.confidence,
            'sources': self.sources,
            'reasoning_chain': self.reasoning_chain,
            'knowledge_units_used': self.knowledge_units_used,
            'hallucination_flags': self.hallucination_flags,
            'needs_more_data': self.needs_more_data
        }


class QueryPipeline:
    """查询管道"""

    # 置信度阈值
    CONFIDENCE_THRESHOLDS = {
        'HIGH': (3, 0.5),   # >=3个独立来源 且 平均freshness_score >= 0.5
        'MEDIUM': (1, 0.3), # >=1个来源 且 freshness >= 0.3
        'LOW': (0, 0.0),    # 有来源但freshness较低
        'ZERO': (0, 0.0)    # 无来源
    }

    def __init__(self, db_path: str = "bcms.db"):
        self.db_path = db_path
        self.source_mgr = SourceManager(db_path)
        self.ku_mgr = KnowledgeUnitManager(db_path)
        self._query_history: List[Dict] = []

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def query(
        self,
        question: str,
        intent_hint: Optional[str] = None,
        time_horizon: str = "any",  # recent/medium/long/any
        require_fresh: bool = False
    ) -> QueryResult:
        """
        执行查询

        Args:
            question: 用户问题
            intent_hint: 意图提示（diagnosis/strategy/industry/case）
            time_horizon: 时间偏好
            require_fresh: 是否强制要求新鲜数据

        Returns:
            QueryResult
        """
        # Step 1: 解析查询
        intent = intent_hint or self._detect_intent(question)
        keywords = self._extract_keywords(question)

        # Step 2: 多路召回
        ku_results, source_results = self._multi_way_recall(
            question, keywords, intent, time_horizon, require_fresh
        )

        # Step 3: 如果没有结果
        if not ku_results and not source_results:
            return QueryResult(
                answer="知识库中没有相关信息，无法回答这个问题。",
                confidence="ZERO",
                sources=[],
                reasoning_chain=["未在知识库中找到相关知识"],
                knowledge_units_used=[],
                hallucination_flags=["信息来源为空"],
                needs_more_data=True
            )

        # Step 4: 置信度评估
        confidence, confidence_details = self._assess_confidence(
            ku_results, source_results
        )

        # Step 5: 构建答案和溯源
        answer, reasoning_chain, hallucination_flags = self._build_answer(
            question, ku_results, source_results, intent
        )

        # Step 6: 更新引用计数
        for ku in ku_results:
            self.ku_mgr.increment_citation(ku.id)

        # Step 7: 审计日志
        self._log_query(
            question, ku_results, source_results, confidence
        )

        return QueryResult(
            answer=answer,
            confidence=confidence,
            sources=self._build_source_citations(source_results),
            reasoning_chain=reasoning_chain,
            knowledge_units_used=[ku.id for ku in ku_results],
            hallucination_flags=hallucination_flags,
            needs_more_data=(confidence in ['LOW', 'ZERO'])
        )

    def _detect_intent(self, question: str) -> str:
        """检测查询意图"""
        question_lower = question.lower()

        if any(w in question_lower for w in ['诊断', '问题', '分析', '原因']):
            return 'diagnosis'
        elif any(w in question_lower for w in ['战略', '方向', '规划', '是否']):
            return 'strategy'
        elif any(w in question_lower for w in ['行业', '市场', '赛道', '趋势']):
            return 'industry'
        elif any(w in question_lower for w in ['案例', '成功', '失败', '学习']):
            return 'case'
        elif any(w in question_lower for w in ['投资', '融资', '估值']):
            return 'investment'
        else:
            return 'general'

    def _extract_keywords(self, question: str) -> List[str]:
        """提取关键词"""
        # 简单实现：分词 + 停用词过滤
        stopwords = {'的', '了', '是', '在', '和', '与', '或', '如何', '怎么', '什么', '吗', '呢'}
        words = [w for w in question.split() if w not in stopwords and len(w) > 1]
        return words[:10]  # 最多10个关键词

    def _multi_way_recall(
        self,
        question: str,
        keywords: List[str],
        intent: str,
        time_horizon: str,
        require_fresh: bool
    ) -> Tuple[List[KnowledgeUnit], List[Source]]:
        """
        多路召回

        Returns:
            (知识单元列表, 原文列表)
        """
        ku_results = []
        source_results = []

        # 召回通道1: 知识单元搜索
        ku_results = self.ku_mgr.search(
            query=question,
            tags=None,
            industries=None,
            frameworks=None,
            limit=20
        )

        # 如果关键词搜索结果不够，用关键词再搜
        if len(ku_results) < 5 and keywords:
            for kw in keywords:
                more_ku = self.ku_mgr.search(query=kw, limit=10)
                for ku in more_ku:
                    if ku not in ku_results:
                        ku_results.append(ku)

        # 召回通道2: 原文搜索
        for kw in keywords:
            sources = self.source_mgr.search(
                query=kw,
                limit=10,
                include_deprecated=False
            )
            for src in sources:
                if src not in source_results:
                    source_results.append(src)

        # 时间过滤
        if time_horizon == 'recent':
            cutoff = (datetime.now().replace(day=1)).isoformat()  # 本月
            ku_results = [
                ku for ku in ku_results
                if ku.valid_until is None or ku.valid_until > cutoff
            ]

        # 新鲜度过滤
        if require_fresh:
            ku_results = [ku for ku in ku_results if ku.freshness_score > 0.5]
            source_results = [src for src in source_results if src.freshness_score > 0.5]

        # 去重
        seen_ku_ids = set()
        ku_results = [ku for ku in ku_results if ku.id not in seen_ku_ids and not seen_ku_ids.add(ku.id)]

        seen_src_ids = set()
        source_results = [src for src in source_results if src.id not in seen_src_ids and not seen_src_ids.add(src.id)]

        return ku_results[:20], source_results[:10]

    def _assess_confidence(
        self,
        ku_results: List[KnowledgeUnit],
        source_results: List[Source]
    ) -> Tuple[str, Dict[str, Any]]:
        """
        评估置信度

        Returns:
            (置信度等级, 详细信息)
        """
        details = {
            'ku_count': len(ku_results),
            'source_count': len(source_results),
            'avg_freshness': 0.0,
            'issues': []
        }

        if not ku_results and not source_results:
            return 'ZERO', details

        # 计算平均新鲜度
        all_freshness = (
            [ku.freshness_score for ku in ku_results] +
            [src.freshness_score for src in source_results]
        )
        details['avg_freshness'] = sum(all_freshness) / len(all_freshness)

        # 检查问题
        if len(ku_results) < 3:
            details['issues'].append('来源数量较少')

        if details['avg_freshness'] < 0.3:
            details['issues'].append('数据较旧')

        if len(ku_results) == 0:
            details['issues'].append('无知识单元支撑')

        # 判断置信度
        source_count = len(set(ku.source_id for ku in ku_results) | {src.id for src in source_results})

        if source_count >= 3 and details['avg_freshness'] >= 0.5:
            return 'HIGH', details
        elif source_count >= 1 and details['avg_freshness'] >= 0.3:
            return 'MEDIUM', details
        elif source_count >= 1:
            return 'LOW', details
        else:
            return 'ZERO', details

    def _build_answer(
        self,
        question: str,
        ku_results: List[KnowledgeUnit],
        source_results: List[Source],
        intent: str
    ) -> Tuple[str, List[str], List[str]]:
        """构建答案"""
        reasoning_chain = []
        hallucination_flags = []

        # 收集知识点
        points = []
        for ku in ku_results:
            points.append(ku.extraction)

        # 构建推理链路
        reasoning_chain.append(f"识别意图：{intent}")
        reasoning_chain.append(f"召回知识单元：{len(ku_results)}个")
        reasoning_chain.append(f"召回原文：{len(source_results)}条")

        # 如果有原文，构建引用
        if source_results:
            reasoning_chain.append("关联原文证据")

        # 生成答案（这里需要LLM，但保证原文溯源）
        answer_parts = []
        answer_parts.append(f"基于知识库中的{len(ku_results)}条相关知识，回答如下：\n")

        for i, point in enumerate(points[:5], 1):
            answer_parts.append(f"{i}. {point}")

        # 添加风险提示
        if len(ku_results) < 3:
            hallucination_flags.append("信息来源数量较少，建议核实")

        if any(ku.freshness_score < 0.3 for ku in ku_results):
            hallucination_flags.append("部分数据较旧，请核实最新信息")

        if hallucination_flags:
            answer_parts.append("\n⚠️ 风险提示：")
            for flag in hallucination_flags:
                answer_parts.append(f"- {flag}")

        return '\n'.join(answer_parts), reasoning_chain, hallucination_flags

    def _build_source_citations(self, sources: List[Source]) -> List[Dict[str, Any]]:
        """构建原文引用"""
        citations = []
        for src in sources[:5]:  # 最多5个
            citations.append({
                'id': src.id,
                'title': src.title or '无标题',
                'source_type': src.source_type,
                'source_url': src.source_url,
                'published_at': src.published_at,
                'freshness_score': src.freshness_score,
                'freshness_tier': src.freshness_tier
            })
        return citations

    def _log_query(
        self,
        question: str,
        ku_results: List[KnowledgeUnit],
        sources: List[Source],
        confidence: str
    ):
        """记录查询审计日志"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO query_audit (
                id, query_text, timestamp, knowledge_units_used,
                sources_used, confidence, hallucination_flags, response_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(datetime.now().timestamp()),
            question,
            datetime.now().isoformat(),
            json.dumps([ku.id for ku in ku_results]),
            json.dumps([src.id for src in sources]),
            confidence,
            json.dumps([]),
            hashlib.md5(question.encode()).hexdigest()
        ))

        conn.commit()
        conn.close()

        self._query_history.append({
            'question': question,
            'confidence': confidence,
            'timestamp': datetime.now().isoformat()
        })


if __name__ == "__main__":
    pipeline = QueryPipeline("bcms_test.db")

    # 测试查询
    result = pipeline.query("商业模式画布是什么？")
    print(f"置信度: {result.confidence}")
    print(f"答案:\n{result.answer}")
    print(f"溯源: {len(result.sources)}条")
