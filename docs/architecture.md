# Teko architecture notes

Case lifecycle: received -> diagnosed -> decided -> acted -> resolved | escalated | closed

Pipeline: Diagnosis -> Policy -> Action -> Audit

Scheduler: APScheduler runs inside the app (no separate worker or Redis), so it fits free hosting.
