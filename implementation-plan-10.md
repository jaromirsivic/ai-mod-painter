# Implementation plan 10: Alt+S, S over every gray row of the page

Source: chat on 2026-12-12, after commit `600f031` ("Fill {UTC_TIME} in prompts and pick
no rain outside winter").
Status: **draft 1, approved (all five assumptions) and implemented 2026-12-12.**

## Goal

Alt+S works as a macro: it is as if the user pressed S on every gray row of the page shown,
one after the other.

- **Gray rows only.** Green (approved) and red (marked for deletion) rows are skipped.
  S is never pressed on them.
- **It stops on a row it cannot handle.** That is a gray row with no frame holding a
  properly rendered image (see the first assumption). The row stays selected and open, so
  the user sees it. It is not approved. The user decides with A or D and presses Alt+S
  again.
- **Otherwise it runs to the end of the page.** Then it selects the first row of the next
  page and stops there, without touching it. The next Alt+S handles that page. On the
  last page it stays on the last row it handled.

## What is there now

- Rows are gray when they are neither approved nor marked (`ui/animation_panel.py`,
  roles `APPROVED_ROLE`, `MARKED_ROLE`). There are 100 rows per page (`PAGE_SIZE`).
- **S** is `MainWindow.approve_add_and_next`. It calls `approve_and_add_random()`
  (approves, then queues a random template for the season of `weather_time` for the
  current frame's `render.png`), then `select_next(1)`.
  - Selecting a row only starts scanning the animation on a worker thread.
  - Until `_on_scanned` finishes, S does nothing. The new animation emits
    `animation_loaded` when it is ready.
  - A scan error closes the animation and emits no signal.
- Real data in `D:\git\airplane-models-custom-engine\Output\render_new`:
  - 3648 animations, each with 40 frames.
  - Only one frame has images (`frame20`). The others hold only `scene.json`.
  - All of them have `render.png` today. 92 have a small `render.png` (about 160–200 kB
    instead of about 2.3 MB). These are scenes in fog or bad visibility with a tiny
    aircraft, and 28 of them are already approved by hand.

## Behaviour in detail

1. **Alt+S starts** on the page shown, from its first row. Processed rows are already
   green, so a repeated Alt+S simply goes on where it stopped.
2. **For each gray row:**
   - Select it, as ↓ does, so the list and the view follow.
   - Wait for `animation_loaded` of that animation.
   - If the frame shown has `render.png`, keep it. Otherwise go to the first frame with
     `render.png` (with Photo on, the view may have opened a frame without it). If there
     is no such frame, **stop** (step 4).
   - Run `approve_and_add_random()`, exactly what S does. If it cannot approve (the
     approval file cannot be written), **stop** with its error.
3. **Rows S approves without a prompt do not stop the macro.** This happens with no
   `weather_time`, no template for the season, or an airport code without prompts. The
   macro counts them and names them at the end, so they are not lost in a run of
   100 rows.
4. **The final message** in the status line, for example:
   - `Alt+S: approved 37, queued 35; without a prompt: a-PANC-approach, b-…; next page`
   - `Alt+S: stopped at <name>: no frame with render.png (approved 12, queued 12)`
   - `Alt+S: last page done (approved 5, queued 5)`
   - `Alt+S: stopped at <name>: cannot read the animation: …`
5. **Cancel**: Esc, any other window key (arrows, A, D, S), a click in the list, a page
   change, opening another folder or Reload stops the macro after the row it is on. The
   message says `Alt+S: cancelled …` with the counts.
6. **While it runs**, the status line shows `Alt+S: 12 / 37 rows …`. A second Alt+S does
   nothing.

## Changes

### `ui/animation_panel.py`

- `is_gray(path)`: not approved and not marked.
- `gray_rows()`: the indexes of the gray rows on the page shown, top first.
- `has_next_page()`, plus `select_first_of_next_page()` for the end of the macro
  (`set_page(page + 1)` and select row 0).

### `core/prompt_queue.py`

- `first_source_frame(animation) -> int | None`: the index of the first frame with
  `render.png`, alongside `first_photo_frame`. The layer name stays in this module
  (CLAUDE.md).

### `ui/main_window.py`

- **A small macro state** with `_macro_rows` (the paths still to do), counts, the names
  without a prompt, and `_macro_running`. It is a step machine driven by signals, so the
  window stays responsive and the user sees each animation:
  - `start_batch_approve()` (Alt+S) collects the gray paths of the page and selects the
    first one.
  - `_on_animation_loaded` checks the selected path, picks the frame, calls
    `approve_and_add_random()`, then moves to the next row with `QTimer.singleShot(0, …)`.
    This lets the view paint and keys get through.
  - When a row is already the one open (no new scan), go straight to the S step without
    waiting for `animation_loaded`.
- **Scan error**: `_on_scanned` emits a new `animation_failed` signal. The macro stops on
  it.
- To know whether S queued a prompt, `approve_and_add_random()` returns a small result
  (`approved`, `queued`) instead of `bool`. `add_prompt` returns `bool`. S itself keeps
  its messages.
- **Keys**: in `_key_action`, `Alt+S` → `start_batch_approve`. Like Ctrl+Space, it also
  works with the focus in a text field. The menus have no `&S` mnemonic, so there is no
  clash. While the macro runs, any other window key (and Esc) first cancels it and does
  nothing else.
- **Cancel hooks**: `animation_selected` from a click, `set_page`, `open_root`, `reload`,
  `reload_all` and `delete_marked` call `cancel_batch()`. The macro's own selection does
  not cancel itself (a flag around `select_row`).

### Tests (`tests/test_main_window.py`, `tests/test_animation_panel.py`, `tests/test_prompt_queue.py`)

- Alt+S approves and queues every gray row of the page. Green and red rows are skipped,
  and their files are untouched.
- It stops on a gray row without `render.png` in any frame. That row stays selected and
  not approved, and the rows before it are done.
- After the stop, Alt+S again (once the row is marked with D) goes on below it.
- At the end of the page it selects the first row of the next page and does not approve
  it. On the last page it ends there.
- Rows without `weather_time` are approved without a prompt and named in the final
  message.
- Photo on, with the frame shown without `render.png`: it takes the first frame with
  `render.png`.
- Esc cancels after the current row. A second Alt+S while it runs does nothing.
- A scan error stops the macro.
- `first_source_frame`, `gray_rows`, `is_gray`.

The tests wait with `qtbot.waitUntil` / `waitSignal` like the existing S tests (`PAGE_SIZE`
patched to a small number for the page tests).

### Docs

- README: Alt+S in the key table, plus a short paragraph under S on what makes it stop.
- Module docstrings of `main_window.py` and `animation_panel.py`.

### Commit

One commit on a branch, after `ruff check`, `ruff format --check` and `pytest`.

## Assumptions to confirm

1. **"A frame with a properly rendered image" = a frame with `render.png`**, the input S
   needs for a prompt. A frame with only `scene.json` (39 of the 40 frames today) does
   not count. Note: on today's `render_new` every animation has one, so the macro would
   stop on no row. The small `render.png` files (fog) also count as properly rendered,
   because they were approved by hand. If you mean something else (for example a check
   that the aircraft is visible in `render_aircraft.png`, or that `render.png` is not too
   small or plain), tell me the rule.
2. **It starts from the first row of the page, not from the selected row.** Done rows are
   green, so this does no harm. A gray row above the selection that was left gray on
   purpose would still be handled.
3. **A row approved without a prompt does not stop the macro**, as with S. It is only
   listed at the end. The alternative is to stop on it too.
4. **Cancel with Esc and any other key or click**, after the row in progress.
5. **Alt+S also works with the focus in a path field**, like Ctrl+Space.
