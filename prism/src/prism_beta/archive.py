"""Read saved PRISM products without creating records or running forecasts.

Saved source assertions are displayed as assertions.  Only linked publication
asset bytes are checked here; the operational forecast validators remain separate.
"""
from __future__ import annotations

import base64
from datetime import date as calendar_date, datetime
import hashlib
import json
from pathlib import Path
import re

RACE_ID = re.compile(r"\d{8}-(?:JRA|NAR)-[A-Z]+-\d{2}\Z")
VERSION_FILE = re.compile(r"v([1-9]\d*)\.json\Z")
MAX_JSON_BYTES = 12_000_000
MAX_ASSET_BYTES = 200_000_000
MAX_RACES = 10_000
MAX_EDITIONS = 256
PAPER_BRANCHES = ("sunday-final", "corrected-previews", "corrected-issuances")


def _root(path):
    value = Path(path).expanduser().resolve(strict=True)
    if not value.is_dir():
        raise ValueError("archive root must be a directory")
    return value


def _safe(root, relative, *, file=False):
    """Reject descendant links, including links that resolve inside the root."""
    relative = Path(relative)
    if relative.is_absolute() or not relative.parts or any(p in (".", "..") for p in relative.parts):
        raise ValueError("unsafe archive path")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("archive symlinks are not supported")
    path.resolve(strict=True).relative_to(root)
    if file and not path.is_file():
        raise ValueError("archive entry must be a regular file")
    return path


def _read(root, relative):
    path = _safe(root, relative, file=True)
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("saved JSON exceeds read limit")
    with path.open("rb") as source:
        data = source.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise ValueError("saved JSON exceeds read limit")
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("duplicate saved JSON key")
            value[key] = item
        return value
    value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON number")))
    if not isinstance(value, dict):
        raise ValueError("saved JSON must be an object")
    return value


def _issue(errors, entry, code):
    errors.append({"entry": str(entry), "status": "UNVERIFIED", "reason": code})


def _optional(root, relative, errors, *, required=False):
    try:
        return _read(root, relative)
    except FileNotFoundError:
        if required:
            _issue(errors, relative, "MISSING_SAVED_RECORD")
    except (OSError, ValueError, TypeError, RecursionError):
        _issue(errors, relative, "UNREADABLE_OR_INVALID_SAVED_RECORD")
    return None


def _pick(value, fields):
    return {key: value[key] for key in fields if key in value}


def _race_id(value):
    if not isinstance(value, str) or not RACE_ID.fullmatch(value):
        raise ValueError("invalid race ID")
    try:
        calendar_date.fromisoformat(f"{value[:4]}-{value[4:6]}-{value[6:8]}")
    except ValueError as error:
        raise ValueError("invalid race date") from error
    return value


def _date(race):
    return f"{race[:4]}-{race[4:6]}-{race[6:8]}"


def _versions(root, race, errors):
    directory = _safe(root, race)
    if not directory.is_dir():
        raise ValueError("saved race must be a directory")
    versions = sorted(int(match[1]) for path in directory.iterdir()
                      if (match := VERSION_FILE.fullmatch(path.name)))
    if len(versions) > 100:
        _issue(errors, race, "VERSION_READ_LIMIT")
        versions = versions[:100]
    return versions


def _forecast(value, race, version, errors):
    if value is None:
        return None
    if value.get("race_id") != race or value.get("version") != version:
        _issue(errors, f"{race}/v{version}.json", "FORECAST_IDENTITY_MISMATCH")
        return None
    metadata = value.get("metadata") if isinstance(value.get("metadata"), dict) else {}
    result = _pick(value, ("schema", "race_id", "race_name", "off_at", "version", "saved_at", "status",
                           "content_sha256", "previous_sha256", "independent_execution_verified"))
    result["phase"] = metadata.get("phase", "UNVERIFIED")
    result.update(_pick(metadata, ("source_sha256", "captured_at", "input_sha256")))
    result["verification"] = "NOT_CHECKED"
    runners = value.get("runners")
    result["runners"] = [_pick(row, ("horse_no", "horse_name", "frame_no", "jockey_name"))
                          for row in runners if isinstance(row, dict)] if isinstance(runners, list) else []
    fields = ("forecaster_id", "display_name", "specialty", "mode", "independent_execution", "execution_id",
              "input_readiness", "assessment_coverage", "decision_status", "ticket_status", "diagnoses",
              "picks", "tickets", "stake_yen", "skip_reason", "review_reason", "win_probabilities")
    records = value.get("records")
    result["records"] = [_pick(row, fields) for row in records if isinstance(row, dict)] if isinstance(records, list) else []
    identities = [row.get("forecaster_id") for row in result["records"]]
    if len(identities) != 19 or not all(isinstance(value, str) and value for value in identities) or len(set(
            value for value in identities if isinstance(value, str))) != 19:
        _issue(errors, f"{race}/v{version}.json", "INCOMPLETE_FORECASTER_ROSTER")
    for row in result["records"]:
        tickets = row.get("tickets")
        valid = isinstance(tickets, list) and all(isinstance(ticket, dict) and
                    type(ticket.get("stake_yen")) is int and ticket["stake_yen"] > 0 and
                    ticket["stake_yen"] % 100 == 0 for ticket in tickets)
        row["ticket_validation"] = "VALID_100_YEN_UNITS" if valid else "UNVERIFIED"
        if not valid:
            _issue(errors, f"{race}/v{version}.json", "INVALID_100_YEN_TICKETS")
    return result


def _version_summary(value):
    return _pick(value, ("version", "phase", "saved_at", "status", "verification"))


def _selected_card(root, race, forecast, errors):
    """Use the selected edition's saved capture, following the publisher rules."""
    if forecast is None:
        return None
    source_hash = forecast.get("source_sha256")
    captured_at = forecast.get("captured_at")
    if not isinstance(source_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", source_hash):
        _issue(errors, race, "SELECTED_FORECAST_SOURCE_NOT_BOUND")
        return None
    try:
        if not isinstance(captured_at, str) or not captured_at.strip():
            raise ValueError("saved capture is missing")
        instant = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        if instant.utcoffset() is None:
            raise ValueError("saved capture has no timezone")
    except (TypeError, ValueError, OverflowError):
        _issue(errors, race, "SELECTED_FORECAST_CAPTURE_NOT_BOUND")
        return None
    number = forecast["version"]
    namespace = re.compile(rf"racecard-v{number}-source-[a-f0-9]{{64}}-[a-f0-9]{{16}}\.json\Z")
    directory = _safe(root, race)
    names = [f"racecard-v{number}.json", f"v{number}-racecard.json",
             *sorted(path.name for path in directory.iterdir() if namespace.fullmatch(path.name)), "racecard.json"]
    matched = []
    for name in dict.fromkeys(names):
        card = _optional(root, Path(race) / name, errors)
        if (card and card.get("race_id") == race and card.get("source_sha256") == source_hash and
                card.get("captured_at") == captured_at):
            matched.append(card)
    if not matched:
        _issue(errors, race, "SELECTED_FORECAST_RACECARD_MISSING")
        return None
    if any(card != matched[0] for card in matched[1:]):
        _issue(errors, race, "SELECTED_FORECAST_RACECARD_AMBIGUOUS")
        return None
    return matched[0]


def list_races(history, query=None, date=None, limit=200, offset=0):
    """Return a bounded, searchable index; corrupt races remain visible."""
    root = _root(history)
    if type(limit) is not int or not 1 <= limit <= 500 or type(offset) is not int or offset < 0:
        raise ValueError("invalid archive pagination")
    if query is not None and (not isinstance(query, str) or len(query) > 200):
        raise ValueError("invalid archive query")
    if date is not None:
        if not isinstance(date, str) or calendar_date.fromisoformat(date).isoformat() != date:
            raise ValueError("invalid archive date")
    errors, rows = [], []
    entries = sorted(path.name for path in root.iterdir() if RACE_ID.fullmatch(path.name))
    if len(entries) > MAX_RACES:
        _issue(errors, "history", "RACE_SCAN_LIMIT")
        entries = entries[:MAX_RACES]
    for race in entries:
        if date is not None and _date(race) != date:
            continue
        local = []
        try:
            _race_id(race)
            numbers = _versions(root, race, local)
        except (ValueError, OSError):
            numbers = []
            _issue(local, race, "UNREADABLE_OR_UNSAFE_RACE_DIRECTORY")
        card = _optional(root, Path(race) / "racecard.json", local) or {}
        if card and card.get("race_id") != race:
            _issue(local, f"{race}/racecard.json", "RACECARD_IDENTITY_MISMATCH")
            card = {}
        latest = None
        if numbers:
            number = numbers[-1]
            latest = _forecast(_optional(root, Path(race) / f"v{number}.json", local, required=True), race, number, local)
        if latest is None:
            _issue(local, race, "NO_READABLE_NUMBERED_FORECAST")
        row = {"race_id": race, "race_name": (latest or {}).get("race_name", card.get("race_name", race)),
               "date": _date(race), "off_at": (latest or {}).get("off_at", card.get("off_at")),
               "venue": card.get("venue", race.split("-")[2]), "status": "UNVERIFIED" if local else "SAVED_ARCHIVE",
               "versions": [{"version": number} for number in numbers], "latest_version": numbers[-1] if numbers else None,
               "phase": (latest or {}).get("phase", "UNVERIFIED"),
               "forecaster_count": len((latest or {}).get("records", [])), "verification": "NOT_CHECKED", "errors": local}
        needle = (query or "").casefold().strip()
        if not needle or needle in " ".join(str(row.get(key, "")) for key in ("race_id", "race_name", "venue", "date")).casefold():
            rows.append(row)
    rows.reverse()
    return {"races": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset, "errors": errors}


def _token(relative):
    return base64.urlsafe_b64encode(relative.as_posix().encode()).decode().rstrip("=")


def _asset(root, artifact):
    if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
        raise ValueError("invalid saved publication asset")
    recorded = Path(artifact["path"])
    relative = recorded.relative_to(root) if recorded.is_absolute() else recorded
    path = _safe(root, relative, file=True)
    if path.suffix.lower() not in (".pdf", ".png") or type(artifact.get("bytes")) is not int:
        raise ValueError("invalid saved publication asset type")
    size = path.stat().st_size
    if size != artifact["bytes"] or size > MAX_ASSET_BYTES:
        raise ValueError("publication asset size mismatch")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(131072), b""):
            digest.update(chunk)
    if digest.hexdigest() != artifact.get("sha256"):
        raise ValueError("publication asset digest mismatch")
    return {"token": _token(relative), "relative_path": relative.as_posix(), "kind": path.suffix[1:].lower(),
            "bytes": size, "sha256": digest.hexdigest(), "verification": "VERIFIED_SAVED_BYTES"}


def _signed_review(state):
    review = state.get("visual_review")
    pages, artifacts = state.get("pages"), state.get("artifacts")
    if not isinstance(review, dict) or type(pages) is not int or not 1 <= pages <= 256:
        return False
    if (not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip() or
        not isinstance(review.get("note"), str) or not review["note"].strip() or
        not isinstance(review.get("pages"), list) or
        any(type(page) is not int for page in review["pages"]) or review["pages"] != list(range(1, pages + 1)) or
        not isinstance(artifacts, list) or not artifacts or len(artifacts) > 256 or
        any(not isinstance(item, dict) or not isinstance(item.get("sha256"), str) or
            not re.fullmatch(r"[a-f0-9]{64}", item["sha256"]) for item in artifacts) or
        review.get("artifact_sha256s") != [item["sha256"] for item in artifacts]):
        return False
    try:
        instant = datetime.fromisoformat(review["reviewed_at"].replace("Z", "+00:00"))
        published = datetime.fromisoformat(state["published_at"].replace("Z", "+00:00"))
        return instant.utcoffset() is not None and published.utcoffset() is not None
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def _papers(root, race, errors):
    editions = []
    candidates = []
    for namespace in [Path(race), *(Path(branch) / race for branch in PAPER_BRANCHES)]:
        try:
            directory = _safe(root, namespace)
            candidates.extend(sorted(directory.iterdir(), key=lambda path: path.name))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            _issue(errors, namespace, "UNREADABLE_OR_UNSAFE_PAPER_DIRECTORY")
    if len(candidates) > MAX_EDITIONS:
        _issue(errors, race, "PAPER_EDITION_READ_LIMIT")
        candidates = candidates[:MAX_EDITIONS]
    for candidate in candidates:
        if not candidate.is_dir() or candidate.is_symlink():
            if candidate.is_symlink():
                _issue(errors, f"{race}/{candidate.name}", "UNSAFE_PAPER_EDITION")
            continue
        edition_relative = candidate.relative_to(root)
        relative = edition_relative / "publication-state.json"
        state = _optional(root, relative, errors, required=True)
        if state is None:
            continue
        if state.get("race_id") != race:
            _issue(errors, relative, "PUBLICATION_IDENTITY_MISMATCH")
            continue
        if state.get("status") not in ("PUBLISHED", "PROVISIONAL_PUBLISHED") or not state.get("published_at"):
            continue
        edition = _pick(state, ("status", "pages", "published_at", "forecast_saved_at", "forecast_window",
                               "newspaper_window", "pre_day_complete", "scope"))
        edition["edition"] = edition_relative.as_posix()
        edition["verification"] = "SAVED_PUBLICATION_CLAIM"
        if not _signed_review(state):
            _issue(errors, relative, "UNVERIFIED_SAVED_VISUAL_SIGNOFF")
            edition.update(status="UNVERIFIED", saved_status=state["status"], artifacts=[], visual_review=None)
            editions.append(edition)
            continue
        edition["forecast_version"] = None
        edition["forecast_phase"] = "UNVERIFIED"
        # The persisted payload identifies the printed edition, independently
        # of whichever forecast version is selected in the archive viewer.
        input_path = state.get("paper_inputs")
        if isinstance(input_path, str):
            try:
                input_relative = Path(input_path)
                if input_relative.is_absolute():
                    input_relative = input_relative.relative_to(root)
                if not input_relative.is_relative_to(edition_relative):
                    raise ValueError("paper payload belongs to another edition")
                payload = _read(root, input_relative)
                printed = payload.get("forecast")
                if (payload.get("race_id") != race or not isinstance(printed, dict) or printed.get("race_id") != race or
                    (state.get("forecast_saved_at") and printed.get("saved_at") != state["forecast_saved_at"])):
                    raise ValueError("paper payload identity mismatch")
                if payload.get("scope") == "DECLARATIONS_PREVIEW" and printed.get("version") is None:
                    edition["forecast_phase"] = "DECLARATIONS_PREVIEW"
                elif type(printed.get("version")) is int and printed["version"] > 0:
                    edition["forecast_version"] = printed["version"]
                    metadata = printed.get("metadata")
                    edition["forecast_phase"] = metadata.get("phase", "UNVERIFIED") if isinstance(metadata, dict) else "UNVERIFIED"
                else:
                    raise ValueError("paper payload version is missing")
            except (OSError, ValueError, TypeError, RecursionError):
                _issue(errors, relative, "UNVERIFIED_PRINTED_FORECAST_VERSION")
        review = state.get("visual_review")
        edition["visual_review"] = _pick(review, ("reviewer", "reviewed_at", "pages")) if isinstance(review, dict) else None
        edition["artifacts"] = []
        artifacts = state.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            _issue(errors, relative, "NO_SAVED_PUBLICATION_ASSETS")
        else:
            for artifact in artifacts[:256]:
                try:
                    item = _asset(root, artifact)
                    if not Path(item["relative_path"]).is_relative_to(edition_relative):
                        raise ValueError("publication asset belongs to another edition")
                    edition["artifacts"].append(item)
                except (OSError, ValueError, TypeError):
                    _issue(errors, relative, "UNVERIFIED_PUBLICATION_ASSET")
        editions.append(edition)
    return editions


def _saved_records(root, race, pattern, fields, errors):
    result = []
    directory = _safe(root, race)
    paths = sorted(directory.glob(pattern))
    if len(paths) > 256:
        _issue(errors, race, "POSTRACE_READ_LIMIT")
    for path in paths[:256]:
        value = _optional(root, Path(race) / path.name, errors, required=True)
        if value is None:
            continue
        if value.get("race_id") != race:
            _issue(errors, f"{race}/{path.name}", "POSTRACE_IDENTITY_MISMATCH")
            continue
        row = _pick(value, fields)
        row["verification"] = "SAVED_CLAIM_ONLY"
        row["record_name"] = path.name
        result.append(row)
    return result


def _postrace_name_metadata(record, forecasts):
    """Match saved display metadata only; never validate or rewrite a record."""
    result = {"forecast_display_names": {}, "forecast_name_binding": "UNVERIFIED"}
    version = record.get("forecast_version")
    if type(version) is not int or version < 1:
        return result
    forecast = forecasts.get(version)
    if forecast is None:
        return result
    recorded_hash, forecast_hash = record.get("forecast_sha256"), forecast.get("content_sha256")
    if (not isinstance(recorded_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", recorded_hash) or
            not isinstance(forecast_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", forecast_hash) or
            recorded_hash != forecast_hash):
        return result
    result["forecast_display_names"] = {
        row["forecaster_id"]: row["display_name"] for row in forecast["records"]
        if isinstance(row.get("forecaster_id"), str) and row["forecaster_id"].strip() and
        isinstance(row.get("display_name"), str) and row["display_name"].strip()}
    result["forecast_name_binding"] = "MATCHED_SAVED_FORECAST_METADATA"
    return result


def race_detail(history, papers, race_id, version=None):
    """Read an explicit saved version, keeping the v2 FINAL separately visible."""
    race = _race_id(race_id)
    if version is not None and (type(version) is not int or version < 1):
        raise ValueError("invalid forecast version")
    root, paper_root = _root(history), _root(papers)
    errors = []
    numbers = _versions(root, race, errors)
    if version is not None and version not in numbers:
        raise ValueError("saved forecast version does not exist")
    selected = version if version is not None else numbers[-1] if numbers else None
    forecasts = {}
    for number in numbers:
        value = _forecast(_optional(root, Path(race) / f"v{number}.json", errors, required=True), race, number, errors)
        if value is not None:
            forecasts[number] = value
    forecast = forecasts.get(selected)
    card = _selected_card(root, race, forecast, errors)
    safe_card = _pick(card, ("schema", "authority", "race_id", "race_name", "race_date", "venue", "race_no", "off_at",
                             "captured_at", "official_url", "course", "track_condition", "source_verified", "source_verification",
                             "source_sha256")) if card else None
    if safe_card is not None:
        safe_card["binding"] = "MATCHED_SAVED_SOURCE_METADATA"
        runners = card.get("runners", [])
        safe_card["runners"] = [_pick(row, ("horse_no", "horse_name", "frame_no", "jockey_name", "trainer_name", "carried_weight",
                                                  "body_weight", "win_odds", "status")) for row in runners if isinstance(row, dict)] if isinstance(runners, list) else []
    meeting = _optional(root, Path(race) / "roundtable-v1.json", errors, required=True)
    if meeting and meeting.get("race_id") != race:
        _issue(errors, f"{race}/roundtable-v1.json", "ROUNDTABLE_IDENTITY_MISMATCH")
        meeting = None
    if meeting:
        meeting = _pick(meeting, ("schema", "race_id", "mode", "opened_at", "recorded_at", "topics"))
        meeting["verification"] = "NOT_CHECKED"
    latest = forecasts.get(numbers[-1]) if numbers else None
    final = forecasts.get(2)
    if final and final.get("phase") != "FINAL":
        _issue(errors, f"{race}/v2.json", "SAVED_V2_IS_NOT_FINAL")
        final = None
    if forecast is None:
        _issue(errors, race, "SELECTED_FORECAST_UNREADABLE")
    settlements = _saved_records(root, race, "settlement*.json", ("schema", "race_id", "forecast_version", "forecast_sha256",
         "forecast_saved_at", "settled_at", "summary", "result_published_at", "raw_source_verified", "result_time_basis"), errors)
    reviews = _saved_records(root, race, "post-race-review*.json", ("schema", "race_id", "forecast_version", "forecast_sha256",
         "result_source_sha256", "result_normalization_version", "reviewed_at", "forecasters"), errors)
    for record in settlements + reviews:
        record.update(_postrace_name_metadata(record, forecasts))
    publications = _papers(paper_root, race, errors)
    basis = forecast or card or {}
    return {"race_id": race, "race_name": basis.get("race_name", race), "date": _date(race), "off_at": basis.get("off_at"),
            "card": safe_card, "versions": [_version_summary(forecasts[number]) if number in forecasts else
                {"version": number, "status": "UNVERIFIED"} for number in numbers],
            "selected_version": selected, "forecast": forecast, "latest_forecast": latest, "final_forecast": final,
            "roundtable": meeting, "settlements": settlements, "reviews": reviews, "papers": publications,
            "verification": {"saved_contract": "NOT_CHECKED", "official_source": "SAVED_CLAIM_ONLY"}, "errors": errors}


def resolve_asset(papers, token):
    """Resolve only hash-matching assets listed by a saved published edition."""
    root = _root(papers)
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", token):
        raise ValueError("invalid publication asset token")
    try:
        relative = Path(base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True).decode("utf-8"))
        if _token(relative) != token or len(relative.parts) < 3:
            raise ValueError("noncanonical asset token")
        race_part = 1 if relative.parts[0] in PAPER_BRANCHES else 0
        race = _race_id(relative.parts[race_part])
        _safe(root, relative, file=True)
        editions = _papers(root, race, [])
        if not any(asset["token"] == token for edition in editions for asset in edition["artifacts"]):
            raise ValueError("asset is not a verified saved publication")
        return _safe(root, relative, file=True)
    except (OSError, ValueError, UnicodeError) as error:
        raise ValueError("invalid or unverified publication asset") from error
