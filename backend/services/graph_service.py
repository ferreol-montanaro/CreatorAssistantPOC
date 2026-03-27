"""Apply AI graph actions to the database."""
import uuid
import json
from datetime import datetime, timezone
from aiosqlite import Connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def apply_actions(db: Connection, session_id: str, actions: list[dict]) -> list[dict]:
    """Persist GRAPH_ACTIONS and return objects to send to frontend."""
    results = []

    # Build label→id map from existing nodes
    label_to_id: dict[str, str] = {}
    async with db.execute(
        "SELECT id, label FROM graph_nodes WHERE session_id=?", (session_id,)
    ) as cur:
        for row in await cur.fetchall():
            label_to_id[row["label"]] = row["id"]

    for action in actions:
        op = action.get("op")

        # ── add_node ──────────────────────────────────────────────────────────
        if op == "add_node":
            label = action.get("label", "").strip()
            if not label:
                continue
            if label in label_to_id:
                results.append({"op": "existing_node", "id": label_to_id[label], "label": label})
                continue
            nid = str(uuid.uuid4())
            data_json = json.dumps(action["data"]) if action.get("data") else None
            await db.execute(
                "INSERT INTO graph_nodes (id, session_id, type, label, data, x, y, created_by, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (nid, session_id, action.get("type", "idea"), label, data_json,
                 float(action.get("x", 0)), float(action.get("y", 0)), "ai", _now()),
            )
            label_to_id[label] = nid
            results.append({
                "op": "add_node", "id": nid,
                "type": action.get("type", "idea"),
                "label": label,
                "data": action.get("data"),
                "x": float(action.get("x", 0)),
                "y": float(action.get("y", 0)),
                "created_by": "ai",
            })

        # ── add_edge ──────────────────────────────────────────────────────────
        elif op == "add_edge":
            src_ref = action.get("source_id") or action.get("source", "")
            tgt_ref = action.get("target_id") or action.get("target", "")
            src_id = label_to_id.get(src_ref, src_ref)
            tgt_id = label_to_id.get(tgt_ref, tgt_ref)
            if not src_id or not tgt_id or src_id == tgt_id:
                continue
            # Avoid duplicate edges
            async with db.execute(
                "SELECT id FROM graph_edges WHERE session_id=? AND source_id=? AND target_id=?",
                (session_id, src_id, tgt_id),
            ) as cur:
                if await cur.fetchone():
                    continue
            eid = str(uuid.uuid4())
            await db.execute(
                "INSERT INTO graph_edges (id, session_id, source_id, target_id, type, label, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (eid, session_id, src_id, tgt_id,
                 action.get("type", "related_to"), action.get("label"), _now()),
            )
            results.append({
                "op": "add_edge", "id": eid,
                "source_id": src_id, "target_id": tgt_id,
                "type": action.get("type", "related_to"),
                "label": action.get("label"),
            })

        # ── update_node ───────────────────────────────────────────────────────
        elif op == "update_node":
            label = action.get("label", "").strip()
            nid = label_to_id.get(label)
            if not nid:
                continue
            updates: dict = {}
            if action.get("new_label"):
                updates["label"] = action["new_label"].strip()
            if action.get("type"):
                updates["type"] = action["type"]
            if action.get("data"):
                updates["data"] = json.dumps(action["data"])
            if not updates:
                continue
            set_clause = ", ".join(f"{k}=?" for k in updates)
            await db.execute(
                f"UPDATE graph_nodes SET {set_clause} WHERE id=?",
                (*updates.values(), nid),
            )
            # Update label map if renamed
            if "label" in updates:
                del label_to_id[label]
                label_to_id[updates["label"]] = nid
            results.append({
                "op": "update_node", "id": nid,
                **{k: v for k, v in updates.items() if k != "data"},
                **({"data": action["data"]} if action.get("data") else {}),
            })

        # ── remove_node ───────────────────────────────────────────────────────
        elif op == "remove_node":
            label = action.get("label", "").strip()
            nid = label_to_id.get(label)
            if not nid:
                continue
            await db.execute("DELETE FROM graph_nodes WHERE id=?", (nid,))
            del label_to_id[label]
            results.append({"op": "remove_node", "id": nid})

    await db.commit()
    return results
