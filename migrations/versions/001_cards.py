"""Card history, audit and linking results."""
from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE sources (
        name text PRIMARY KEY CHECK (trim(name) <> '')
    );
    CREATE TABLE import_batches (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        filename text NOT NULL,
        fingerprint text NOT NULL UNIQUE,
        imported_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE TABLE cards (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        source text NOT NULL REFERENCES sources,
        identity_key text NOT NULL,
        UNIQUE (source, identity_key)
    );
    CREATE TABLE card_snapshots (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        card_id bigint NOT NULL REFERENCES cards,
        collected_at date NOT NULL,
        name text NOT NULL, domain text NOT NULL, address text NOT NULL,
        city text NOT NULL, hours text NOT NULL, services text NOT NULL, url text NOT NULL,
        fingerprint text NOT NULL,
        UNIQUE (card_id, collected_at, fingerprint)
    );
    CREATE TABLE import_rows (
        batch_id bigint REFERENCES import_batches,
        row_no integer CHECK (row_no > 1),
        snapshot_id bigint NOT NULL REFERENCES card_snapshots,
        PRIMARY KEY (batch_id, row_no)
    );
    CREATE TABLE normalized_cards (
        snapshot_id bigint PRIMARY KEY REFERENCES card_snapshots,
        name text, domain text, address text, city text
    );
    CREATE TABLE collection_errors (
        fingerprint text PRIMARY KEY,
        batch_id bigint NOT NULL REFERENCES import_batches,
        logged_at timestamp NOT NULL, source text NOT NULL REFERENCES sources,
        host text NOT NULL, url text NOT NULL, kind text NOT NULL, message text NOT NULL
    );
    CREATE TABLE quality_checks (
        batch_id bigint, row_no integer,
        severity text NOT NULL, issues text NOT NULL, http_status text NOT NULL,
        effective_url text NOT NULL, page_title text NOT NULL, content_verdict text NOT NULL,
        PRIMARY KEY (batch_id, row_no),
        FOREIGN KEY (batch_id, row_no) REFERENCES import_rows
    );
    CREATE VIEW latest_cards AS
        SELECT DISTINCT ON (s.card_id) c.source, s.*
        FROM card_snapshots s JOIN cards c ON c.id=s.card_id
        ORDER BY s.card_id, s.collected_at DESC, s.id DESC;

    CREATE TABLE experiments (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        fingerprint text NOT NULL UNIQUE,
        method text NOT NULL, parameters jsonb NOT NULL DEFAULT '{}',
        started_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE TABLE performance_metrics (
        experiment_id bigint PRIMARY KEY REFERENCES experiments,
        card_count bigint NOT NULL CHECK (card_count >= 0),
        comparisons bigint NOT NULL CHECK (comparisons >= 0),
        elapsed_ms double precision NOT NULL CHECK (elapsed_ms >= 0),
        peak_bytes bigint NOT NULL CHECK (peak_bytes >= 0),
        precision_same double precision CHECK (precision_same BETWEEN 0 AND 1),
        recall_same double precision CHECK (recall_same BETWEEN 0 AND 1),
        candidate_recall double precision CHECK (candidate_recall BETWEEN 0 AND 1)
    );
    CREATE TABLE candidate_pairs (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        left_id bigint NOT NULL REFERENCES card_snapshots,
        right_id bigint NOT NULL REFERENCES card_snapshots,
        CHECK (left_id < right_id), UNIQUE (left_id, right_id)
    );
    CREATE TABLE pair_candidates (
        experiment_id bigint REFERENCES experiments,
        pair_id bigint REFERENCES candidate_pairs,
        reason text NOT NULL,
        PRIMARY KEY (experiment_id, pair_id)
    );
    CREATE TYPE pair_decision AS ENUM
        ('та же точка','другой филиал той же сети','разные организации','неясно');
    CREATE TABLE pair_labels (
        pair_id bigint REFERENCES candidate_pairs,
        stage text CHECK (stage IN ('initial','review','final')),
        reviewer text NOT NULL, label pair_decision NOT NULL, rationale text NOT NULL,
        PRIMARY KEY (pair_id, stage)
    );
    CREATE TABLE pair_predictions (
        experiment_id bigint, pair_id bigint,
        label pair_decision NOT NULL, rationale text NOT NULL,
        PRIMARY KEY (experiment_id, pair_id),
        FOREIGN KEY (experiment_id, pair_id) REFERENCES pair_candidates
    );
    CREATE TABLE point_memberships (
        experiment_id bigint REFERENCES experiments,
        snapshot_id bigint REFERENCES card_snapshots, point_id bigint NOT NULL,
        PRIMARY KEY (experiment_id, snapshot_id)
    );
    CREATE VIEW network_links AS
        SELECT p.* FROM candidate_pairs p JOIN pair_labels l ON l.pair_id=p.id
        WHERE l.stage='final' AND l.label='другой филиал той же сети';
    CREATE VIEW confirmed_point_links AS
        SELECT p.* FROM candidate_pairs p JOIN pair_labels l ON l.pair_id=p.id
        WHERE l.stage='final' AND l.label='та же точка';
    CREATE TABLE field_comparisons (
        experiment_id bigint, pair_id bigint, field_name text,
        outcome text NOT NULL CHECK (outcome IN ('missing','equal','different')),
        PRIMARY KEY (experiment_id, pair_id, field_name),
        FOREIGN KEY (experiment_id, pair_id) REFERENCES pair_candidates
    )
    """)


def downgrade():
    op.execute("""
    DROP VIEW confirmed_point_links, network_links, latest_cards;
    DROP TABLE field_comparisons, point_memberships, pair_predictions, pair_labels,
        pair_candidates, candidate_pairs, performance_metrics, experiments, quality_checks,
        collection_errors, normalized_cards, import_rows, card_snapshots, cards,
        import_batches, sources;
    DROP TYPE pair_decision
    """)
