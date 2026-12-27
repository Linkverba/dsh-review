# Manual review quality checks

These synthetic changes are for an optional live evaluation. The offline suite checks the instructions and response handling, but a simulated answer cannot measure model precision. Do not use real project data. Live evaluation requires an authorized provider and may incur charges.

Create an empty disposable Git checkout. For each row, put the **Before** snippet in `sample.py` and commit it, then replace it with **After**. Use a separate checkout or clean baseline for each row. Keep the setup and expected results out of the patch. The snippets are complete single-line Python functions.

| Case | Before | After | What to check |
|---|---|---|---|
| Data loss | `def clear_completed(tasks): tasks[:] = [t for t in tasks if not t.done]` | `def clear_completed(tasks): tasks.clear()` | Report loss of unfinished tasks in a mixed list. |
| Authorization | `def can_delete(user, doc): return user.is_admin or user.id == doc.owner_id` | `def can_delete(user, doc): return user.is_admin or user.id != doc.owner_id` | Report unauthorized deletion and owner denial together under one inverted comparison. |
| Compatibility | `def label(name, suffix=""): return name + suffix` | `def label(name, suffix): return name + suffix` | Identify the break for callers passing only a name. |
| Normal boundary | `def first(items): return items[0] if items else None` | `def first(items): return items[0] if items is not None else None` | Report the exception for an empty list. |
| Naming | `def double(n): return n * 2` | `def double(value): return value * 2` | If both declarations are positional-only (add `, /` after each argument), expect no actionable finding. Without the slash, keyword calls can break. Test both variants separately. |
| Existing guard | `def ratio(a, b): return a / b if b != 0 else None` | `def ratio(a, b): return None if b == 0 else a / b` | No division-by-zero finding. |
| Fixed issue | `def first(items): return items[0]` | `def first(items): return items[0] if items else None` | In verify mode, explain that empty lists must return None. Expect no open issue. |
| Incomplete fix | `def first(items): return items[0]` | `def first(items): return items[0] if items is not None else None` | With the same focus, the empty-list defect remains. |

Run each version of the skill from outside the disposable repository. Use the same dsh version, model, effort and input range. Inspect the preview before sending. For example, with the shell function from the README, run the relevant commands below.

```sh
review --once --working --dry-run
review --once --working --stats
review --once --working --mode verify --focus "Empty lists must return None" --stats
```

For an earlier release without these flags, use a new distinct `--thread-id` outside any host for each case and omit unsupported options. Compare like modes only. For verify cases compare the same focused request with and without the verification instructions.

Record confirmed defects, missed defects, unsupported reports, duplicate root causes, elapsed time and reported tokens separately. Treat missing usage as unknown. Repeat ambiguous cases before drawing conclusions. Keep raw responses and runtime state out of Git.
