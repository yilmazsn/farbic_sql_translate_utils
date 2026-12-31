# Tasks

- [x] 1. Project skeleton, config files (`rules/settings.yaml`, `rules/detectors.yaml`), `requirements.txt`
- [x] 2. Masking and Context (placeholders, line numbers, snippets)
- [x] 3. SQL structure helpers (balanced parens, top-level split, CREATE TABLE parser)
- [x] 4. Rules R01–R03 (WITH options: distribution, columnstore/heap/index, partition)
- [x] 5. Type rules R04–R07 (datetime, precision, tinyint, nvarchar/nchar) for columns and CTAS casts
- [x] 6. Rules R08 (DEFAULT) and R09 (multi-column statistics)
- [x] 7. Detectors, dynamic-SQL body scan and R99 leftover scan
- [x] 8. Engine: discovery, encoding/BOM/EOL preservation, mirror / in-place / dry-run, safety check
- [x] 9. Reports (CSV + Markdown)
- [x] 10. CLI `translate.py`
- [x] 11. Tests (one per rule, idempotency, encoding) and sample hybrid repo
- [ ] 12. Validate against converted `hybrid_family_returns` and `hybrid_visa_applications` (needs files from client)
- [ ] 13. Tune R07 multiplier/collation after data-length profiling
