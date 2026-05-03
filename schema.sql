-- BCMS Database Schema v0.1
-- Business Consulting Memory System

-- ============================================================
-- Layer 1: Source Layer (原文层 - 绝对核心)
-- ============================================================
CREATE TABLE IF NOT EXISTS source_layer (
    id                  TEXT PRIMARY KEY,
    content             TEXT NOT NULL,           -- 原始文本，一字不漏
    content_hash        TEXT NOT NULL,           -- SHA256，完整性校验
    source_type         TEXT NOT NULL,           -- video/article/audio/image/doc/data_report
    source_url          TEXT,
    title               TEXT,
    author              TEXT,
    published_at        DATETIME,                -- 内容原始发布时间
    ingested_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    
    -- 新鲜度系统
    freshness_tier      TEXT DEFAULT 'WARM',    -- HOT(3-6月)/WARM(1-2年)/COLD(5年+)/HISTORICAL(永不过期)
    valid_from          DATETIME,               -- 何时开始有效
    valid_until         DATETIME,               -- 何时过期，NULL=永不过期
    freshness_score     REAL DEFAULT 1.0,       -- 0.0-1.0，动态衰减
    deprecated          INTEGER DEFAULT 0,      -- 0=正常，1=已废弃
    deprecation_note    TEXT,                   -- 废弃说明
    
    -- 版本链（原文不可修改）
    version             INTEGER DEFAULT 1,
    parent_id           TEXT,                   -- 上一个版本ID
    is_latest           INTEGER DEFAULT 1,      -- 是否最新版本
    
    metadata            TEXT                    -- JSON扩展字段
);

CREATE INDEX IF NOT EXISTS idx_source_type ON source_layer(source_type);
CREATE INDEX IF NOT EXISTS idx_freshness ON source_layer(freshness_tier, valid_until);
CREATE INDEX IF NOT EXISTS idx_valid_period ON source_layer(valid_from, valid_until);
CREATE INDEX IF NOT EXISTS idx_ingested_at ON source_layer(ingested_at);
CREATE INDEX IF NOT EXISTS idx_deprecated ON source_layer(deprecated);

-- FTS5虚拟表：全文检索
CREATE VIRTUAL TABLE IF NOT EXISTS source_fts USING fts5(
    title,
    content,
    content=source_layer,
    content_rowid=rowid
);

-- FTS5触发器：保持同步
CREATE TRIGGER IF NOT EXISTS source_ai AFTER INSERT ON source_layer BEGIN
    INSERT INTO source_fts(rowid, title, content) VALUES (new.rowid, new.title, new.content);
END;

CREATE TRIGGER IF NOT EXISTS source_ad AFTER DELETE ON source_layer BEGIN
    INSERT INTO source_fts(source_fts, rowid, title, content) VALUES('delete', old.rowid, old.title, old.content);
END;

CREATE TRIGGER IF NOT EXISTS source_au AFTER UPDATE ON source_layer BEGIN
    INSERT INTO source_fts(source_fts, rowid, title, content) VALUES('delete', old.rowid, old.title, old.content);
    INSERT INTO source_fts(rowid, title, content) VALUES (new.rowid, new.title, new.content);
END;

-- ============================================================
-- Layer 2: Temporal Pattern (时序模式)
-- ============================================================
CREATE TABLE IF NOT EXISTS temporal_pattern (
    id                  TEXT PRIMARY KEY,
    pattern_name        TEXT NOT NULL,
    pattern_type        TEXT,                   -- trend/cycle/shift/crisis/recovery/structural
    entities            TEXT,                   -- JSON: ["瑞幸咖啡","新能源汽车"]
    time_range          TEXT,                   -- JSON: {"from": "2018", "to": "2023"}
    description         TEXT,                   -- 模式描述
    trajectory          TEXT,                   -- JSON: [[timestamp, value], ...]
    inflection_points   TEXT,                   -- JSON: [{"time": "2020-01", "event": "..."}]
    source_ids          TEXT,                   -- JSON: [source_id, ...]
    confidence          REAL DEFAULT 0.5,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pattern_type ON temporal_pattern(pattern_type);
CREATE INDEX IF NOT EXISTS idx_pattern_entities ON temporal_pattern(entities);

-- ============================================================
-- Layer 3: Historical Experience (历史经验)
-- ============================================================
CREATE TABLE IF NOT EXISTS historical_experience (
    id                  TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    summary             TEXT,
    data_point_ids      TEXT,                   -- JSON: [source_id, ...]
    pattern_id          TEXT,
    principle_ids       TEXT,                    -- JSON: [principle_id, ...]
    what_happened       TEXT,
    why_happened        TEXT,
    lessons_learned     TEXT,
    applicable_when     TEXT,
    caveats             TEXT,
    confidence          REAL DEFAULT 0.5,
    times_applied       INTEGER DEFAULT 0,
    last_used_at        DATETIME,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (pattern_id) REFERENCES temporal_pattern(id)
);

CREATE INDEX IF NOT EXISTS idx_exp_pattern ON historical_experience(pattern_id);
CREATE INDEX IF NOT EXISTS idx_exp_times_used ON historical_experience(times_applied);

-- ============================================================
-- Layer 4: Principle (方法论)
-- ============================================================
CREATE TABLE IF NOT EXISTS principle (
    id                  TEXT PRIMARY KEY,
    principle_name      TEXT NOT NULL,
    category            TEXT,                   -- framework/method/heuristic/law
    abstraction_level   TEXT,                   -- high/medium/low
    statement           TEXT,
    evidence            TEXT,                   -- JSON: [source_id, ...]
    experiences         TEXT,                   -- JSON: [experience_id, ...]
    applicable_domains  TEXT,                   -- JSON: ["消费品牌","连锁餐饮"]
    applicability_conditions TEXT,
    opposing_principles TEXT,                   -- JSON: [principle_id, ...]
    caveats             TEXT,
    confidence          REAL DEFAULT 0.5,
    times_applied       INTEGER DEFAULT 0,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_principle_category ON principle(category);
CREATE INDEX IF NOT EXISTS idx_principle_domains ON principle(applicable_domains);

-- ============================================================
-- Knowledge Unit (知识单元 - 中间层)
-- ============================================================
CREATE TABLE IF NOT EXISTS knowledge_unit (
    id                  TEXT PRIMARY KEY,
    source_id           TEXT NOT NULL,
    extraction          TEXT NOT NULL,
    tags                TEXT,                   -- JSON: ["行业数据","市场规模"]
    frameworks          TEXT,                    -- JSON: ["波特五力","SWOT"]
    industries          TEXT,                    -- JSON: ["餐饮","新能源"]
    use_cases           TEXT,                    -- JSON: ["战略制定","投资评估"]
    temporal_pattern_id TEXT,
    experience_id       TEXT,
    principle_ids       TEXT,
    freshness_tier      TEXT DEFAULT 'WARM',
    valid_until         DATETIME,
    freshness_score     REAL DEFAULT 1.0,
    citation_count      INTEGER DEFAULT 0,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (source_id) REFERENCES source_layer(id),
    FOREIGN KEY (temporal_pattern_id) REFERENCES temporal_pattern(id),
    FOREIGN KEY (experience_id) REFERENCES historical_experience(id)
);

CREATE INDEX IF NOT EXISTS idx_ku_source ON knowledge_unit(source_id);
CREATE INDEX IF NOT EXISTS idx_ku_tags ON knowledge_unit(tags);
CREATE INDEX IF NOT EXISTS idx_ku_freshness ON knowledge_unit(freshness_tier, valid_until);
CREATE INDEX IF NOT EXISTS idx_ku_citation ON knowledge_unit(citation_count);

-- ============================================================
-- Data Source Config (数据源监控配置)
-- ============================================================
CREATE TABLE IF NOT EXISTS data_source_config (
    id                  TEXT PRIMARY KEY,
    industry            TEXT NOT NULL,
    source_name         TEXT NOT NULL,
    source_url          TEXT,
    source_type         TEXT,                   -- api/crawler/subscription
    freshness_tier      TEXT,
    monitor_enabled     INTEGER DEFAULT 1,
    check_frequency     TEXT DEFAULT 'daily',
    keywords            TEXT,                    -- JSON: ["关键词"]
    last_checked_at    DATETIME,
    last_success_at     DATETIME,
    last_failure_at    DATETIME,
    failure_count       INTEGER DEFAULT 0,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dsc_industry ON data_source_config(industry);
CREATE INDEX IF NOT EXISTS idx_dsc_enabled ON data_source_config(monitor_enabled);

-- ============================================================
-- Auto Fetch Log (自动获取日志)
-- ============================================================
CREATE TABLE IF NOT EXISTS auto_fetch_log (
    id                  TEXT PRIMARY KEY,
    config_id           TEXT,
    fetched_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    items_found         INTEGER DEFAULT 0,
    items_new           INTEGER DEFAULT 0,
    items_updated       INTEGER DEFAULT 0,
    status              TEXT,                   -- success/partial/failed
    error_message       TEXT
);

CREATE INDEX IF NOT EXISTS idx_afl_config ON auto_fetch_log(config_id);
CREATE INDEX IF NOT EXISTS idx_afl_fetched ON auto_fetch_log(fetched_at);

-- ============================================================
-- Query Audit (查询审计 - 用于幻觉追踪)
-- ============================================================
CREATE TABLE IF NOT EXISTS query_audit (
    id                  TEXT PRIMARY KEY,
    query_text          TEXT,
    timestamp           DATETIME DEFAULT CURRENT_TIMESTAMP,
    knowledge_units_used TEXT,                  -- JSON: [ku_id, ...]
    sources_used        TEXT,                    -- JSON: [source_id, ...]
    confidence          TEXT,                   -- HIGH/MEDIUM/LOW/ZERO
    reasoning_chain     TEXT,
    hallucination_flags TEXT,                   -- JSON: ["风险提示"]
    response_hash       TEXT                    -- 用于去重
);

CREATE INDEX IF NOT EXISTS idx_qa_timestamp ON query_audit(timestamp);
CREATE INDEX IF NOT EXISTS idx_qa_confidence ON query_audit(confidence);

-- ============================================================
-- Concept Graph (概念图谱)
-- ============================================================
CREATE TABLE IF NOT EXISTS concept_node (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    description         TEXT,
    node_type           TEXT,                   -- framework/industry/concept/case
    properties          TEXT,                   -- JSON
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS concept_edge (
    id                  TEXT PRIMARY KEY,
    source_id           TEXT NOT NULL,
    target_id           TEXT NOT NULL,
    relation_type       TEXT,                   -- belongs_to/applies_to/similar_to/opposes
    weight              REAL DEFAULT 0.5,
    evidence_id         TEXT,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (source_id) REFERENCES concept_node(id),
    FOREIGN KEY (target_id) REFERENCES concept_node(id)
);

CREATE INDEX IF NOT EXISTS idx_edge_source ON concept_edge(source_id);
CREATE INDEX IF NOT EXISTS idx_edge_target ON concept_edge(target_id);
CREATE INDEX IF NOT EXISTS idx_edge_relation ON concept_edge(relation_type);

-- ============================================================
-- Utility Functions
-- ============================================================

-- 生成UUID
CREATE FUNCTION IF NOT EXISTS gen_uuid() RETURNS TEXT AS $$
    SELECT lower(hex(randomblob(4))) || '-' || lower(hex(randomblob(2))) || '-4' || substr(lower(hex(randomblob(2))),2) || '-' || substr('89ab',abs(random()) % 4 + 1, 1) || substr(lower(hex(randomblob(2))),2) || '-' || lower(hex(randomblob(6)))
$$;

-- 计算内容哈希
CREATE FUNCTION IF NOT EXISTS content_hash(TEXT) RETURNS TEXT AS $$
    SELECT lower(hex(sha512(randomblob(64))))
$$;

-- 更新freshness_score（每日衰减）
CREATE FUNCTION IF NOT EXISTS decay_freshness(freshness_tier TEXT, current_score REAL) RETURNS REAL AS $$
    SELECT CASE 
        WHEN freshness_tier = 'HOT' THEN MAX(0.1, current_score - 0.01)
        WHEN freshness_tier = 'WARM' THEN MAX(0.1, current_score - 0.005)
        ELSE current_score
    END
$$;

-- 插入原文并自动生成ID和哈希
CREATE PROCEDURE IF NOT EXISTS insert_source(
    p_content TEXT,
    p_source_type TEXT,
    p_title TEXT DEFAULT NULL,
    p_source_url TEXT DEFAULT NULL,
    p_author TEXT DEFAULT NULL,
    p_published_at DATETIME DEFAULT NULL,
    p_freshness_tier TEXT DEFAULT 'WARM',
    p_valid_from DATETIME DEFAULT NULL,
    p_valid_until DATETIME DEFAULT NULL
)
AS $$
    INSERT INTO source_layer (id, content, content_hash, source_type, title, source_url, author, published_at, freshness_tier, valid_from, valid_until)
    VALUES (
        gen_uuid(),
        p_content,
        content_hash(p_content),
        p_source_type,
        p_title,
        p_source_url,
        p_author,
        p_published_at,
        p_freshness_tier,
        p_valid_from,
        p_valid_until
    );
$$;
