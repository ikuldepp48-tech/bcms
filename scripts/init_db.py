#!/usr/bin/env python3
"""
BCMS 数据库初始化脚本
测试 Schema.sql 是否能正确创建所有表
"""

import sqlite3
import os
import sys
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "bcms.db"
SCHEMA_PATH = Path(__file__).parent.parent / "schema.sql"


def init_database():
    # 创建data目录
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    
    # 删除旧数据库（如有）
    if DB_PATH.exists():
        DB_PATH.unlink()
        print(f"[CLEAN] 已删除旧数据库: {DB_PATH}")
    
    # 读取schema
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    
    # 执行schema
    conn = sqlite3.connect(str(DB_PATH))
    conn.executescript(schema_sql)
    conn.close()
    
    print(f"[INIT] 数据库创建成功: {DB_PATH}")
    
    # 验证表
    conn = sqlite3.connect(str(DB_PATH))
    cursor = conn.cursor()
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
    """)
    tables = [row[0] for row in cursor.fetchall()]
    conn.close()
    
    print(f"[VERIFY] 共创建 {len(tables)} 个表:")
    for t in tables:
        print(f"  - {t}")
    
    return tables


if __name__ == "__main__":
    try:
        tables = init_database()
        
        # 验证核心表（表名以schema为准）
        required_tables = [
            "source_layer",
            "temporal_pattern",
            "historical_experience",
            "principle",
            "knowledge_unit",
            "data_source_config",
            "auto_fetch_log",
            "query_audit",
            "concept_node",
            "concept_edge",
            "source_fts",          # FTS虚拟表
        ]
        
        missing = [t for t in required_tables if t not in tables]
        if missing:
            print(f"\n[ERROR] 缺少必要表: {missing}")
            sys.exit(1)
        
        print(f"\n[OK] Phase 1 数据库初始化测试通过")
        
    except Exception as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)
