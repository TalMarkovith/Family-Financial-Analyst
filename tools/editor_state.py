"""Session-state hygiene for the raw-data editor.

The editor's widgets are keyed per row (raw_type_..., raw_cat_..., ...). When
the table is replaced (a save that deletes rows and renumbers the index, or a
different month loaded), the row at a given index number changes.

Deleting the old keys from st.session_state is NOT enough: the browser keeps
each widget's last value and sends it back for the widget with the same key.
After deleting the 2.11 row and saving, the 1.11 rent row moved into that
index and showed up already ticked for deletion; the next save deleted it
and applied other rows' type choices to the salary (Nov 2026).

So every key carries a generation number. reset_raw_editor_state() bumps the
generation, which gives every widget a brand-new key the browser has never
seen, and drops the old keys from session state.
"""

RAW_EDITOR_KEY_PREFIXES = ('raw_delete_', 'raw_type_', 'raw_cat_', 'raw_sub_')
GENERATION_KEY = 'raw_editor_generation'


def raw_key(state, prefix: str, idx) -> str:
    """Widget key for one editor cell, e.g. raw_key(st.session_state, 'raw_cat_', 5)."""
    if prefix not in RAW_EDITOR_KEY_PREFIXES:
        raise ValueError(f"unknown editor key prefix: {prefix}")
    return f"{prefix}g{state.get(GENERATION_KEY, 0)}_{idx}"


def reset_raw_editor_state(state) -> int:
    """Start a new key generation and drop old widget values; return how many were dropped."""
    stale = [k for k in list(state.keys())
             if isinstance(k, str) and k.startswith(RAW_EDITOR_KEY_PREFIXES)]
    for k in stale:
        del state[k]
    if 'rows_to_delete' in state:
        state['rows_to_delete'] = set()
    state[GENERATION_KEY] = state.get(GENERATION_KEY, 0) + 1
    return len(stale)
