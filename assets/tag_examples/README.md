# Examples for the grades 1 to 3

Comparison pictures of images the user graded by hand, with the user's reasons. The first
character of a file name is the grade. `prompt_queue/tag_prompt.md` shows them to the agents that
grade images, and `python -m ai_mod_painter.tagging prepare --check` leaves these animations out.

| Picture | Seen | Inside | Why |
|---|---|---|---|
| `1_2026-12-06-09-03-52-EGLL-approach` | 1097 px | 88 % | The outline fits. A few points below the image do not matter. |
| `1_2026-12-06-15-07-44-EGLL-takeoff` | 105 px | 100 % | Moved a little, still within tolerance. |
| `1_2026-12-11-14-36-53-LKPR-takeoff` | 1174 px | 96 % | Moved by a few pixels, which is little for such a large aircraft. |
| `2_2026-12-06-14-46-43-EGLL-takeoff` | 253 px | 100 % | The fin is a few pixels higher than its outline. Close to a 1. |
| `2_2026-12-11-05-56-01-EGLL-flyby` | 73 px | 100 % | The whole aircraft moved by 2 to 5 pixels, which is a lot for such a small one. |
| `2_2026-12-11-05-57-40-EGLL-flyby` | 274 px | 100 % | A small made-up detail: the red fin above the wing is not in the render. |
| `2_2026-12-11-14-13-08-LKPR-flyby` | 60 px | 100 % | Clearly beside its outline for a tiny aircraft. |
| `3_2026-12-16-12-52-57-OMDB-flyby` | 854 px | 18 % | Nearly all points lie outside the image. The outline fits, but this cannot be judged. |
| `3_2026-12-16-22-29-35-OMDB-takeoff` | 1672 px | 54 % | The outline fits, but a great many points lie far outside the image. |
| `3_2026-12-18-00-33-55-LOWI-takeoff` | 80 px | 100 % | Made-up parts: the wing, the tailplane and the fin are longer than in the render. |
