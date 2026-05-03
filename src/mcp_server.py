#!/usr/bin/env python3
"""
BCMS MCP Server
提供Model Context Protocol接口供Hermes调用
"""

import json
import sys
from pathlib import Path

# 添加src到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.source_manager import SourceManager
from src.query_pipeline import QueryPipeline
from src.knowledge_unit import KnowledgeUnitManager


class BCMCMcpServer:
    """BCMS MCP工具接口"""
    
    def __init__(self, db_path: str = None):
        self.db_path = db_path or "data/bcms.db"
        self.source_mgr = SourceManager(self.db_path)
        self.query_pipe = QueryPipeline(self.db_path)
        self.ku_mgr = KnowledgeUnitManager(self.db_path)
    
    def handle_request(self, method: str, params: dict = None) -> dict:
        """处理MCP请求"""
        params = params or {}
        
        handlers = {
            "ingest_source": self._ingest_source,
            "query_knowledge": self._query_knowledge,
            "get_source": self._get_source,
            "extract_knowledge": self._extract_knowledge,
            "get_stats": self._get_stats,
        }
        
        if method not in handlers:
            return {"error": f"Unknown method: {method}"}
        
        try:
            return {"result": handlers[method](params)}
        except Exception as e:
            return {"error": str(e)}
    
    def _ingest_source(self, params: dict) -> dict:
        """ingest_source(content, source_type, title) -> source_id"""
        result = self.source_mgr.add_source(
            content=params["content"],
            source_type=params["source_type"],
            title=params.get("title", ""),
            source_url=params.get("source_url"),
        )
        return {"source_id": result["id"]}
    
    def _query_knowledge(self, params: dict) -> dict:
        """query_knowledge(query, top_k) -> results"""
        results = self.query_pipe.query(
            query_text=params["query"],
            top_k=params.get("top_k", 5),
        )
        return {"results": results}
    
    def _get_source(self, params: dict) -> dict:
        """get_source(source_id) -> source_data"""
        source = self.source_mgr.get_source(params["source_id"])
        return source or {"error": "Not found"}
    
    def _extract_knowledge(self, params: dict) -> dict:
        """extract_knowledge(source_id, knowledge_type, content) -> ku_id"""
        result = self.ku_mgr.create_knowledge_unit(
            source_id=params["source_id"],
            knowledge_type=params["knowledge_type"],
            content=params["content"],
        )
        return {"ku_id": result["id"]}
    
    def _get_stats(self, params: dict) -> dict:
        """get_stats() -> statistics"""
        stats = self.source_mgr.get_stats()
        ku_count = self.ku_mgr.get_count()
        stats["knowledge_units"] = ku_count
        return stats


def main():
    """MCP Server入口 - 读取stdin JSON请求"""
    try:
        request = json.loads(sys.stdin.read())
        method = request.get("method")
        params = request.get("params", {})
        
        server = BCMCMcpServer()
        response = server.handle_request(method, params)
        
        print(json.dumps(response))
    except Exception as e:
        print(json.dumps({"error": str(e)}))


if __name__ == "__main__":
    main()
