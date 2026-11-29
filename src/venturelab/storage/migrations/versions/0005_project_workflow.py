"""Route new project runs by immutable runtime and store their admitted inputs."""

from importlib import import_module

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = {r[0] for r in bind.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
    if "runs" not in tables:
        # Some pre-ledger usage-only workspaces carried the 0003 stamp without an app catalog.
        # Restore the original additive DDL before installing the discriminator.
        ddl = import_module("venturelab.storage.migrations.versions.0001_initial")._SQL
        for statement in ddl.strip().split(";"):
            if statement.strip():
                statement = statement.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ").replace(
                    "CREATE INDEX ", "CREATE INDEX IF NOT EXISTS "
                )
                bind.exec_driver_sql(statement)
        import_module("venturelab.storage.migrations.versions.0003_accepted_result").upgrade()
    op.execute("ALTER TABLE runs ADD COLUMN runtime TEXT NOT NULL DEFAULT 'legacy-v1'")
    op.execute("""CREATE TRIGGER runs_runtime_immutable BEFORE UPDATE OF runtime ON runs
                  WHEN NEW.runtime != OLD.runtime BEGIN SELECT RAISE(ABORT,'immutable runtime'); END""")
    op.execute("""CREATE TABLE app_workflow_plans(run_id TEXT PRIMARY KEY REFERENCES runs(id),
                  plan TEXT NOT NULL, request_key TEXT UNIQUE, request_hash TEXT NOT NULL)""")
    op.execute("""CREATE TABLE app_workflow_outputs(task_id TEXT PRIMARY KEY REFERENCES wf_tasks(task_id),
                  run_id TEXT NOT NULL REFERENCES runs(id), stage TEXT NOT NULL, record TEXT NOT NULL)""")
    op.execute(
        "CREATE TABLE app_provider_poll(run_id TEXT PRIMARY KEY REFERENCES runs(id), next_poll REAL NOT NULL)"
    )
    op.execute("""CREATE TRIGGER app_workflow_plan_immutable BEFORE UPDATE ON app_workflow_plans
                  BEGIN SELECT RAISE(ABORT,'immutable project run plan'); END""")


def downgrade():
    db = op.get_bind()
    if db.exec_driver_sql("SELECT 1 FROM app_workflow_plans LIMIT 1").first():
        raise RuntimeError("preserve canonical run history before downgrading")
    op.execute("DROP TABLE app_native_claim_refs")
    op.execute("DROP TABLE app_provider_poll")
    op.execute("DROP TABLE app_workflow_outputs")
    op.execute("DROP TABLE app_workflow_plans")
    op.execute("DROP TRIGGER runs_runtime_immutable")
    op.execute("ALTER TABLE runs DROP COLUMN runtime")
