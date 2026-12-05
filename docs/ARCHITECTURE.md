# Offline PDF Quiz architecture

The application is a local-first Windows desktop program. The PySide6 layer
renders screens and forwards user actions; it does not parse PDFs or issue
ad-hoc SQL. Domain workflows live in `services`, while SQLite reads and writes
live in `data` repositories. `data/models.py` holds shared typed records.

```text
PySide6 screens (ui)
        │ user intent / view data
        ▼
Application services (services)
        │ repository calls
        ▼
SQLite repositories (data) ─── local PDF directory
```

## Code boundaries

- `ui/`: app shell, navigation, PDF import/review, question-bank editor,
  quiz setup/session/results/history, and local backup controls.
- `services/`: PDF extraction/import, deterministic question parsing, quiz
  eligibility and orchestration, and backup validation/restore.
- `data/`: versioned SQLite schema, typed models, and repositories for sources,
  questions, attempts, and dashboard summaries.
- `tests/`: offline unit and Qt UI tests. UI tests use Qt's offscreen platform.

Screens accept repository-backed services or a database and communicate through
Qt signals. The main window coordinates navigation and refreshes shared totals;
it contains no question-parsing or scoring rules.

## Local data and safety

SQLite and imported PDFs live under the current user's local application-data
directory. SQLite connections are short-lived, foreign keys are enabled, and
writes use explicit transactions. Schema migrations are versioned and preserve
existing records.

Question imports remain drafts until reviewed. Quiz attempts snapshot question
text, answer choices, correct choices, and explanations so later question edits
do not rewrite historical results. Selected answers, current position, and
exam review marks are autosaved locally. Multiple-answer questions use exact-set
scoring.

Backups are ZIP files containing the database and imported PDFs with checksums.
Restore validates archive paths, checksums, SQLite integrity and foreign keys,
then asks the user before replacing data. No app workflow calls a network
service. PDF input is selectable text; OCR and image processing are not used.

## Extension approach

Add reusable domain rules to a service and persistence operations to the
repository that owns the relevant records. Keep widgets focused on interaction
and rendering, and connect them through the main window or typed signals. Add
focused tests for the service/repository behavior and the relevant UI flow.
