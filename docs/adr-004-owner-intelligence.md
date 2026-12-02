# ADR 004 — Keep owner intelligence behind its own read boundary

Status accepted for Phase 4A.

The authenticated owner portal calls a dedicated LangGraph and private owner conversation endpoints in the existing FastAPI process. The verified subject and active business membership establish database scope. The graph chooses from typed read tools. SQL and provider adapters compute report facts, and the application formats those facts into cards.

This reuses the existing database, authorization and operational records. Owner conversations cannot be resumed through customer endpoints or reassigned between actors. A change to business records requires a separate approval and execution design in Phase 4B.
