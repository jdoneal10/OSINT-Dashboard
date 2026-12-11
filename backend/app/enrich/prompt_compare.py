"""Prompt comparison (the ADR 0014 procedure): run the current extraction prompt over a fixed
document set three times and compare the runs with another prompt version's runs.

Nothing is stored in the core tables; each run is a JSON-lines file in
``data/raw/prompt_compare/<name>/<tag>-run<k>.jsonl`` (gitignored), and API calls are logged
under the stage ``extract-compare``. Run the old prompt first, change the prompt, then run
the new one and compare.

    uv run python -m app.enrich.prompt_compare set extract-v16 [--seizures 60] [--air-cash 40]
    uv run python -m app.enrich.prompt_compare run extract-v16 v15 [--runs 3]
    uv run python -m app.enrich.prompt_compare compare extract-v16 v15 v16
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from sqlalchemy import Text, cast, func, select

from app.core.config import get_settings
from app.db.models import Document, Label, Seizure, seizure_documents
from app.db.session import session_factory
from app.enrich import extract
from app.enrich.llm.client import Gateway, Provenance
from app.enrich.llm.pricing import HAIKU

# Seizure documents worth comparing for the smuggling-method fields (extract-v16): the text
# names a conveyance or a concealment. Postgres regex, case-insensitive.
METHOD_TEXT = (
    r"(t[uú]nel|tunnel|semisumergible|semi-?submersible|lancha|embarcaci[oó]n|buque|vessel"
    r"|tractocami[oó]n|tr[aá]iler|tractor-?trailer|cami[oó]n|truck|autob[uú]s|\mbus\M"
    r"|paqueter[ií]a|mensajer[ií]a|parcel|doble fondo|compartimento|compartment|oculto"
    r"|escondid|hidden|concealed|avioneta|aeronave|ultraligero|ultralight|dron|drone"
    r"|ferrocarril|\mtren\M|contenedor|container|mochila|backpack)"
)

# Seizure documents about commercial air or cash (extract-v17): airports, flights, baggage,
# air cargo, or seized currency.
AIR_CASH_TEXT = (
    r"(aeropuerto|airport|\mAICM\M|\mAIFA\M|vuelo|flight|equipaje|luggage|baggage|maleta"
    r"|carga a[eé]rea|air cargo|aerol[ií]nea|airline|efectivo|d[oó]lares|dollars|divisas"
    r"|moneda extranjera|currency)"
)


class CompareGateway(Gateway):
    """The production gateway, except that failed outputs are not quarantined: a comparison
    records them in its run files, and the quarantine queue is for pipeline documents."""

    def quarantine(self, *_args: Any, **_kwargs: Any) -> int:
        return 0


def _dir(name: str) -> Path:
    path = get_settings().raw_dir / "prompt_compare" / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _seizure_docs(text_pattern: str, exclude: set[int], limit: int) -> list[int]:
    """A fixed sample (by md5 of the id) of extracted seizure documents matching a pattern."""
    with session_factory()() as session:
        text = func.coalesce(Document.title, "") + " " + func.coalesce(Document.original_text, "")
        return list(
            session.scalars(
                select(Document.id)
                .join(seizure_documents, seizure_documents.c.document_id == Document.id)
                .join(Seizure, Seizure.id == seizure_documents.c.seizure_id)
                .where(Document.pipeline_status == "extracted")
                .where(text.op("~*")(text_pattern))
                .where(Document.id.not_in(exclude))
                .group_by(Document.id)
                .order_by(func.md5(cast(Document.id, Text)))
                .limit(limit)
            )
        )


def build_set(name: str, seizures: int = 60, air_cash: int = 0) -> dict[str, list[int]]:
    """Documents with record labels plus fixed samples of seizure documents naming a method
    and, when ``air_cash`` is set, about commercial air or cash."""
    path = _dir(name) / "set.json"
    if path.exists():
        loaded: dict[str, list[int]] = json.loads(path.read_text())
        return loaded
    with session_factory()() as session:
        labeled = sorted(
            session.scalars(
                select(Label.document_id)
                .where(Label.target_table.in_(("events", "seizures")))
                .distinct()
            )
        )
    method_docs = _seizure_docs(METHOD_TEXT, set(labeled), seizures)
    doc_set = {"labeled": labeled, "seizure_methods": method_docs}
    if air_cash:
        doc_set["air_and_cash"] = _seizure_docs(
            AIR_CASH_TEXT, set(labeled) | set(method_docs), air_cash
        )
    path.write_text(json.dumps(doc_set, indent=1))
    return doc_set


def summarize(doc_id: int, parsed: extract.Extraction | None) -> dict[str, Any]:
    if parsed is None:
        return {"doc": doc_id, "ok": False}
    return {
        "doc": doc_id,
        "ok": True,
        "relevant": parsed.relevant,
        "events": len(parsed.events),
        "seizures": len(parsed.seizures),
        "persons": len(parsed.persons),
        "methods": [
            {
                "substance": s.substance,
                "conveyance": getattr(s, "conveyance", None),
                "concealment": getattr(s, "concealment", None),
                "currency": getattr(s, "currency", None),
            }
            for s in parsed.seizures
        ],
    }


def run(name: str, tag: str, runs: int = 3, workers: int = 6) -> None:
    doc_set = build_set(name)
    ids = sorted({i for group in doc_set.values() for i in group})
    gateway = CompareGateway()
    with session_factory()() as session:
        system = extract.build_system(session)
        users = {i: extract._item(session, i).user for i in ids}

    def one(doc_id: int) -> dict[str, Any]:
        result = gateway.call(
            stage="extract-compare",
            model=HAIKU,
            prompt_version=extract.PROMPT_VERSION,
            system=system,
            user=users[doc_id],
            output_model=extract.Extraction,
            provenance=Provenance(document_ids=(doc_id,)),
            max_tokens=extract.MAX_TOKENS,
            effort=extract.EFFORT,
        )
        return summarize(doc_id, result.parsed if result.ok else None)

    for k in range(1, runs + 1):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(one, ids))
        out = _dir(name) / f"{tag}-run{k}.jsonl"
        out.write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(f"{tag} run {k}: {sum(r['ok'] for r in rows)}/{len(rows)} valid -> {out.name}")


def _load(name: str, tag: str) -> list[dict[int, dict[str, Any]]]:
    return [
        {r["doc"]: r for r in map(json.loads, p.read_text().splitlines())}
        for p in sorted(_dir(name).glob(f"{tag}-run*.jsonl"))
    ]


def compare(name: str, old: str, new: str) -> dict[str, Any]:
    a_runs, b_runs = _load(name, old), _load(name, new)
    doc_set = build_set(name)
    ids = sorted({i for group in doc_set.values() for i in group})
    valid = [i for i in ids if all(r.get(i, {}).get("ok") for r in a_runs + b_runs)]

    def total(runs: list[dict[int, dict[str, Any]]], key: str) -> float:
        return statistics.fmean(sum(r[i][key] for i in valid) for r in runs)

    def relevant(runs: list[dict[int, dict[str, Any]]], i: int) -> bool:
        return bool(sum(r[i]["relevant"] for r in runs) * 2 > len(runs))

    flips = [i for i in valid if relevant(a_runs, i) != relevant(b_runs, i)]
    conveyance: Counter[str] = Counter()
    concealment: Counter[str] = Counter()
    stable = changed = 0
    method_ids = set(doc_set.get("seizure_methods", [])) | set(doc_set.get("air_and_cash", []))
    air_cash_ids = set(doc_set.get("air_and_cash", []))
    air_conveyance: dict[str, Counter[str]] = {old: Counter(), new: Counter()}
    cash = {old: [0, 0], new: [0, 0]}  # [cash seizures, with a currency], run 1
    for i in valid:
        per_run = [tuple(sorted(str(m["conveyance"]) for m in r[i]["methods"])) for r in b_runs]
        if i in method_ids and per_run[0]:
            stable += len(set(per_run)) == 1
            changed += len(set(per_run)) > 1
        for m in b_runs[0][i]["methods"]:
            conveyance[str(m["conveyance"])] += 1
            concealment[str(m["concealment"])] += 1
        for tag, runs in ((old, a_runs), (new, b_runs)):
            for m in runs[0][i]["methods"]:
                if i in air_cash_ids:
                    air_conveyance[tag][str(m["conveyance"])] += 1
                if str(m["substance"]).lower() == "cash":
                    cash[tag][0] += 1
                    cash[tag][1] += bool(m.get("currency"))
    report = {
        "documents": len(ids),
        "valid_in_every_run": len(valid),
        f"events_{old}": total(a_runs, "events"),
        f"events_{new}": total(b_runs, "events"),
        f"seizures_{old}": total(a_runs, "seizures"),
        f"seizures_{new}": total(b_runs, "seizures"),
        "relevance_flips": flips,
        "conveyance_run1": dict(conveyance.most_common()),
        "concealment_run1": dict(concealment.most_common()),
        "method_docs_same_conveyance_all_runs": stable,
        "method_docs_conveyance_changed": changed,
        "air_and_cash_conveyance_run1": {
            t: dict(c.most_common()) for t, c in air_conveyance.items()
        },
        "cash_seizures_with_currency_run1": {t: f"{c[1]}/{c[0]}" for t, c in cash.items()},
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.enrich.prompt_compare")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("set")
    s.add_argument("name")
    s.add_argument("--seizures", type=int, default=60)
    s.add_argument("--air-cash", type=int, default=0)
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("tag")
    r.add_argument("--runs", type=int, default=3)
    c = sub.add_parser("compare")
    c.add_argument("name")
    c.add_argument("old")
    c.add_argument("new")
    args = parser.parse_args(argv)
    if args.command == "set":
        doc_set = build_set(args.name, args.seizures, args.air_cash)
        print({k: len(v) for k, v in doc_set.items()})
    elif args.command == "run":
        run(args.name, args.tag, args.runs)
    else:
        print(json.dumps(compare(args.name, args.old, args.new), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
