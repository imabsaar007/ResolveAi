BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE organizations (
    id VARCHAR(36) NOT NULL, 
    slug VARCHAR(64) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (slug)
);

CREATE TABLE customers (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    email VARCHAR(254) NOT NULL, 
    joined_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id), 
    UNIQUE (tenant_id, email), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_customers_tenant_id ON customers (tenant_id);

CREATE TABLE orders (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    customer_id VARCHAR(36) NOT NULL, 
    reference VARCHAR(32) NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    total_minor INTEGER NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (total_minor >= 0), 
    FOREIGN KEY(tenant_id, customer_id) REFERENCES customers (tenant_id, id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id), 
    UNIQUE (tenant_id, id), 
    UNIQUE (tenant_id, reference)
);

CREATE INDEX ix_orders_tenant_created ON orders (tenant_id, created_at);

CREATE TABLE users (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    email VARCHAR(254) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    role VARCHAR(24) NOT NULL, 
    password_hash TEXT NOT NULL, 
    customer_id VARCHAR(36), 
    PRIMARY KEY (id), 
    CHECK ((role = 'customer' AND customer_id IS NOT NULL) OR (role <> 'customer' AND customer_id IS NULL)), 
    CHECK (role IN ('admin','manager','operator','customer','auditor')), 
    FOREIGN KEY(tenant_id, customer_id) REFERENCES customers (tenant_id, id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id), 
    UNIQUE (tenant_id, email), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_users_tenant_id ON users (tenant_id);

CREATE TABLE audit_logs (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    actor_id VARCHAR(36), 
    action VARCHAR(64) NOT NULL, 
    resource_id VARCHAR(36), 
    correlation_id VARCHAR(64), 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id)
);

CREATE INDEX ix_audit_tenant_created ON audit_logs (tenant_id, created_at);

CREATE TABLE order_items (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36) NOT NULL, 
    product VARCHAR(150) NOT NULL, 
    quantity INTEGER NOT NULL, 
    unit_minor INTEGER NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (quantity > 0 AND unit_minor >= 0), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id)
);

CREATE INDEX ix_order_items_tenant_id ON order_items (tenant_id);

CREATE TABLE payments (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36) NOT NULL, 
    method VARCHAR(30) NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    amount_minor INTEGER NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (amount_minor >= 0), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    UNIQUE (tenant_id, order_id)
);

CREATE TABLE refresh_tokens (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    digest VARCHAR(64) NOT NULL, 
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id), 
    UNIQUE (digest)
);

CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens (user_id);

CREATE TABLE shipments (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36) NOT NULL, 
    tracking VARCHAR(64) NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    expected_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    UNIQUE (tenant_id, order_id)
);

CREATE TABLE support_tickets (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    customer_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36), 
    subject VARCHAR(160) NOT NULL, 
    description TEXT NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    priority VARCHAR(12) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (status IN ('open','in_progress','escalated','resolved')), 
    FOREIGN KEY(tenant_id, customer_id) REFERENCES customers (tenant_id, id), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id)
);

CREATE INDEX ix_ticket_tenant_status ON support_tickets (tenant_id, status);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE TABLE conversations (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    title VARCHAR(100) NOT NULL, 
    last_reference VARCHAR(32), 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, user_id) REFERENCES users (tenant_id, id), 
    UNIQUE (tenant_id, user_id, id)
);

CREATE INDEX ix_conversations_owner_updated ON conversations (tenant_id, user_id, updated_at);

CREATE TABLE agent_executions (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    conversation_id VARCHAR(36) NOT NULL, 
    correlation_id VARCHAR(64) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    active_marker INTEGER, 
    cancel_requested BOOLEAN NOT NULL, 
    model VARCHAR(100) NOT NULL, 
    intent VARCHAR(40), 
    order_reference VARCHAR(32), 
    outcome VARCHAR(24), 
    result TEXT, 
    error_code VARCHAR(48), 
    input_tokens INTEGER NOT NULL, 
    output_tokens INTEGER NOT NULL, 
    duration_ms INTEGER, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    started_at TIMESTAMP WITHOUT TIME ZONE, 
    finished_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    CHECK ((status IN ('queued','running') AND active_marker = 1 AND active_marker IS NOT NULL) OR (status IN ('completed','failed','cancelled') AND active_marker IS NULL)), 
    CHECK (status IN ('queued','running','completed','failed','cancelled')), 
    FOREIGN KEY(tenant_id, user_id, conversation_id) REFERENCES conversations (tenant_id, user_id, id), 
    UNIQUE (conversation_id, active_marker), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_agent_executions_owner_created ON agent_executions (tenant_id, user_id, created_at);

CREATE TABLE agent_checkpoints (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    execution_id VARCHAR(36) NOT NULL, 
    sequence INTEGER NOT NULL, 
    node VARCHAR(32) NOT NULL, 
    event_type VARCHAR(20) NOT NULL, 
    payload JSON NOT NULL, 
    snapshot JSON, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, execution_id) REFERENCES agent_executions (tenant_id, id), 
    UNIQUE (execution_id, sequence)
);

CREATE INDEX ix_checkpoints_run_sequence ON agent_checkpoints (execution_id, sequence);

CREATE TABLE messages (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    execution_id VARCHAR(36) NOT NULL, 
    role VARCHAR(12) NOT NULL, 
    content TEXT NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (role IN ('user','assistant')), 
    FOREIGN KEY(tenant_id, execution_id) REFERENCES agent_executions (tenant_id, id), 
    UNIQUE (execution_id, role)
);

CREATE INDEX ix_messages_execution_id ON messages (execution_id);

CREATE TABLE tool_invocations (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    execution_id VARCHAR(36) NOT NULL, 
    sequence INTEGER NOT NULL, 
    name VARCHAR(40) NOT NULL, 
    arguments JSON NOT NULL, 
    result JSON NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    duration_ms INTEGER NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (status IN ('ok','not_found','error')), 
    FOREIGN KEY(tenant_id, execution_id) REFERENCES agent_executions (tenant_id, id), 
    UNIQUE (execution_id, sequence)
);

CREATE INDEX ix_tool_invocations_execution_id ON tool_invocations (execution_id);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

CREATE TABLE documents (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    created_by VARCHAR(36) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    audience VARCHAR(10) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (audience IN ('tenant','staff')), 
    FOREIGN KEY(tenant_id, created_by) REFERENCES users (tenant_id, id), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_documents_tenant_updated ON documents (tenant_id, updated_at);

CREATE TABLE document_versions (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    document_id VARCHAR(36) NOT NULL, 
    number INTEGER NOT NULL, 
    filename VARCHAR(200) NOT NULL, 
    extension VARCHAR(10) NOT NULL, 
    content_hash VARCHAR(64) NOT NULL, 
    raw BYTEA NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    pending_marker INTEGER, 
    current_marker INTEGER, 
    chunk_size INTEGER NOT NULL, 
    overlap INTEGER NOT NULL, 
    strategy VARCHAR(16) NOT NULL, 
    embedding_model VARCHAR(100) NOT NULL, 
    embedding_dim INTEGER NOT NULL, 
    chunk_count INTEGER NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    CHECK ((status IN ('queued','running') AND pending_marker=1 AND pending_marker IS NOT NULL) OR (status IN ('active','superseded','failed') AND pending_marker IS NULL)), 
    CHECK ((status='active' AND current_marker=1 AND current_marker IS NOT NULL) OR (status<>'active' AND current_marker IS NULL)), 
    CHECK (status IN ('queued','running','active','superseded','failed')), 
    FOREIGN KEY(tenant_id, document_id) REFERENCES documents (tenant_id, id) ON DELETE CASCADE, 
    UNIQUE (document_id, current_marker), 
    UNIQUE (document_id, number), 
    UNIQUE (document_id, pending_marker), 
    UNIQUE (tenant_id, document_id, id), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_versions_tenant_status ON document_versions (tenant_id, status);

CREATE TABLE document_chunks (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    document_id VARCHAR(36) NOT NULL, 
    version_id VARCHAR(36) NOT NULL, 
    ordinal INTEGER NOT NULL, 
    text TEXT NOT NULL, 
    tokens JSON NOT NULL, 
    content_hash VARCHAR(64) NOT NULL, 
    page INTEGER, 
    section VARCHAR(200), 
    start_char INTEGER NOT NULL, 
    end_char INTEGER NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, document_id, version_id) REFERENCES document_versions (tenant_id, document_id, id) ON DELETE CASCADE, 
    UNIQUE (version_id, ordinal)
);

CREATE INDEX ix_chunks_tenant_version ON document_chunks (tenant_id, version_id);

CREATE TABLE ingestion_jobs (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    version_id VARCHAR(36) NOT NULL, 
    actor_id VARCHAR(36) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    stage VARCHAR(32) NOT NULL, 
    progress INTEGER NOT NULL, 
    error_code VARCHAR(64), 
    error_message VARCHAR(240), 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    CHECK (status IN ('queued','running','succeeded','failed')), 
    FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id), 
    FOREIGN KEY(tenant_id, version_id) REFERENCES document_versions (tenant_id, id) ON DELETE CASCADE, 
    UNIQUE (version_id)
);

CREATE INDEX ix_ingestion_tenant_created ON ingestion_jobs (tenant_id, created_at);

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

-- Running upgrade 0003 -> 0004

CREATE TABLE approvals (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    execution_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36) NOT NULL, 
    requester_id VARCHAR(36) NOT NULL, 
    reviewer_id VARCHAR(36), 
    status VARCHAR(20) NOT NULL, 
    pending_marker INTEGER, 
    action VARCHAR(40) NOT NULL, 
    arguments JSON NOT NULL, 
    evidence JSON NOT NULL, 
    digest VARCHAR(64) NOT NULL, 
    amount_minor INTEGER NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    note TEXT, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    decided_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    CHECK ((status='pending' AND pending_marker=1 AND pending_marker IS NOT NULL) OR (status<>'pending' AND pending_marker IS NULL)), 
    CHECK (status IN ('pending','executed','rejected','clarification','expired','cancelled','blocked')), 
    CHECK (amount_minor>0), 
    FOREIGN KEY(tenant_id, execution_id) REFERENCES agent_executions (tenant_id, id), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    FOREIGN KEY(tenant_id, requester_id) REFERENCES users (tenant_id, id), 
    FOREIGN KEY(tenant_id, reviewer_id) REFERENCES users (tenant_id, id), 
    UNIQUE (execution_id), 
    UNIQUE (order_id, pending_marker), 
    UNIQUE (tenant_id, id)
);

CREATE INDEX ix_approvals_tenant_status ON approvals (tenant_id, status, created_at);

CREATE TABLE refunds (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    approval_id VARCHAR(36) NOT NULL, 
    order_id VARCHAR(36) NOT NULL, 
    reviewer_id VARCHAR(36) NOT NULL, 
    payment_id VARCHAR(36) NOT NULL, 
    amount_minor INTEGER NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CHECK (status='succeeded'), 
    CHECK (amount_minor>0), 
    FOREIGN KEY(tenant_id, approval_id) REFERENCES approvals (tenant_id, id), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    FOREIGN KEY(tenant_id, reviewer_id) REFERENCES users (tenant_id, id), 
    UNIQUE (approval_id), 
    UNIQUE (tenant_id, id), 
    UNIQUE (tenant_id, order_id)
);

CREATE TABLE customer_notifications (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    customer_id VARCHAR(36) NOT NULL, 
    refund_id VARCHAR(36) NOT NULL, 
    content TEXT NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, customer_id) REFERENCES customers (tenant_id, id), 
    FOREIGN KEY(tenant_id, refund_id) REFERENCES refunds (tenant_id, id), 
    UNIQUE (refund_id)
);

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

-- Running upgrade 0004 -> 0005

CREATE TABLE background_tasks (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    actor_id VARCHAR(36) NOT NULL, 
    kind VARCHAR(16) NOT NULL, 
    resource_id VARCHAR(36) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    attempts INTEGER NOT NULL, 
    max_attempts INTEGER NOT NULL, 
    due_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    publish_after TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    publishes INTEGER NOT NULL, 
    publish_failures INTEGER NOT NULL, 
    lease_token VARCHAR(36), 
    lease_until TIMESTAMP WITHOUT TIME ZONE, 
    cancel_requested BOOLEAN NOT NULL, 
    error_code VARCHAR(64), 
    dead_letter_published BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    CHECK ((status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status<>'running' AND lease_token IS NULL AND lease_until IS NULL)), 
    CHECK (kind IN ('agent','ingestion')), 
    CHECK (status IN ('queued','running','retry_wait','succeeded','dead','cancelled')), 
    CHECK (attempts>=0 AND max_attempts>=1 AND attempts<=max_attempts), 
    FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id), 
    UNIQUE (kind, resource_id)
);

CREATE INDEX ix_tasks_dispatch ON background_tasks (status, due_at, publish_after);

CREATE INDEX ix_tasks_tenant_created ON background_tasks (tenant_id, created_at);

UPDATE alembic_version SET version_num='0005' WHERE alembic_version.version_num = '0004';

-- Running upgrade 0005 -> 0006

CREATE INDEX ix_agent_executions_tenant_created ON agent_executions (tenant_id, created_at);

CREATE INDEX ix_tool_invocations_tenant_name_created ON tool_invocations (tenant_id, name, created_at);

UPDATE alembic_version SET version_num='0006' WHERE alembic_version.version_num = '0005';

-- Running upgrade 0006 -> 0007

ALTER TABLE agent_executions ADD COLUMN traceparent VARCHAR(55);

ALTER TABLE background_tasks ADD COLUMN traceparent VARCHAR(55);

CREATE TABLE evaluation_reports (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    actor_id VARCHAR(36) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    report JSON NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id)
);

CREATE INDEX ix_eval_reports_tenant_created ON evaluation_reports (tenant_id, created_at);

UPDATE alembic_version SET version_num='0007' WHERE alembic_version.version_num = '0006';

-- Running upgrade 0007 -> 0008

CREATE TABLE auth_sessions (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITHOUT TIME ZONE, 
    PRIMARY KEY (id), 
    UNIQUE (id, user_id), 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_auth_sessions_user_expiry ON auth_sessions (user_id, expires_at);

ALTER TABLE refresh_tokens ADD COLUMN session_id VARCHAR(36);

ALTER TABLE refresh_tokens ADD CONSTRAINT fk_refresh_session_owner FOREIGN KEY(session_id, user_id) REFERENCES auth_sessions (id, user_id);

CREATE INDEX ix_refresh_tokens_session_id ON refresh_tokens (session_id);

UPDATE refresh_tokens SET revoked_at=CURRENT_TIMESTAMP WHERE revoked_at IS NULL AND session_id IS NULL;

UPDATE alembic_version SET version_num='0008' WHERE alembic_version.version_num = '0007';

-- Running upgrade 0008 -> 0009

ALTER TABLE organizations ADD COLUMN data_mode VARCHAR(16) DEFAULT 'demo' NOT NULL;

ALTER TABLE organizations ADD COLUMN currency VARCHAR(3) DEFAULT 'INR' NOT NULL;

CREATE TABLE import_batches (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    actor_id VARCHAR(36) NOT NULL, 
    source VARCHAR(32) NOT NULL, 
    digest VARCHAR(64) NOT NULL, 
    state VARCHAR(16) NOT NULL, 
    row_count INTEGER NOT NULL, 
    order_count INTEGER NOT NULL, 
    customer_count INTEGER NOT NULL, 
    item_count INTEGER NOT NULL, 
    payment_count INTEGER NOT NULL, 
    shipment_count INTEGER NOT NULL, 
    skipped_count INTEGER NOT NULL, 
    errors JSON NOT NULL, 
    example_reference VARCHAR(32), 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (tenant_id, id), 
    UNIQUE (tenant_id, source, digest), 
    FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id), 
    FOREIGN KEY(tenant_id) REFERENCES organizations (id)
);

CREATE INDEX ix_import_batches_tenant_created ON import_batches (tenant_id, created_at);

CREATE TABLE imported_orders (
    order_id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(36) NOT NULL, 
    batch_id VARCHAR(36) NOT NULL, 
    source VARCHAR(32) NOT NULL, 
    external_digest VARCHAR(64) NOT NULL, 
    content_digest VARCHAR(64) NOT NULL, 
    PRIMARY KEY (order_id), 
    FOREIGN KEY(tenant_id, order_id) REFERENCES orders (tenant_id, id), 
    FOREIGN KEY(tenant_id, batch_id) REFERENCES import_batches (tenant_id, id), 
    UNIQUE (tenant_id, source, external_digest)
);

CREATE INDEX ix_imported_orders_batch ON imported_orders (batch_id);

UPDATE alembic_version SET version_num='0009' WHERE alembic_version.version_num = '0008';

COMMIT;

