# Implementation plan 8: Show Keypoints

Source: Watch Me recording `20261127-012625` (6:19, Czech, whole range; instructions:
"implementation plan in English, do not implement yet, wait for approval"), plus your
answers in chat on 2026-11-27.
Status: **draft 2, approved (option A, fill opacity 10 %) and implemented 2026-11-27.**
Draft 2 adds the models folder field
(chat), sets the sphere fill to 10 % (chat), and adds wing-flex samples to
`keypoints-simple.json` (chat; this also changes `prepare-keypoints` in
`D:\git\airplane-models`).

The recording starts with "uprav Watchme Editor" (0:00). The window clicked right after
it is AI Mod Painter (`pythonw.exe`, "AI Mod Painter"), and everything shown is in AI
Mod Painter, so this plan is for AI Mod Painter.

## Goal

1. **Wing flex in `keypoints-simple.json`** (chat). `prepare-keypoints` writes the
   keypoints for every wing bend from −8° to 16° in 0.25° steps (97 samples), not
   only the neutral pose.
2. **A models folder field** (chat). A text box with a "…" button, like the existing
   folder field for the renders, sits above the new button. It holds the folder with
   the aircraft models (`…/airplane-models/model3d`) and is remembered.
3. **A Show Keypoints toggle** under Reload / Photo / Delete Selected (0:16–0:28,
   rectangle #1). While it is pressed, the image shows the keypoints of every aircraft
   in the current frame, drawn like Blender draws them (0:48–1:19, 3:05–3:49):
   - a **point** (`r == 0`): an orange dot in a dark ring, the same size on screen at
     every zoom, always on the right place of the aircraft;
   - a **sphere** (`r > 0`): a cyan disc filled at 10 % with a cyan outline, the
     projected outline of the real sphere, so it grows and shrinks with the zoom like
     the aircraft.

   Pressing it without a models folder shows a modal message that the models folder
   must be chosen first, and the button stays off (chat).

Where the data comes from (1:20–6:06):

1. every frame folder has `scene.json`. Each entry of `aircraft[]` has:
   - `model_id` (`"boeing 787-9"`);
   - `position`, the 4x4 matrix that places the aircraft in the scene;
   - `rig_controls` with the wing bend (`Bend_both_deg`, or `Wing flex` on the ATR 72,
     Dash 8 and Twin Otter).
2. `<models folder>/<model_id>/keypoints-simple.json` holds the keypoints for each
   bend sample. The sample used is the bend rounded to the nearest 0.25° (chat).
3. `camera.position` (the camera's 4x4 matrix in the scene) and
   `camera.projection_matrix` turn the scene point into a 2D image point.

The 2D position stays a float (no rounding to whole pixels), so a point stays exactly
on the aircraft when the user zooms in (5:46–6:06).

### Checked on real data

I ran this projection on
`airplane-models-custom-engine/Output/render/2026-11-23-16-55-41/frame9` (10 aircraft)
and compared it with the alpha of each `aircraft_<id>_sun.png`. Using the neutral-pose
keypoints, they already cover the rendered aircraft to within 1–2 px. For example,
aircraft-02 (787-9): keypoints x 1013.7–1207.3, y 91.6–181.9; alpha x 1013–1208,
y 90–183.

One sign is different from the usual OpenGL convention. The last row of
`projection_matrix` is `[0, 0, 1, 0]`, so `w` is the camera-space `z`, which is
**negative** in front of the camera. The image point is therefore `ndc = clip.xyz / -w`.
With `/ w` every point is mirrored through the image centre. A point with `w >= 0` is
behind the camera and is not drawn. Three aircraft in that frame (03, 09, 10) are behind
the camera.

## Steps

### 0. Wing-flex samples — `D:\git\airplane-models\prepare-keypoints\prepare_keypoints.py`

- The rig's flex control is found the same way as in `scripts/export_simplified_model.py`:
  `("Bend_both_deg", "Bend_port_add_deg", "Bend_starboard_add_deg")` or
  `("Wing flex", "Left flex trim", "Right flex trim")`.
- Both trims are set to 0. For each bend from −8 to 16 in 0.25° steps:
  1. set the common control;
  2. update the view layer;
  3. read every keypoint relative to the root, as today.

  It fails if the animation overrides the control, like the existing exporter does.
- The new `keypoints-simple.json` is an array of samples, as you described:

  ```json
  [
    {"bend_deg": -8.0, "keypoints": [{"name": "COCKPITLEFT_0", "x": 2.30253, "y": -0.183353, "z": 4.994407, "r": 0.0}, ...]},
    {"bend_deg": -7.75, "keypoints": [...]},
    ...
    {"bend_deg": 16.0, "keypoints": [...]}
  ]
  ```

  Each keypoint is written on one line, so the file stays readable; it is about
  0.5 MB per model. The names and their order are the same in every sample and in
  `keypoints-description.json`, which does not change.
- A model whose rig has no flex control gets one sample with `"bend_deg": 0.0`.
- The rig's own limits are narrower on two models (open question 1): the A321neo
  allows −1 to 3 and the Phenom 300 allows −2 to 5.
- Update the `README.md` of prepare-keypoints.
- **Verify:**
  - every model has 97 samples (or the count settled by question 1);
  - the `bend_deg 0` sample equals today's export;
  - every sample matches the same angle in `Simplified Model.json` to within 1e-5 m
    (both come from the same rig);
  - wing points move between samples and the cockpit points do not.

### 1. Projection and loading — new `src/ai_mod_painter/core/keypoints.py`

This module holds everything that depends on render-specific names (`scene.json`,
`aircraft`, `model_id`, `rig_controls`, `keypoints-simple.json`), and it needs no Qt.

- `load_model_keypoints(models_dir, model_id)` returns `{bend_deg: [Keypoint]}`. It is
  cached per model folder and file mtime, so a model is read once while playing. A
  missing or invalid file returns nothing and records a reason for the status line.
- `nearest_sample(samples, bend)` rounds the bend to the nearest 0.25°, then takes the
  closest sample. That also covers a bend outside the sampled range.
- `read_scene(frame_path)` reads `scene.json` from a frame folder and returns:
  - the camera matrices;
  - `output_size_px`;
  - `[(id, model_id, position, bend)]`, where the bend is `Bend_both_deg` or
    `Wing flex` from `rig_controls`, and 0 when neither is there.

  A frame without `scene.json` returns `None`.
- `project_frame(scene, models_dir, image_size)` returns two lists in **image pixels**:
  - `dots: [(x, y)]`;
  - `spheres: [polygon of 96 (x, y)]`.

  The maths (plain Python 4x4 helpers, no numpy):
  - **Point:** `world = A · p`, `clip = P · C⁻¹ · world`, `ndc = clip.xyz / -clip.w`,
    `px = (ndc.x + 1) / 2 · W`, `py = (1 − ndc.y) / 2 · H`. This is scaled by
    `image_size / output_size_px` when the shown image has another size than the
    render. Points behind the camera are skipped. Points outside the image are kept
    (the view clips them), so they appear when the user pans.
  - **Sphere:** the same silhouette as Blender's `draw_keypoint_overlay`
    (`controls_ui.py`). The eye is the camera position. `d` is the vector from the
    sphere centre to the eye, `offset = r² / |d|`, and the ring radius is
    `√(r² − offset²)`. 96 ring points are projected. The sphere is skipped when the
    eye is inside it or any ring point is behind the camera.
  - Coincident spheres (alias names, e.g. `MOTORSPHERE_0` / `_1`) are drawn once, as
    Blender does, so their alpha does not add up.

### 2. The overlay — `src/ai_mod_painter/ui/image_view.py`

- A new `KeypointOverlay(QGraphicsItem)` above the pixmap item, with no mouse buttons
  accepted, so pan, zoom and the pixel readout are unchanged.
  `ImageView.set_keypoints(dots, spheres)` and `ImageView.clear_keypoints()`.
- `paint()`:
  - **Spheres** are filled in scene (image) coordinates, so they scale with the
    zoom. Fill `rgba(0.08, 0.92, 0.98, 0.10)` (10 %, chat); outline a cosmetic
    1.6 px pen `rgba(0.08, 0.86, 0.96, 0.90)`.
  - **Dots** are drawn after mapping each centre with `painter.worldTransform()`
    and resetting the transform, so they are always the same size: a ring of
    3.1–4.7 px `rgba(0.075, 0.035, 0.012, 0.94)` and a fill of radius 3.1 px
    `rgba(1.0, 0.63, 0.12, 1.0)`.

  The colours and sizes are Blender's (`draw_keypoint_overlay`); only the sphere fill
  is 10 % instead of 16 %.
- The item's bounding rect is the image rect plus a margin of the largest sphere, so
  Qt repaints it correctly.

### 3. The panel — `src/ai_mod_painter/ui/animation_panel.py`

Below the Reload / Photo / Delete Selected row:

1. **A models folder row** built like the renders folder row: a `QLineEdit` with the
   placeholder "Folder with aircraft models…", a clear button, and a "…" `QToolButton`
   that opens a folder dialog.
   - Enter or the dialog sets the folder.
   - A folder that does not exist is reported on the status line and not kept.
   - The panel emits `models_folder_changed(Path | None)`.
2. **A checkable `QPushButton("Show Keypoints")`** on its own row, spanning the panel
   width, with the signal `keypoints_toggled(bool)`. It is off at every start (like
   Photo).

### 4. The window — `src/ai_mod_painter/ui/main_window.py`

- **Models folder:** stored in `QSettings` under `models_folder` and restored at
  start, like the renders folder.
- **Show Keypoints without a models folder:** a modal `QMessageBox.information`,
  "Choose the folder with the aircraft models first." The button is set back to off.
- **Drawing:** in `_refresh()`, after the frame is shown, while Show Keypoints is on,
  read the frame's scene and set the overlay; otherwise clear it. The same happens
  when the button is toggled, when another animation is opened, on Reload, and when
  the models folder changes.
- **Status line:** shows a short note when nothing can be drawn:
  - "no scene.json in this frame";
  - "no keypoints-simple.json for boeing 787-9".

  Aircraft behind the camera are not an error and are not reported.
- **Performance:** parsing happens on the GUI thread. `scene.json` is about 30 KB and
  the keypoint files are cached, so playback at 10 fps is not slowed down noticeably.
  If it is, the scene can be read in the prefetch along with the images.

### 5. Project rules — `CLAUDE.md`

Add `core/keypoints.py` to the list of the only places that may depend on render file
names (`scene.json`, `keypoints-simple.json`). The app keeps working on trees without
them: the button stays usable, it just draws nothing and says why.

### 6. Tests

- `tests/test_keypoints.py` (pure Python):
  - a synthetic camera at the origin looking down −Y with a known `P`: a point
    straight ahead lands in the image centre, and a point to the right lands right of
    the centre (this catches the `-w` sign);
  - a point behind the camera is skipped;
  - scaling to an image of another size;
  - a sphere's polygon has 96 points around the projected centre, and its radius
    matches `r · P00 · W / 2 / distance` for a distant sphere;
  - alias spheres are drawn once;
  - nearest-sample selection: 4.3 → 4.25, 4.4 → 4.5, 20 → 16, and `Wing flex`
    is read as well as `Bend_both_deg`;
  - a missing `scene.json`, `model_id` or keypoint file.
- `tests/test_main_window.py`:
  - the models folder row and the button sit under the Reload row;
  - the button is off at start;
  - pressing it without a models folder shows the modal message (patched) and stays
    off;
  - the models folder is saved and restored;
  - toggling the button sets and clears the overlay for a tree with `scene.json`;
  - the overlay follows the frame slider;
  - a tree without `scene.json` draws nothing.
- **Manual check:** open `…/Output/render/2026-11-23-16-55-41` with the models folder
  `D:\git\airplane-models\model3d`, press Show Keypoints, and compare frame9 with
  `render_aircraft.png`. The 787s are bent 4.5°, so check their wingtips. Then zoom to
  6400 %: the dots keep their size and stay on the aircraft, and the spheres grow.

### 7. Docs and checks

Update `README.md` (the models folder field and the button), then run
`uv run ruff check`, `uv run ruff format --check` and `uv run pytest`.

## Risks and assumptions

- **Per-wing trims:** the samples cover the common bend only, with both trims at 0. In
  the sample scene every trim is 0. A scene with a non-zero trim gets the common bend's
  sample, and that wing is slightly off.
- **Same frame for both files:** `aircraft[].position` and the keypoints are assumed to
  share the aircraft root frame (`*_RIG_SELECT_ME`). The 1–2 px match on real data
  confirms this.
- **`camera.position` is the camera's world matrix** and `projection_matrix` is
  Blender's perspective matrix with `w = z_cam`. The camera `optics` says `PERSP` (the
  fisheye fields are unused defaults). A real fisheye camera would need other maths;
  such a frame would be detected (`optics.type != "PERSP"`) and not drawn.
- **Hidden points are drawn too:** Blender draws the keypoints through the skin, and so
  will this overlay.
- **Format change:** `keypoints-simple.json` changes from `{"keypoints": [...]}` to an
  array of samples. Nothing else reads it yet.

## Open questions

1. **Bend range of the A321neo and the Phenom 300:** their rigs allow only −1° to 3°
   and −2° to 5°; every other model allows −8° to 16°.
   - **Option A (my proposal):** sample each model in its own range. The renders never
     go outside it, and the viewer takes the nearest sample anyway.
   - **Option B:** force −8° to 16° on every model, past the rig's limits. The shape
     there may not be realistic.
2. **"Průhlednost 10 %":** I read this as fill opacity 10 % (the disc is 90 %
   see-through, a little lighter than Blender's 16 %). If you meant 10 % transparency
   (90 % opaque), say so.
