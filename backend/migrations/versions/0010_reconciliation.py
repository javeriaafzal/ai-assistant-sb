from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("""CREATE FUNCTION public.stripe_test_pending() RETURNS SETOF uuid
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
        SELECT id FROM public.stripe_test_attempts
        WHERE status IN ('reserved','payment_pending')
        ORDER BY expires_at, id LIMIT 100 $$""")
    op.execute("REVOKE ALL ON FUNCTION public.stripe_test_pending() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.stripe_test_pending() TO assistant_runtime")


def downgrade():
    op.execute("DROP FUNCTION public.stripe_test_pending()")
