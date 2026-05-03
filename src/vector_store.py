"""
Vector Store Interface
向量存储接口 - Qdrant集成

职责：
- 向量嵌入生成
- Qdrant向量库操作
- 语义检索
"""

import sqlite3
import json
import logging
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class VectorResult:
    """向量检索结果"""
    id: str
    score: float
    payload: Dict[str, Any]


class VectorStore:
    """向量存储接口"""

    # 默认配置
    COLLECTION_NAME = "bcms_knowledge"
    DEFAULT_VECTOR_SIZE = 1536  # text-embedding-3-small
    DEFAULT_LIMIT = 10

    def __init__(
        self,
        db_path: str = "bcms.db",
        qdrant_host: str = "localhost",
        qdrant_port: int = 6333
    ):
        self.db_path = db_path
        self.qdrant_host = qdrant_host
        self.qdrant_port = qdrant_port
        self._qdrant_client = None
        self._embedder = None

    def _get_qdrant_client(self):
        """获取Qdrant客户端（延迟初始化）"""
        if self._qdrant_client is None:
            try:
                from qdrant_client import QdrantClient
                self._qdrant_client = QdrantClient(
                    host=self.qdrant_host,
                    port=self.qdrant_port
                )
            except ImportError:
                logger.warning("Qdrant客户端未安装，向量功能暂不可用")
                return None
            except Exception as e:
                logger.warning(f"Qdrant连接失败: {e}")
                return None
        return self._qdrant_client

    def _get_embedder(self):
        """获取嵌入模型（延迟初始化）"""
        if self._embedder is None:
            try:
                import openai
                self._embedder = "openai"
            except ImportError:
                logger.warning("OpenAI未安装，将使用简单文本匹配")
                self._embedder = "simple"
        return self._embedder

    def _embed_text(self, text: str) -> List[float]:
        """
        生成文本嵌入向量

        实际使用时调用OpenAI或其他嵌入API
        """
        embedder = self._get_embedder()

        if embedder == "openai":
            try:
                import openai
                response = openai.Embedding.create(
                    model="text-embedding-3-small",
                    input=text
                )
                return response['data'][0]['embedding']
            except Exception as e:
                logger.error(f"OpenAI嵌入失败: {e}")
                return self._simple_embed(text)

        else:
            return self._simple_embed(text)

    def _simple_embed(self, text: str) -> List[float]:
        """
        简单的文本嵌入实现

        基于词频的伪嵌入，用于无外部API时的降级
        """
        # 简单实现：使用词袋模型的哈希作为伪向量
        # 这不是真正的语义嵌入，仅用于测试
        words = text.lower().split()
        vector = [0.0] * 128  # 小维度伪向量

        for i, word in enumerate(words[:128]):
            hash_val = hash(word) % 1000
            vector[i % 128] = hash_val / 1000.0

        # 归一化
        norm = sum(v * v for v in vector) ** 0.5
        if norm > 0:
            vector = [v / norm for v in vector]

        return vector

    def init_collection(self, force: bool = False) -> bool:
        """
        初始化向量集合

        Returns:
            是否成功
        """
        client = self._get_qdrant_client()
        if client is None:
            logger.warning("Qdrant不可用，跳过集合初始化")
            return False

        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, VectorParams

            # 检查集合是否存在
            collections = client.get_collections().collections
            collection_names = [c.name for c in collections]

            if self.COLLECTION_NAME in collection_names and not force:
                logger.info(f"集合 {self.COLLECTION_NAME} 已存在")
                return True

            # 创建集合
            client.create_collection(
                collection_name=self.COLLECTION_NAME,
                vectors_config=VectorParams(
                    size=self.DEFAULT_VECTOR_SIZE,
                    distance=Distance.COSINE
                )
            )

            logger.info(f"集合 {self.COLLECTION_NAME} 创建成功")
            return True

        except Exception as e:
            logger.error(f"集合初始化失败: {e}")
            return False

    def upsert(
        self,
        id: str,
        text: str,
        payload: Dict[str, Any]
    ) -> bool:
        """
        添加或更新向量

        Args:
            id: 唯一ID
            text: 文本内容
            payload: 额外数据

        Returns:
            是否成功
        """
        client = self._get_qdrant_client()
        if client is None:
            return False

        try:
            from qdrant_client.models import PointStruct

            vector = self._embed_text(text)

            client.upsert(
                collection_name=self.COLLECTION_NAME,
                points=[
                    PointStruct(
                        id=id,
                        vector=vector,
                        payload={
                            **payload,
                            'text': text[:1000]  # 截断存储
                        }
                    )
                ]
            )

            return True

        except Exception as e:
            logger.error(f"向量添加失败: {e}")
            return False

    def search(
        self,
        query: str,
        limit: int = DEFAULT_LIMIT,
        score_threshold: float = 0.0,
        filter_conditions: Optional[Dict] = None,
        industry: Optional[str] = None,
        freshness_min: float = 0.0
    ) -> List[VectorResult]:
        """
        语义检索

        Args:
            query: 查询文本
            limit: 返回数量
            score_threshold: 最低分数阈值
            filter_conditions: 过滤条件
            industry: 行业过滤
            freshness_min: 最低新鲜度分数

        Returns:
            检索结果列表
        """
        client = self._get_qdrant_client()
        if client is None:
            return []

        try:
            from qdrant_client.models import Filter, FieldCondition, Range, MatchText

            query_vector = self._embed_text(query)

            # 构建过滤条件
            filter_obj = None
            if industry or freshness_min > 0:
                conditions = []

                if industry:
                    conditions.append(
                        FieldCondition(
                            key="industry",
                            match=MatchText(text=industry)
                        )
                    )

                if freshness_min > 0:
                    conditions.append(
                        FieldCondition(
                            key="freshness_score",
                            range=Range(gte=freshness_min)
                        )
                    )

                if conditions:
                    filter_obj = Filter(must=conditions)

            # 搜索
            results = client.search(
                collection_name=self.COLLECTION_NAME,
                query_vector=query_vector,
                query_filter=filter_obj,
                limit=limit,
                score_threshold=score_threshold
            )

            return [
                VectorResult(
                    id=r.id,
                    score=r.score,
                    payload=r.payload
                )
                for r in results
            ]

        except Exception as e:
            logger.error(f"向量检索失败: {e}")
            return []

    def delete(self, id: str) -> bool:
        """删除向量"""
        client = self._get_qdrant_client()
        if client is None:
            return False

        try:
            client.delete(
                collection_name=self.COLLECTION_NAME,
                points_selector=[id]
            )
            return True

        except Exception as e:
            logger.error(f"向量删除失败: {e}")
            return False

    def count(self) -> int:
        """统计向量数量"""
        client = self._get_qdrant_client()
        if client is None:
            return 0

        try:
            info = client.get_collection(self.COLLECTION_NAME)
            return info.vectors_count

        except Exception as e:
            logger.error(f"向量统计失败: {e}")
            return 0

    def health_check(self) -> Dict[str, Any]:
        """健康检查"""
        status = {
            'qdrant': False,
            'embedder': None,
            'collection_exists': False,
            'vector_count': 0
        }

        # 检查Qdrant
        client = self._get_qdrant_client()
        if client:
            try:
                client.get_collections()
                status['qdrant'] = True

                collections = client.get_collections().collections
                status['collection_exists'] = self.COLLECTION_NAME in [
                    c.name for c in collections
                ]

                if status['collection_exists']:
                    status['vector_count'] = self.count()

            except Exception as e:
                logger.warning(f"Qdrant健康检查失败: {e}")

        # 检查嵌入模型
        embedder = self._get_embedder()
        status['embedder'] = embedder

        return status


if __name__ == "__main__":
    store = VectorStore()

    print("健康检查:")
    print(store.health_check())

    print("\n初始化集合:")
    print(store.init_collection())

    print("\n添加测试向量:")
    print(store.upsert(
        id="test_001",
        text="这是测试文本内容",
        payload={"industry": "测试", "source_id": "test"}
    ))

    print("\n语义检索:")
    results = store.search("测试文本", limit=5)
    for r in results:
        print(f"  - ID: {r.id}, Score: {r.score:.4f}")
