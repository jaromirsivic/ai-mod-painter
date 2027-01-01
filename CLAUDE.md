# Project rules

## No backward compatibility

AI Mod Painter is not deployed anywhere yet and nobody depends on it. When changing
anything (settings keys, CLI arguments, module layout), do not keep backward
compatibility and do not write migrations: rename, remove or change things directly and
update the code, tests and docs that use them.

## Universal folder rules

Never depend on folder or image names of a particular render output. The app works on
the shape root -> animation folders -> frame folders -> image files (PNG/JPG/JXL); every other
file is ignored. See `src/ai_mod_painter/core/library.py`.

Rules that depend on image names (`render_scene.png`, `render.png`, `render-photo.png`,
`aircraft`, `aircraft-<number>`, `.z.png`, and `mask.jxl`, `render-photo.jxl`, `render.jxl`, `render.z.jxl`, `z.jxl` of a compressed frame) live only in `core/layer_presets.py` and `core/prompt_queue.py`. The
airport code in an animation folder's name (`EGLL`, `FACT`, `GCRR`, `LKPR`, `LOWI`, `LSZH`,
`OMDB`), which picks the prompt folder and the hemisphere of the seasons, the airport and flight type the filter reads from that name, and the season, rain and snow words in prompt names (and the snow depths of those prompts) live only in
`core/prompt_queue.py`, and so does the name `prompt.md` of the copy in the frame folder.
Rules that depend on the render's `scene.json` (including `random.weather_time`, the heights above the
terrain and what the filter asks of it) and the
models' `keypoints-simple.json`, `keypoints-description.json` and `mesh-simple.json` live only in `core/keypoints.py`; the
name and shape of `keypoints2d-manual.json` (the points changed by hand) only in
`core/manual_keypoints.py`; the
name and shape of `tags.json` (the tags of an image) only in `core/tags.py`; the name and shape of
`custom_weather.json` (the weather a prompt asks for) only in `core/custom_weather.py`; the name and shape of
`compressed.json` (what a compressed frame says of itself) only in `core/compress.py`; the names and shapes of
the files Export writes only in `core/export.py`, of its `index/index.json` and
`index/index-extended.json` in `core/export_index.py` and of `manifest.json` and
those for the web viewer in `core/export_viewer.py`; the viewer reads them only in
`viewer-src/src/data/dataset.ts`. The folder model stays
universal, and the app must keep working on trees without these names (generic layer
order, no prompts and Add disabled, the filter leaves out what lacks what it asks for, a prompt leaves out what is not known of the scene and the app says so, Auto Approve leaves gray what it cannot judge, Export leaves out what lacks a file and logs it, Compress leaves as it is what lacks a file and says so, Show Keypoints and Mask draw nothing and say why).

## Checks

```
uv run ruff check
uv run ruff format --check
uv run pytest
```

After a change in `viewer-src` also, there (the last one writes `html`, which is in git):

```
npm run check
npm test
npm run build
```

`html/manifest.json` and `html/LICENSE.txt` are written by hand; the build leaves them as they are.

A change of the keypoint computations in `core` or in `viewer-src/src/geometry` belongs to both, see
`tests/viewer_golden.py`. So does one of the distances between the pixels of a reduced depth image, in
`core/depth.py` and `viewer-src/src/data/depth.ts`.
