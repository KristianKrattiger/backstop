"""The generator's parameter table. gen/*: frozen at registration; exploratory until then.

PLACEHOLDER — Task 7 calibrates from BFCL. Every number below is a designer placeholder, not a measured or registered
value. Task 7 measures them on BFCL base turns and rewrites the values here (and adds the MIX family shares). No
family hard-codes a number that shapes the task distribution; all of them come from this table through
`generate._plan`.
"""

PARAMS = {
    "navigation": {
        # --- turn kinds and their wording (PLACEHOLDER) ---
        "prereq_turn_rate": 0.3,         # per turn: chance the turn needs a cd first (if a target exists)
        "unnamed_folder_rate": 0.3,      # prereq turn, existing target under the current dir: folder left unnamed
        "explicit_nav_rate": 0.3,        # prereq turn with a named folder: the user says to go there first
        "plain_names_folder_rate": 0.25,  # plain turn: the text names the current folder
        "here_phrase_rate": 0.3,         # either kind, where truthful: "here" / "current directory" wording
        "opener_rate": 0.67,             # turns after the first: a "Next, " / "Now, " style opener
        # --- operations (PLACEHOLDER) ---
        "existing_vs_new": (3, 1),       # weight of acting on an existing file vs creating something new
        "existing_intent_weights": {"cat": 1, "grep": 1, "wc": 1, "tail": 1, "sort": 1, "echo": 1, "rename": 1,
                                    "copy": 1, "move": 1, "diff": 1},
        "new_intent_weights": {"create": 1, "create_write": 1, "mkdir": 1},
        # --- starting tree and task length (PLACEHOLDER) ---
        "turns": (2, 5),
        "root_files": (1, 2),
        "top_folders": (2, 4),
        "files_per_folder": (1, 3),
        "subfolder_rate": 0.5,
        "subfolder_files": (0, 2),
        "content_lines": (2, 4),
    },
}
