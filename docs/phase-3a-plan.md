# Phase 3A plan and test mapping

| Milestone | Requirement and test evidence |
| --- | --- |
| P3-M0 | Existing migration/seed, Phase 1/2 Pytest and browser regression |
| P3-M1 | P3A-01/02 provider contract, private bootstrap, cross-owner and customer token denial |
| P3-M2 | P3A-03/04/10 optimistic draft edits, preview privacy, publication and revert |
| P3-M3 | P3A-05/06/07 malicious inputs, deduplication, approval, atomic indexing and source replacement |
| P3-M4 | P3A-08/09/11 same loader on three origins, forged messages and full onboarding walkthrough |

Report native PostgreSQL, provider and mock evidence separately. Stop at 3A acceptance for owner approval.

## Evidence mapping

- P3A-01 and P3A-02 use the owner provider contract and membership cases in `test_owner.py`.
- P3A-03, P3A-04 and P3A-10 use the draft/privacy/publish/revert integration case and the owner browser walkthrough.
- P3A-05 through P3A-07 use the staged approval, deduplication and removal cases in `test_owner.py` and the CSV, PDF, HTML and redirect cases in `test_owner_ingestion.py`.
- P3A-08 through P3A-11 use `owner.spec.ts`, plus the original `widget.spec.ts` and `commerce.spec.ts` regression cases.
- Continue native PostgreSQL concurrency and real local Supabase validation on Ubuntu. The isolated fake-provider run does not provide that evidence.
