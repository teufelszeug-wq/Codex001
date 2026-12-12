# Pinned restored source verification

NAR/JRA `verify_racecard_source` accept an explicit `source_resolver`. Default
calls retain original-path behavior. This Python API reads an already restored
directory; it does not extract ZIPs, rewrite card fields or restore a database.

```python
from restored_source import RestoredSourceResolver
from fetch_nar_racecard import verify_racecard_source

resolver = RestoredSourceResolver(
    restored_manifest_path, restored_root,
    expected_manifest_sha256=trusted_manifest_sha256_from_checkpoint,
)
verify_racecard_source(unchanged_saved_card, source_resolver=resolver)
```

Establish the digest from the retained checkpoint/index. Computing a new digest
from an untrusted manifest does not establish trust. The manifest must use
`prism.forward_evidence_bundle/v2`, exact original-path/archive-path entries,
SHA256 and byte counts. Unknown paths, duplicate mappings, relative escapes,
symlinks, missing files and changed bytes fail. Original URL, race identity,
capture time and metadata paths remain bound to the unchanged card. An explicit
restored-copy failure never falls back to an intact original. Normalized horse
field reparse is separate from raw/capture verification.

The two-race ZIP-only proof is bounded source evidence. Runtime/config automatic
relocation, Node source relocation and full DB/catalog recovery remain open.
Replays are not new forecast executions or predictive improvement.
