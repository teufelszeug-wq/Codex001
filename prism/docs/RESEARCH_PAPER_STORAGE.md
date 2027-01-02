# Private research JSON/HTML storage

`render_research_paper.py` retains its held-out research data/model/rendering
flow and successful stdout summary. It now saves `research_race.json` and
`PRISM_JANUARY_RESEARCH.html` as an immutable pair. A known existing or dangling
named output, empty output, bad ancestor, or resolved destination inside the
whole public checkout is rejected before input/config loading or mkdir.

```sh
python prism/scripts/render_research_paper.py --january JANUARY.json --bootstrap BOOTSTRAP.json --database OBSERVATIONS.sqlite --report REPORT.json --models MODELS.json --out PRIVATE_DIRECTORY [--config OPERATIONS.json]
```

After normal source/model/render validation, JSON and HTML are each serialized
to exact UTF-8 bytes once. Common `--config > PRISM_OPERATIONS_CONFIG > standard
config` policy admits both complete temporaries before mkdir: separate4096-byte
rounding,8192 metadata bytes per artifact,8192 per missing directory, plus the
common reserve. There is no old-target credit or space reservation. This is
artifact-save admission; it does not add the operational model40M or newspaper
startup22M guards to earlier research computations in RAM.

The existing immutable serialized-byte core creates exclusive UUID temporaries
and links. Both immediate and final pair byte readbacks are required for
success. A racing original is retained; an ordinary failure after the first
new file leaves that file for inspection. ENOSPC retains temporary/linked
outputs and completed-file flags. No rollback or overwrite is attempted.
Capacity returns `INCOMPLETE`, `artifacts_saved:false`, `paper_deferred`, accurate
`artifact_writes_started`, downstream work disallowed and exit1. Ordinary
input/config/filesystem/readonly-SQLite errors use stderr/exit2. Only a verified
complete save emits the former successful summary/exit0.

The helper `write_research_artifacts` assumes its caller already validated
research provenance. The normal CLI retains that validation. Project imports
disable bytecode first; the focused suite also runs with `-S` and no PYTHONPATH.
Other adapters, live forecasts, PDF/PNG generation, actual page views,
publication signatures, training and formal production certification remain
separate. This storage change does not certify them.
