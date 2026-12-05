# Project checklist

## Completed

- [x] Project structure and basic desktop window
- [x] Shared four-color visual style based on `#ECDFD2`
- [x] Main navigation and dashboard
- [x] SQLite database and data models
- [x] PDF selection and text extraction
- [x] Question and answer parsing
- [x] Import review and editing
- [x] Question bank management and manual question creation
- [x] Quiz setup and filtered question selection
- [x] Practice mode
- [x] Exam mode and exact-match multi-select scoring
- [x] Results and attempt history
- [x] Bookmarks and retry-missed functionality
- [x] Question navigation and exam timer
- [x] Autosave and quiz recovery
- [x] Backup and restore
- [x] Windows executable packaging and startup smoke test

## In progress

- Final verification on a clean Windows account

## Pending

- [ ] Confirm the packaged application on a clean Windows account

## Dashboard notes

- Dashboard totals and accuracy are read from SQLite; a new installation shows zero counts and no accuracy.
- Navigation connects to implemented offline features; the settings screen manages local backups.

## Persistence notes

- The database is stored under the user's local application-data directory.
- Source deletion detaches questions; saved quiz responses retain question and answer snapshots.
- Imported PDFs and extracted page text are also stored locally; identical PDFs are skipped.
- Successful imports refresh the dashboard's source count.
- Schema v3 stores quiz filters, shuffle settings, timer deadlines, current position, and review marks.
- Quiz responses are snapshotted and autosaved; completed attempts retain results after question edits or deletion.
- Backup archives include the database and imported PDFs and are validated before an explicit restore confirmation.

## PDF input constraint

- Uploaded PDFs are expected to contain selectable text only; OCR and photo processing are out of scope.
- Password-protected and textless PDFs receive explicit statuses and are not parsed.
