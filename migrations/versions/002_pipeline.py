"""Parser measurements, source row keys and review history."""
from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
    CREATE TABLE parser_runs (
        time timestamp, source text, pages_loaded integer NOT NULL,
        requests integer NOT NULL, from_cache integer NOT NULL, errors integer NOT NULL,
        new_records integer NOT NULL, total_records integer NOT NULL,
        seconds numeric NOT NULL, peak_memory_mb numeric NOT NULL,
        PRIMARY KEY (time,source)
    );
    CREATE TABLE parse_benchmarks (
        time timestamp, pages integer, records integer NOT NULL,
        seconds numeric NOT NULL, ms_per_record numeric NOT NULL,
        peak_memory_mb numeric NOT NULL, PRIMARY KEY (time,pages)
    );
    CREATE TABLE catalog_domains (
        domain text, catalog text, url text, PRIMARY KEY (domain,catalog,url)
    );
    CREATE TABLE experiment_cards (
        experiment_id bigint REFERENCES experiments,
        csv_key text,
        snapshot_id bigint NOT NULL REFERENCES card_snapshots,
        PRIMARY KEY (experiment_id,csv_key),
        UNIQUE (experiment_id,snapshot_id)
    );
    CREATE TABLE experiment_reviews (
        experiment_id bigint REFERENCES experiments,
        pair_id bigint REFERENCES candidate_pairs,
        stage text NOT NULL CHECK (stage IN ('initial','review','final')),
        reviewer text NOT NULL, label pair_decision NOT NULL, rationale text NOT NULL,
        PRIMARY KEY (experiment_id,pair_id,stage)
    );
    CREATE VIEW linking_results AS
        SELECT COALESCE(c.experiment_id,r.experiment_id) AS experiment_id,
               p.id AS pair_id,p.left_id,p.right_id,
               c.pair_id IS NOT NULL AS selected,c.reason,
               a.label AS prediction,a.rationale AS prediction_reason,
               r.stage,r.reviewer,r.label,r.rationale
        FROM pair_candidates c FULL JOIN experiment_reviews r USING (experiment_id,pair_id)
        JOIN candidate_pairs p ON p.id=COALESCE(c.pair_id,r.pair_id)
        LEFT JOIN pair_predictions a ON a.experiment_id=c.experiment_id AND a.pair_id=c.pair_id;
    CREATE VIEW component_fields AS
        SELECT m.experiment_id,m.point_id,m.snapshot_id,
               n.name,n.domain,n.city,n.address,s.hours,s.services
        FROM point_memberships m JOIN card_snapshots s ON s.id=m.snapshot_id
        JOIN normalized_cards n USING(snapshot_id);
    CREATE VIEW component_comparisons AS
        SELECT a.experiment_id,a.point_id,a.snapshot_id AS left_id,b.snapshot_id AS right_id,
               f.field_name,f.lhs,f.rhs,
               CASE WHEN trim(f.lhs)='' OR trim(f.rhs)='' OR f.lhs IS NULL OR f.rhs IS NULL
                    THEN 'missing' WHEN trim(f.lhs)=trim(f.rhs) THEN 'equal'
                    ELSE 'different' END AS outcome
        FROM component_fields a JOIN component_fields b USING (experiment_id,point_id)
        CROSS JOIN LATERAL (VALUES
            ('name',a.name,b.name),('domain',a.domain,b.domain),
            ('address',a.address,b.address),('city',a.city,b.city),
            ('hours',a.hours,b.hours),('services',a.services,b.services)
        ) AS f(field_name,lhs,rhs)
        WHERE a.snapshot_id < b.snapshot_id;
    CREATE VIEW component_stats AS
        SELECT experiment_id,field_name,count(*) AS total,
               count(*) FILTER (WHERE outcome='missing') AS missing,
               count(*) FILTER (WHERE outcome='equal') AS matched,
               count(*) FILTER (WHERE outcome='different') AS different,
               avg((outcome='missing')::int) AS missing_rate,
               avg((outcome='equal')::int) FILTER (WHERE outcome!='missing') AS match_rate,
               avg((outcome='different')::int) FILTER (WHERE outcome!='missing') AS difference_rate
        FROM component_comparisons GROUP BY experiment_id,field_name
    """)


def downgrade():
    op.execute("""
    DROP VIEW component_stats, component_comparisons, component_fields, linking_results;
    DROP TABLE experiment_reviews, experiment_cards, catalog_domains, parse_benchmarks, parser_runs
    """)
