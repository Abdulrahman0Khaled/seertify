-- OPTIONAL, REVIEW ONLY: apply once by a schema migration operator.
-- Existing job_app keeps only its current DML privileges.
-- Stop on error; do not use a client option that continues after DDL failures.
CREATE TABLE hermes_jobs.public_search_runs (
    run_id CHAR(64) CHARACTER SET ascii PRIMARY KEY,
    source_revision CHAR(64) CHARACTER SET ascii NOT NULL,
    state VARCHAR(16) NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT chk_search_run_state CHECK (state IN ('building','ready','failed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE hermes_jobs.public_search_documents (
    run_id CHAR(64) CHARACTER SET ascii NOT NULL,
    job_key CHAR(64) CHARACTER SET ascii NOT NULL,
    source_hash CHAR(64) CHARACTER SET ascii NOT NULL,
    title VARCHAR(500) NOT NULL,
    company VARCHAR(500) NOT NULL,
    location VARCHAR(500) NOT NULL,
    description MEDIUMTEXT NOT NULL,
    canonical_url VARCHAR(2048) NOT NULL,
    PRIMARY KEY (run_id, job_key),
    INDEX idx_public_search_job (job_key),
    CONSTRAINT fk_public_search_run FOREIGN KEY (run_id)
        REFERENCES hermes_jobs.public_search_runs(run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
