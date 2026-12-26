"""Runs on the selected host. Read projections in a snapshot. Only T3 writes."""

import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

DB = Path.home() / ".t3/userdata/statev2.sqlite"
VISIBLE = """coalesce(json_extract(t.payload_json,'$.lineage.relationshipToParent'),'')!='subagent'
 and json_extract(t.payload_json,'$.lineage.sideChat') is null"""
THREADS = f"""
select t.thread_id,t.title,t.project_id,p.title,t.updated_at,
 json_extract(t.payload_json,'$.settledAt') is not null or
 coalesce(json_extract(t.payload_json,'$.settledOverride')='settled',0),
 (select status from orchestration_v2_projection_runs r where r.thread_id=t.thread_id
  order by ordinal desc limit 1),
 (select kind from orchestration_v2_projection_runtime_requests q
  where q.thread_id=t.thread_id and q.status='pending' limit 1)
from orchestration_v2_projection_threads t join projection_projects p using(project_id)
where t.archived_at is null and t.deleted_at is null and {VISIBLE}
and p.deleted_at is null and p.archived_at is null
"""
PAGE = 30


def label(row):
    if row[7]:
        return "Waiting"
    if row[6] in ("starting", "running", "waiting", "queued", "preparing"):
        return "Busy"
    if row[5]:
        return "Settled"
    if row[6] == "completed":
        return "Finished"
    return (row[6] or "Ready").capitalize()


def command(action, ident, text):
    if not text.strip() or len(text) > 8192:
        raise ValueError("Enter 1 to 8192 characters")
    binary = shutil.which("t3") or str(Path.home() / ".local/bin/t3")
    args = [binary, "thread", action, ident, "-", "--json"]
    if action == "start":
        args.append("--generate-title")
    result = subprocess.run(
        args, input=text, capture_output=True, text=True, timeout=35, check=False
    )
    if result.returncode:
        raise ValueError(
            "T3 could not confirm delivery. Check the thread before retrying."
        )
    if action == "send":
        return [ident]
    data = json.loads(result.stdout)
    return [data if isinstance(data, str) else (data.get("thread") or data)["threadId"]]


def request(db, op, ident="", page=0, text=""):
    db.execute("begin")
    if op == "projects":
        return [
            [i, t, str(n) + " threads"]
            for i, t, n in db.execute(f"""
          select p.project_id,p.title,count(t.thread_id) from projection_projects p
          left join orchestration_v2_projection_threads t on t.project_id=p.project_id
          and t.archived_at is null and t.deleted_at is null and {VISIBLE}
          where p.deleted_at is null and p.archived_at is null
          group by p.project_id order by max(t.updated_at) desc,p.title""")
        ]
    if op == "start":
        match = db.execute(
            "select 1 from projection_projects where project_id=? and deleted_at is null and archived_at is null",
            (ident,),
        ).fetchone()
        if match:
            db.rollback()
            return command(op, ident, text)
    if op in ("send", "read"):
        row = db.execute(THREADS + " and t.thread_id=?", (ident,)).fetchone()
        if row and op == "send":
            db.rollback()
            return command(op, ident, text)
        if row:
            # Page through conversation text in bounded chunks, newest first.
            chunks = []
            if row[7]:
                item = db.execute(
                    """
                    select i.payload_json from orchestration_v2_projection_turn_items i
                    join orchestration_v2_projection_runtime_requests q
                      on q.thread_id=i.thread_id and q.runtime_request_id=json_extract(i.payload_json,'$.requestId')
                    where i.thread_id=? and i.type='user_input_request' and q.status='pending'
                    order by i.updated_at desc limit 1""",
                    (ident,),
                ).fetchone()
                if item:
                    questions = json.loads(item[0]).get("questions", [])
                    lines = []
                    for q in questions:
                        lines.append(q.get("question", ""))
                        lines.extend(
                            "- " + opt["label"] for opt in q.get("options") or []
                        )
                    chunks.append(
                        ["assistant", "Waiting for input", "\n".join(lines)[:5000]]
                    )
                else:
                    chunks.append(
                        [
                            "assistant",
                            "Waiting",
                            "Check T3 Code for a pending " + row[7] + " request.",
                        ]
                    )
            for role, body, created in db.execute(
                """
              select role,json_extract(payload_json,'$.text'),created_at
              from orchestration_v2_projection_messages where thread_id=? and role in ('user','assistant')
              order by created_at desc,rowid desc""",
                (ident,),
            ):
                if not body or not body.strip():
                    continue
                for end in range(len(body), 0, -5000):
                    chunks.append(
                        [
                            role,
                            created[:16].replace("T", " ") + " UTC",
                            body[max(0, end - 5000) : end],
                        ]
                    )
                if len(chunks) > (page + 1) * 8:
                    break
            return [
                [row[0], row[1], label(row)],
                *reversed(chunks[page * 8 : page * 8 + 8]),
                ["page", str(page), str(int(len(chunks) > (page + 1) * 8))],
            ]
    if op in ("active", "busy", "finished", "settled", "all", "waiting"):
        rows = db.execute(
            THREADS
            + (" and t.project_id=?" if ident else "")
            + " order by t.updated_at desc,t.thread_id",
            (ident,) if ident else (),
        )
        items = []
        for r in rows:
            status = label(r)
            if op == "active" and status == "Settled":
                continue
            if op not in ("active", "all") and status.lower() != op:
                continue
            items.append([r[0], r[1], status + "  /  " + r[3] + "  /  " + r[4][:10]])
            if len(items) > (page + 1) * PAGE:
                break
        return items[page * PAGE : (page + 1) * PAGE] + [
            ["page", str(page), str(int(len(items) > (page + 1) * PAGE))]
        ]
    raise ValueError("Unknown action or unavailable project/thread. Refresh the list.")


if __name__ == "__main__":
    try:
        with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as db:
            print(json.dumps(request(db, *json.load(sys.stdin))))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)[:180]}))
