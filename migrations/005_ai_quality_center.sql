-- Priority 3: MySQL-based AI Quality & Continuous Improvement Center.
-- Additive and non-destructive. No vector database required.
-- Rollback: DROP TABLE IF EXISTS ai_entity_corrections, ai_interpretation_failures, ai_training_examples, ai_accuracy_metrics, ai_model_versions;

CREATE TABLE IF NOT EXISTS ai_interpretation_failures (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    anonymized_session_id VARCHAR(64) NOT NULL,
    language VARCHAR(20) NOT NULL DEFAULT 'en-IN',
    conversation_stage VARCHAR(32) DEFAULT NULL,
    expected_entity_type VARCHAR(64) DEFAULT NULL,
    redacted_transcript TEXT NOT NULL,
    normalized_transcript TEXT DEFAULT NULL,
    candidate_entities_json JSON DEFAULT NULL,
    failure_reason VARCHAR(120) DEFAULT NULL,
    recognition_provider VARCHAR(40) NOT NULL DEFAULT 'browser_web_speech',
    parser_version VARCHAR(32) NOT NULL DEFAULT 'understanding_v1',
    review_status VARCHAR(24) NOT NULL DEFAULT 'pending',
    expires_at DATETIME DEFAULT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_aif_status (review_status, created_at),
    INDEX idx_aif_lang (language, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS ai_entity_corrections (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    failure_id BIGINT NOT NULL,
    entity_name VARCHAR(64) NOT NULL,
    original_value_json JSON DEFAULT NULL,
    corrected_value_json JSON DEFAULT NULL,
    correction_source VARCHAR(32) NOT NULL DEFAULT 'admin_review',
    verified_by VARCHAR(120) DEFAULT NULL,
    verification_status VARCHAR(24) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_aec_failure (failure_id),
    CONSTRAINT fk_aec_failure FOREIGN KEY (failure_id) REFERENCES ai_interpretation_failures(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS ai_training_examples (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    language VARCHAR(20) NOT NULL DEFAULT 'en-IN',
    intent VARCHAR(40) NOT NULL,
    conversation_context_json JSON DEFAULT NULL,
    sanitized_input TEXT NOT NULL,
    expected_output_json JSON NOT NULL,
    approval_status VARCHAR(24) NOT NULL DEFAULT 'pending',
    dataset_version VARCHAR(32) NOT NULL DEFAULT 'v1',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_ate_status (approval_status, dataset_version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS ai_accuracy_metrics (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    metric_date DATE NOT NULL,
    language VARCHAR(20) NOT NULL DEFAULT 'en-IN',
    recognition_provider VARCHAR(40) NOT NULL DEFAULT 'browser_web_speech',
    parser_version VARCHAR(32) NOT NULL DEFAULT 'understanding_v1',
    total_turns INT NOT NULL DEFAULT 0,
    evaluated_turns INT NOT NULL DEFAULT 0,
    verified_correct_extractions INT NOT NULL DEFAULT 0,
    verified_incorrect_extractions INT NOT NULL DEFAULT 0,
    fallback_count INT NOT NULL DEFAULT 0,
    clarification_count INT NOT NULL DEFAULT 0,
    correction_count INT NOT NULL DEFAULT 0,
    latency_p50_ms DECIMAL(8, 2) DEFAULT NULL,
    latency_p95_ms DECIMAL(8, 2) DEFAULT NULL,
    INDEX idx_aam_date (metric_date, language)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS ai_model_versions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    component_name VARCHAR(64) NOT NULL,
    version VARCHAR(32) NOT NULL,
    dataset_version VARCHAR(32) DEFAULT NULL,
    evaluation_results_json JSON DEFAULT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'draft',
    deployed_at DATETIME DEFAULT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_comp_ver (component_name, version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
