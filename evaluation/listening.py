# SPDX-License-Identifier: GPL-3.0-only
"""Summarize separate listening forms against the exact audio and briefs heard."""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Score = Annotated[int, Field(strict=True, ge=1, le=5)]
DIMENSIONS = ("brief", "style", "continuity", "audio")


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    audio_sha256: str
    manifest_sha256: str
    gain_db: float
    brief: Score | None = None
    style: Score | None = None
    continuity: Score | None = None
    audio: Score | None = None
    note: str = ""


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ratings: list[Rating] = Field(min_length=1)


def aggregate(report: dict, forms: list[Form]) -> dict:
    samples = {
        row["id"]: (suite["manifest_sha256"], row) for suite in report["suites"] for row in suite["cases"]
    }
    groups = defaultdict(list)
    for index, form in enumerate(forms, 1):
        seen = set()
        for rating in form.ratings:
            if rating.id not in samples or rating.id in seen:
                raise ValueError(f"Unknown or duplicate sample {rating.id} in form {index}")
            seen.add(rating.id)
            manifest_hash, row = samples[rating.id]
            if (
                rating.manifest_sha256 != manifest_hash
                or rating.audio_sha256 != row.get("audio_sha256")
                or rating.gain_db not in (0, row.get("listening", {}).get("gain_db"))
            ):
                raise ValueError(f"Wrong brief, recording or gain for {rating.id} in form {index}")
            groups[rating.id, rating.gain_db].append(rating)

    summaries = []
    for (sample, gain), ratings in groups.items():
        scores = {}
        for name in DIMENSIONS:
            values = [getattr(r, name) for r in ratings if getattr(r, name) is not None]
            if values:
                scores[name] = {
                    "n": len(values),
                    "median": statistics.median(values),
                    "mean": round(statistics.mean(values), 2),
                    "counts": dict(Counter(values)),
                }
        summaries.append(
            {
                "id": sample,
                "gain_db": gain,
                "audio_sha256": ratings[0].audio_sha256,
                "manifest_sha256": ratings[0].manifest_sha256,
                "scores": scores,
                "notes": [r.note for r in ratings if r.note.strip()],
            }
        )
    return {
        "forms": len(forms),
        "groups": summaries,
        "unrated": sorted(set(samples) - {key[0] for key in groups}),
    }


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: Literal["gate", "pitch", "bass", "onset", "accent", "reply", "same"]
    difference: Literal["yes", "no", "unclear"] | None = None
    original_side: Literal["A", "B"]
    played: list[Literal["statement", "A", "B"]]
    answers: dict[Literal["preference", "continuity", "development"], Literal["A", "B", "tie", "unclear"]]
    note: str


class Ballot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    study: str
    session: UUID
    trials: list[Trial]


def preferences(report: dict, forms: list[Ballot]) -> dict:
    """Decode randomized sides. A trial is one repeated observation within a session."""
    sessions = set()
    comparisons = {
        (r["id"], k): t
        for r in report["rows"]
        if r.get("clips")
        for k, t in r["takes"].items()
        if k != "original"
    }
    decisions = report.get("protocol") == 2
    expected = set(comparisons)
    controls = {}
    if decisions:
        controls = {r["id"]: Counter() for r in report["rows"] if r.get("clips")}
        expected.update((name, "same") for name in controls)
    counts = defaultdict(lambda: defaultdict(Counter))
    by_edit = defaultdict(lambda: defaultdict(Counter))
    alignment = defaultdict(lambda: defaultdict(Counter))
    notes = []
    for form in forms:
        if form.study != report["study"] or form.session in sessions:
            raise ValueError("Wrong study or duplicate listening session")
        sessions.add(form.session)
        pairs = [(t.id, t.kind) for t in form.trials]
        if len(pairs) != len(expected) or set(pairs) != expected:
            raise ValueError("Missing, duplicate or unknown comparison")
        for trial in form.trials:
            if (trial.answers or trial.difference) and set(trial.played) != {"statement", "A", "B"}:
                raise ValueError("An answered comparison requires all three excerpts")
            if trial.difference and not decisions:
                raise ValueError("This study did not ask about differences")
            if trial.note.strip():
                notes.append(
                    {
                        "id": trial.id,
                        "kind": trial.kind,
                        "note": trial.note,
                        "original_side": trial.original_side,
                    }
                )
            if trial.kind == "same":
                controls[trial.id][trial.difference or "skipped"] += 1
                continue
            if decisions:
                counts[trial.id, trial.kind]["difference"][trial.difference or "skipped"] += 1
                by_edit[trial.kind]["difference"][trial.difference or "skipped"] += 1
            for question in ("preference", "continuity", "development"):
                answer = trial.answers.get(question, "skipped")
                if question != "preference":
                    preference = trial.answers.get("preference")
                    link = "undecided_or_skipped"
                    if preference in ("A", "B") and answer in ("A", "B"):
                        link = "same_side" if preference == answer else "opposite_sides"
                    alignment[trial.kind][question][link] += 1
                if answer in ("A", "B"):
                    answer = "original" if answer == trial.original_side else "edit"
                counts[trial.id, trial.kind][question][answer] += 1
                by_edit[trial.kind][question][answer] += 1
                if question == "preference" and trial.difference == "yes":
                    counts[trial.id, trial.kind]["preference_if_heard"][answer] += 1
                    by_edit[trial.kind]["preference_if_heard"][answer] += 1
    pairs = [
        {
            "id": name,
            "kind": kind,
            "outcomes": counts[name, kind],
            "changed_notes": data["changed_notes"],
            "residual_db": data["residual_db"],
            "gap_q": data["analysis"]["return"]["silent_q"],
        }
        for (name, kind), data in comparisons.items()
    ]
    return {
        "study": report["study"],
        "sessions": len(sessions),
        **({"identical_pairs": controls} if decisions else {}),
        "by_edit": by_edit,
        "agreement_with_preference": alignment,
        "comparisons": pairs,
        "notes": notes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="results.json for ratings or study.json for paired trials")
    parser.add_argument("forms", nargs="+", type=Path, help="One exported form per listener")
    args = parser.parse_args()
    paths = [path.resolve() for path in args.forms]
    if len(set(paths)) != len(paths):
        parser.error("Supply each form only once")
    results = json.loads(args.report.read_text(encoding="utf-8"))
    if "study" in results:
        data = preferences(results, [Ballot.model_validate_json(p.read_bytes()) for p in paths])
        out = args.report.with_name("preferences.json")
    else:
        data = aggregate(results, [Form.model_validate_json(p.read_bytes()) for p in paths])
        out = args.report.with_name("listening.json")
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
