-- REVIEW ONLY: run once by an authorized migration operator.
-- JOB_APP runtime needs no new system privilege.
-- Requires ALTER USER and ability to create objects in JOB_APP's schema.
-- Confirm default tablespace DATA with the read-only readiness report.
-- DDL commits independently; stop at the first error and inspect partial state.
WHENEVER SQLERROR EXIT SQL.SQLCODE;

ALTER USER JOB_APP QUOTA 256M ON DATA;

CREATE TABLE JOB_APP.H_JOB_CHUNKS (
    CHUNK_ID VARCHAR2(64 CHAR) PRIMARY KEY,
    JOB_KEY VARCHAR2(64 CHAR) NOT NULL,
    SOURCE_HASH VARCHAR2(64 CHAR) NOT NULL,
    CHUNK_NUMBER NUMBER(5) NOT NULL,
    BODY CLOB NOT NULL,
    EMBEDDING VECTOR(384, FLOAT32) NOT NULL,
    MODEL_ID VARCHAR2(160 CHAR) NOT NULL,
    MODEL_REVISION VARCHAR2(64 CHAR) NOT NULL,
    CREATED_AT TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
    CONSTRAINT H_CHUNK_NUMBER CHECK (CHUNK_NUMBER >= 1),
    CONSTRAINT H_CHUNK_VERSION UNIQUE
        (JOB_KEY, SOURCE_HASH, CHUNK_NUMBER, MODEL_ID, MODEL_REVISION)
);

CREATE INDEX JOB_APP.H_CHUNKS_JOB ON JOB_APP.H_JOB_CHUNKS (JOB_KEY);

-- No ANN/vector index, external model call, credential, or network ACL is created.
-- Exact distance search is sufficient for the bounded pilot.
