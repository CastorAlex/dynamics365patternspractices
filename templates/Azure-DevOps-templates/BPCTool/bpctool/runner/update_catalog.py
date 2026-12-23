"""Review and apply selected field changes to previously imported catalog items."""
import argparse
import json
import os
import re
from getpass import getpass
from pathlib import Path

from app.ado_client import AdoClient
from app.catalog_changes import (
    MICROSOFT_ID, SEQUENCE_ID, TEAM_OWNED_FIELDS, compare_with_azure_devops,
)
from app.catalog_import import load_catalog_drafts, split_retired_drafts
from app.catalog_runtime import read_id_map_rows
from app.catalog_validate import prevalidate_catalog_drafts
from app.excel_ir import build_ir
from app.mapping import build_mapping_from_ir


def plan(client, project, drafts, rows, mapping, selected):
    protected = TEAM_OWNED_FIELDS | {MICROSOFT_ID.lower(), SEQUENCE_ID.lower()}
    for ref in selected:
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]*", ref)
                or ref.lower() in protected
                or (ref.lower().startswith("system.") and ref not in {"System.Title", "System.Description"})):
            raise ValueError(f"Protected or invalid field: {ref}")
    ids = {}
    seen = set()
    for row in rows:
        key = row["Key"].strip()
        wid = int(row["WorkItemId"])
        if not key or wid <= 0 or key in ids or wid in seen:
            raise ValueError("Invalid or duplicate ID mapping")
        ids[key] = wid
        seen.add(wid)
    matched = {d.key: d for d in drafts if d.key in ids}
    if not matched:
        raise ValueError("No catalog keys match the supplied ID map")
    if not selected <= {ref for d in matched.values() for ref in d.fields}:
        raise ValueError("Requested field absent from matched rows")
    live = {}
    wanted = [ids[key] for key in matched]
    for i in range(0, len(wanted), 200):
        for item in client.get_work_items_batch(project, wanted[i:i + 200]):
            live[item["id"]] = {"System.Rev": item.get("rev"), **item["fields"]}
    for key, draft in matched.items():
        fields = live.get(ids[key], {})
        mid = str(draft.fields.get(MICROSOFT_ID) or "").strip()
        if (not mid or mid != str(fields.get(MICROSOFT_ID) or "").strip()
                or fields.get("System.TeamProject") != project
                or fields.get("System.WorkItemType") != draft.work_item_type
                or not fields.get("System.Rev")):
            raise ValueError(f"Unverified project, type, revision or Microsoft ID for {key}")
    changes = compare_with_azure_devops(
        client, list(matched.values()), rows, mapping, project=project,
        label_for=str, emit=lambda *_: None, items=live, complete_workbook=False,
    )
    updates = {}
    for change in changes:
        ref = change.field_ref
        if change.kind != "field_changed" or ref not in selected:
            continue
        draft = matched[change.key]
        wid = ids[change.key]
        fields = live[wid]
        entry = updates.setdefault(str(wid), {
            "key": change.key, "revision": fields["System.Rev"], "fields": {},
        })
        entry["fields"][ref] = {
            "before": fields.get(ref), "after": draft.fields[ref],
            "markdown": ref in draft.markdown_format_fields,
        }
    return {"organization": client.organization_url, "project": project,
            "unmapped": sorted(d.key for d in drafts if d.key not in ids), "updates": updates}


def apply(client, current, reviewed):
    if current != reviewed:
        raise ValueError("Plan changed. Generate and review a fresh preview.")
    for wid, entry in current["updates"].items():
        ops = [{"op": "test", "path": "/rev", "value": entry["revision"]}]
        for ref, change in entry["fields"].items():
            if change["markdown"]:
                ops.append({"op": "add", "path": f"/multilineFieldsFormat/{ref}", "value": "Markdown"})
            ops.append({"op": "add", "path": f"/fields/{ref}", "value": change["after"]})
        client.patch(f"/_apis/wit/workitems/{wid}", ops, project=current["project"],
                     content_type="application/json-patch+json")
        print(f"Updated #{wid}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--id-map", type=Path, required=True)
    parser.add_argument("--field", action="append", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", type=Path)
    mode.add_argument("--apply", type=Path)
    args = parser.parse_args()
    ir = build_ir(str(args.template.resolve()), project_name=args.project)
    mapping = build_mapping_from_ir(ir)
    drafts, _ = split_retired_drafts(load_catalog_drafts(args.catalog, mapping))
    pre = prevalidate_catalog_drafts(drafts, ir, mapping, sanitize=False, project=args.project)
    if pre.issues:
        raise ValueError(f"Resolve catalog validation issues before updating: {pre.issues[:3]}")
    client = AdoClient(args.org, os.getenv("BPC_ADO_PAT") or getpass("PAT: "))
    current = plan(client, args.project, drafts, read_id_map_rows(args.id_map), mapping, set(args.field))
    if args.preview:
        with args.preview.open("x", encoding="utf-8") as file:
            json.dump(current, file, indent=2, ensure_ascii=False)
        print(f"{len(current['updates'])} updates. Review {args.preview} before applying.")
    else:
        apply(client, current, json.loads(args.apply.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
