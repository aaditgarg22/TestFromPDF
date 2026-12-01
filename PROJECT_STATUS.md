# Project checklist

## Completed

- [x] Project structure and basic desktop window
- [x] Shared four-color visual style based on `#ECDFD2`
- [x] Main navigation and dashboard
- [x] SQLite database and data models
- [x] PDF selection and text extraction
- [x] Question and answer parsing
- [x] Import review and editing

## In progress

- None. The next stage awaits user approval.

## Pending

- [ ] Question bank management and manual question creation
- [ ] Quiz setup and question selection
- [ ] Practice mode
- [ ] Exam mode and multi-select scoring
- [ ] Results and attempt history
- [ ] Bookmarks and retry-missed functionality
- [ ] Question navigation and exam timer
- [ ] Autosave and quiz recovery
- [ ] Backup and restore
- [ ] Remaining UI refinement, testing, and Windows executable packaging

## Dashboard notes

- Dashboard totals and accuracy are read from SQLite; a new installation shows zero counts and no accuracy.
- Navigation items stay disabled until their corresponding features are implemented.

## Persistence notes

- The database is stored under the user's local application-data directory.
- Source deletion detaches questions; saved quiz responses retain question and answer snapshots.
- Imported PDFs and extracted page text are also stored locally; identical PDFs are skipped.
- Successful imports refresh the dashboard's source count.

## PDF input constraint

- Uploaded PDFs are expected to contain selectable text only; OCR and photo processing are out of scope.
- Password-protected and textless PDFs receive explicit statuses and are not parsed.
