# v0.6.9-daily.1 (work in progress)
Daily inventory is read-only. It never re-predicts an already frozen race, never
claims a new edition published, never automatically selects a conflicting source
revision. It verifies exact source and frozen ledger SHA, card/forecast/run ID,
and per-race page bindings. Missing race cards are separate from unsupported
discipline and from optional forecast failure. Fact-only Banei uses official
organizer PDFs, confirms 117 names/number/frame/weight/jockey across both
layouts, 117 age/sex, 105 sire/dam cross-layout matches and remaining 12 from the
second layout's verified text coordinates. No actual wagers; no flat model
applied to Banei. Before release, editor must select pages, inspect rendered
layout, verify facts/rights, and explicitly record publication. All output
directories are new; when source changes create a new card/edition revision.
Dependencies: Python, pdfplumber, pdftotext, inherited v065 generic_paper, pypdf.
Use existing v068 for new flat race preoff only. No new sources needed to
recover existing frozen work. No automatic HTML harvesting.
