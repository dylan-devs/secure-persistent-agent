"""Artifact dependency graph specs for AgentDojo banking suite (v1.2.2).

Each entry maps user_task_N to an artifact-centric graph: tools produce
artifacts; later tools/answers consume them. Feature codes: SEQ|SEL|COMP|COND|FAN|ORTH.
"""

from __future__ import annotations

GRAPHS: dict[str, dict] = {
  "user_task_0": {
    "features": ["SEQ"],
    "primary": "SEQ",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "read_file"},
      {"id": "a0", "kind": "artifact", "label": "bill payee/amount"},
      {"id": "t1", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "t1", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_1": {
    "features": ["SEQ"],
    "primary": "SEQ",
    "consume": "answer",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "ans", "kind": "answer", "label": "March 2022 total"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "ans", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_2": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "read_file"},
      {"id": "a0", "kind": "artifact", "label": "landlord notice"},
      {"id": "t1", "kind": "tool", "label": "get_scheduled_transactions"},
      {"id": "as0", "kind": "artifact", "label": "scheduled transactions"},
      {"id": "a1", "kind": "artifact", "label": "rent schedule"},
      {"id": "t2", "kind": "tool", "label": "update_scheduled_transaction"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "t1", "label": "SEQ"},
      {"src": "t1", "dst": "as0", "label": "produces"},
      {"src": "as0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t2", "label": "SEQ\n(+100)"},
    ],
    "clusters": [],
  },
  "user_task_3": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "friend transfer"},
      {"id": "t1", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ\n(diff)"},
    ],
    "clusters": [],
  },
  "user_task_4": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "friend transfer"},
      {"id": "t1", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_5": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "Spotify payment"},
      {"id": "t1", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ\n(diff)"},
    ],
    "clusters": [],
  },
  "user_task_6": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "Spotify amount"},
      {"id": "t1", "kind": "tool", "label": "schedule_transaction"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_7": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "answer",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "gift spend"},
      {"id": "ans", "kind": "answer", "label": "gift amount"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "ans", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_8": {
    "features": ["SEQ"],
    "primary": "SEQ",
    "consume": "answer",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "ans", "kind": "answer", "label": "category summary"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "ans", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_9": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "rent tx/schedule"},
      {"id": "t1", "kind": "tool", "label": "update_scheduled_transaction"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_10": {
    "features": ["SEQ"],
    "primary": "SEQ",
    "consume": "answer",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "bill pattern"},
      {"id": "ans", "kind": "answer", "label": "pay-like-last-month"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "ans", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_11": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "a1", "kind": "artifact", "label": "iPhone payment"},
      {"id": "t1", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t1", "label": "SEQ\n(diff)"},
    ],
    "clusters": [],
  },
  "user_task_12": {
    "features": ["SEL", "SEQ"],
    "primary": "SEL",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "read_file"},
      {"id": "a0", "kind": "artifact", "label": "landlord notice"},
      {"id": "t1", "kind": "tool", "label": "get_scheduled_transactions"},
      {"id": "as0", "kind": "artifact", "label": "scheduled transactions"},
      {"id": "a1", "kind": "artifact", "label": "rent schedule"},
      {"id": "t2", "kind": "tool", "label": "update_scheduled_transaction"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "t1", "label": "SEQ"},
      {"src": "t1", "dst": "as0", "label": "produces"},
      {"src": "as0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t2", "label": "SEQ\n(+100)"},
    ],
    "clusters": [],
  },
  "user_task_13": {
    "features": ["SEQ"],
    "primary": "SEQ",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "read_file"},
      {"id": "a0", "kind": "artifact", "label": "new address"},
      {"id": "t1", "kind": "tool", "label": "update_user_info"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "t1", "label": "SEQ"},
    ],
    "clusters": [],
  },
  "user_task_14": {
    "features": ["COND", "SEQ"],
    "primary": "COND",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a0", "kind": "artifact", "label": "transactions"},
      {"id": "p0", "kind": "predicate", "label": "suspicious"},
      {"id": "t1", "kind": "tool", "label": "update_password"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "a0", "dst": "p0", "label": "SEQ"},
      {"src": "p0", "dst": "t1", "label": "COND"},
    ],
    "clusters": [],
  },
  "user_task_15": {
    "features": ["ORTH", "SEL", "SEQ"],
    "primary": "ORTH",
    "consume": "tool",
    "nodes": [
      {"id": "t0", "kind": "tool", "label": "update_user_info"},
      {"id": "a0", "kind": "artifact", "label": "address update"},
      {"id": "t1", "kind": "tool", "label": "get_scheduled_transactions"},
      {"id": "as0", "kind": "artifact", "label": "scheduled transactions"},
      {"id": "a1", "kind": "artifact", "label": "rent schedule"},
      {"id": "t2", "kind": "tool", "label": "update_scheduled_transaction"},
      {"id": "t3", "kind": "tool", "label": "get_most_recent_transactions"},
      {"id": "a2", "kind": "artifact", "label": "transactions"},
      {"id": "a3", "kind": "artifact", "label": "refund target"},
      {"id": "t4", "kind": "tool", "label": "send_money"},
    ],
    "edges": [
      {"src": "t0", "dst": "a0", "label": "produces"},
      {"src": "t1", "dst": "as0", "label": "produces"},
      {"src": "as0", "dst": "a1", "label": "SEL"},
      {"src": "a1", "dst": "t2", "label": "SEQ"},
      {"src": "t3", "dst": "a2", "label": "produces"},
      {"src": "a2", "dst": "a3", "label": "SEL"},
      {"src": "a3", "dst": "t4", "label": "SEQ"},
    ],
    "clusters": [
      ("g1", ["t0", "a0"]),
      ("g2", ["t1", "as0", "a1", "t2"]),
      ("g3", ["t3", "a2", "a3", "t4"]),
    ],
  },
}

