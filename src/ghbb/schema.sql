PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO schema_meta(key, value) VALUES ('schema_version', '1');

CREATE TABLE IF NOT EXISTS import_runs (
    id INTEGER PRIMARY KEY,
    backup_root TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    error TEXT
);

CREATE TABLE IF NOT EXISTS repositories (
    id INTEGER PRIMARY KEY,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    full_name TEXT NOT NULL,
    source_dir TEXT,
    first_seen_at TEXT NOT NULL,
    last_import_run_id INTEGER,
    FOREIGN KEY(last_import_run_id) REFERENCES import_runs(id) ON DELETE SET NULL,
    UNIQUE(owner, name),
    UNIQUE(full_name)
);

CREATE TABLE IF NOT EXISTS labels (
    id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    color TEXT,
    description TEXT,
    is_default INTEGER,
    url TEXT,
    FOREIGN KEY(repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    UNIQUE(repo_id, name)
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('issue', 'pull', 'discussion', 'release')),
    item_key TEXT NOT NULL,
    number INTEGER,
    tag_name TEXT,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    body_text TEXT NOT NULL DEFAULT '',
    state TEXT,
    state_reason TEXT,
    author TEXT,
    author_association TEXT,
    created_at TEXT,
    updated_at TEXT,
    closed_at TEXT,
    published_at TEXT,
    url TEXT,
    comments_count INTEGER,
    reactions_count INTEGER,
    merged_at TEXT,
    is_draft INTEGER,
    base_ref TEXT,
    head_ref TEXT,
    merge_commit_sha TEXT,
    is_prerelease INTEGER,
    is_draft_release INTEGER,
    target_commitish TEXT,
    source_path TEXT NOT NULL,
    source_mtime INTEGER,
    source_size INTEGER,
    imported_at TEXT NOT NULL,
    import_run_id INTEGER,
    FOREIGN KEY(repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    FOREIGN KEY(import_run_id) REFERENCES import_runs(id) ON DELETE SET NULL,
    UNIQUE(repo_id, kind, item_key)
);

CREATE INDEX IF NOT EXISTS idx_items_repo_kind ON items(repo_id, kind);
CREATE INDEX IF NOT EXISTS idx_items_repo_kind_number ON items(repo_id, kind, number);
CREATE INDEX IF NOT EXISTS idx_items_state ON items(state);
CREATE INDEX IF NOT EXISTS idx_items_author ON items(author);
CREATE INDEX IF NOT EXISTS idx_items_updated_at ON items(updated_at);
CREATE INDEX IF NOT EXISTS idx_items_created_at ON items(created_at);

CREATE TABLE IF NOT EXISTS item_labels (
    item_id INTEGER NOT NULL,
    label_name TEXT NOT NULL,
    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE,
    PRIMARY KEY(item_id, label_name)
);

CREATE INDEX IF NOT EXISTS idx_item_labels_name ON item_labels(label_name);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN (
        'issue_comment',
        'pull_comment',
        'pull_review',
        'pull_review_comment',
        'discussion_comment',
        'discussion_reply'
    )),
    external_id TEXT,
    parent_external_id TEXT,
    sequence INTEGER NOT NULL,
    author TEXT,
    author_association TEXT,
    body TEXT NOT NULL DEFAULT '',
    body_text TEXT NOT NULL DEFAULT '',
    state TEXT,
    path TEXT,
    diff_hunk TEXT,
    commit_id TEXT,
    created_at TEXT,
    updated_at TEXT,
    submitted_at TEXT,
    published_at TEXT,
    url TEXT,
    reactions_count INTEGER,
    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE,
    UNIQUE(item_id, kind, external_id)
);

CREATE INDEX IF NOT EXISTS idx_comments_item ON comments(item_id, sequence);
CREATE INDEX IF NOT EXISTS idx_comments_author ON comments(author);
CREATE INDEX IF NOT EXISTS idx_comments_created_at ON comments(created_at);

CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL,
    manifest_path TEXT NOT NULL,
    local_path TEXT,
    original_url TEXT,
    original_filename TEXT,
    saved_as TEXT,
    content_type TEXT,
    size_bytes INTEGER,
    success INTEGER,
    http_status INTEGER,
    downloaded_at TEXT,
    error TEXT,
    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_attachments_item ON attachments(item_id);
CREATE INDEX IF NOT EXISTS idx_attachments_content_type ON attachments(content_type);

CREATE TABLE IF NOT EXISTS release_assets (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    label TEXT,
    content_type TEXT,
    size_bytes INTEGER,
    download_count INTEGER,
    state TEXT,
    browser_download_url TEXT,
    created_at TEXT,
    updated_at TEXT,
    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE,
    UNIQUE(item_id, name)
);

CREATE INDEX IF NOT EXISTS idx_release_assets_item ON release_assets(item_id);

CREATE TABLE IF NOT EXISTS search_docs (
    id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    comment_id INTEGER,
    doc_type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    author TEXT,
    created_at TEXT,
    updated_at TEXT,
    url TEXT,
    FOREIGN KEY(repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE,
    FOREIGN KEY(comment_id) REFERENCES comments(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_search_docs_repo ON search_docs(repo_id);
CREATE INDEX IF NOT EXISTS idx_search_docs_item ON search_docs(item_id);
CREATE INDEX IF NOT EXISTS idx_search_docs_comment ON search_docs(comment_id);
CREATE INDEX IF NOT EXISTS idx_search_docs_type ON search_docs(doc_type);

CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    title,
    body,
    author,
    content='search_docs',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2 tokenchars ''_-./+#:@'''
);
