# AI Mod Painter

A desktop viewer for rendered animation frames that are made of several image layers.
Pick a folder of animations, choose an animation, and scrub or play its frames. The
layers can be reordered, hidden or turned into a red mask, and the image zooms from
1/64× to 64×.

Python 3.12–3.13, PySide6 (Qt 6), NumPy and OpenCV. It runs on Windows, macOS and Linux.

## Run

You need [uv](https://docs.astral.sh/uv/).

The simplest way:

- **Windows:** double-click `start.bat`. You can also run `start.bat D:\path\to\render`.
- **macOS / Linux:** run `./start.sh` or `./start.sh /path/to/render`.

Both scripts prepare the Python environment on the first start (`uv sync --locked`), then
open the app. Without a folder argument the app opens the last folder. On Windows the
app runs without a console window, and the start window closes on its own.

From a terminal:

```
uv sync
uv run ai-mod-painter                       # opens the last folder
uv run ai-mod-painter D:\path\to\render     # opens this folder
```

`scripts\launch.bat` and `scripts/launch.sh` are thin `uv run` wrappers for the same
command.

## Expected folder shape

```
<root>/                      the folder you open
  <animation>/               every subfolder of the root is an animation
    <frame>/                 every subfolder of an animation is a frame
      <layer>.png|.jpg|.jpeg|.jxl every image file is a layer
```

- No names are fixed. Folders are sorted naturally (`frame2` before `frame10`), and the
  folder names are only shown as labels.
- Files that are not images (for example `scene.json` or `animation.json`) are ignored.
  A frame folder without images is skipped.
- A layer is identified by its file name, without regard to letter case. A layer that
  is missing from a frame is simply not drawn in that frame.
- The app writes `ai-mod-config.json`, a small log, into an animation folder (see
  [Review log](#review-log)). Into a frame folder it writes `tags.json` with the tags of the image
  (see [Tags](#tags)), `prompt.md`, a copy of the last prompt queued for the frame, and
  `custom_weather.json` with the weather that prompt asks for (see [Prompt queue](#prompt-queue)).

## Using it

| Where | What |
|---|---|
| Left panel | A path box and a **…** button to choose the folder. Animations are listed 100 per page, with **‹ ›** to change pages; the page number between them is a field: type a page and press Enter to jump there (Esc puts the current page back). The first animation of a folder and of a page you go to opens at once. Rows are gray; the **thumbs-up** near the end of a row approves the animation (green row, `ai-mod-config.json` is written; click again to take it back), the **trash**, the last icon, marks it for deletion (red row, stored in the same file, nothing is deleted yet). Left of them stand the **tags** of the image, when it has any (see [Tags](#tags)), and left of those a filled **K** when a keypoint was changed by hand in any of its frames (see [Changing keypoints by hand](#changing-keypoints-by-hand)). The last one wins: marking an approved row takes the approval back, approving a marked row removes the mark. An animation that loses its approval or gets a mark also loses its prompt in the queue (see [Prompt queue](#prompt-queue)). **Compress** turns the PNG images of the animations listed into JPEG XL and deletes them (see [Compress](#compress)); Ctrl+R lists the folder again. **Auto Approve** approves the gray animations whose aircraft are well inside the image and marks the others for deletion, after showing how many (see [Auto Approve](#auto-approve)). **Delete Selected** asks once more and then deletes the marked animation folders **permanently** (no Recycle Bin). It is off until the marks of all pages are read, which takes some seconds in a folder with thousands of animations. Below them, a second path box with **…** holds the folder with the aircraft models (remembered), and **Show Keypoints** draws the keypoints of the aircraft in the frame and lets you change them (**↺** next to it takes the changes back, the **+** adds [keypoints of your own](#custom-keypoints), the **…** picks which ones are drawn and makes polygons and TicTacs of them), and **Show rectangle** a rectangle around each aircraft (see [Keypoints](#keypoints)). **Filter** picks which animations are listed (see [Filter](#filter)). |
| Bar above the image | **◧ / ◨** show or hide the side panels. **▶ / ■** plays the frames in a loop at 10 fps until Stop. The slider (up to 400 px wide) and its label show the current frame; a short colored line above a frame means a prompt was queued for it. The keypoint slider under it picks the frame whose keypoints are drawn (see Keypoints). The checkbox with two sliders simulates a focused camera (see [Camera focus](#camera-focus)). **F1** to **F5** zoom to an aircraft, **F6** to all of them (see [Zoom to an aircraft](#zoom-to-an-aircraft)). On the right, the prompt combo and **Add** put a prompt into the queue (see below). |
| Image | Mouse wheel zooms (1/64×–64×) around the cursor, also in the gray area around the image. Drag with the left or middle button to pan, also beside the image (with Show Keypoints on only the middle one, see [Changing keypoints by hand](#changing-keypoints-by-hand)); F brings all of it back to the middle. |
| Right panel | Layers, with the top row drawn on top. The combo next to the title shows **Default**, **Custom** or **Cycle** (see below). Drag a row to reorder. The **eye** shows or hides a layer, and **R** draws its opaque pixels red with their alpha kept, which works as a mask. Rows dim when the layer is missing from the current frame. **Mask (M)** at the right end of the title row fills every aircraft with a color of its own; its arrow picks **Mask 2**, which blinks (see [Aircraft mask](#aircraft-mask)). When the images of the animation are not all the same size (every image of every frame is compared), the whole panel turns dark red and its bottom line lists the sizes. |
| Status line | The zoom, the diagonal field of view of the camera in whole degrees when the frame has `scene.json`, and the pixel under the cursor: its place, its color (`#RRGGBBAA`) and, when the frame has `render.z.png`, its distance from the camera (see below). For example `zoom 59 % \| FOV 80° \| X: 836, Y: 470 \| #6E8FB4FF \| distance 2177.29 m from camera`. Then the size of the rectangles drawn (see [Keypoints](#keypoints)) and messages. The [viewer](#viewer) of an export has the same line. |

Defaults and rules:

- **Default layer set-up:** every animation opens in **Default**: every layer whose
  name ends with `.z.png` or `.z.jxl` and `z.jxl` at the very bottom (eye off, R off), then
  `render_scene.png` (eye off), `render.png` above it (eye on),
  `render-photo.png` right above `render.png` (eye on), and all other layers above, ordered by the number of frames they are in (most at the bottom,
  ties by name); a layer with `aircraft` in its name gets **R** on and the eye off.
  A [compressed](#compress) animation has from the top `mask.jxl` (eye off), `render-photo.jxl`
  (eye on), `render.jxl` (eye on), `z.jxl` (eye off) and `render.z.jxl` (eye off).
  Without these names the layers simply follow the frame-count order, all visible.
- **Custom:** any change of the eye, R or the order switches the combo to Custom.
  Choosing Default applies the preset again. Opening another animation always returns
  to Default; Ctrl+R keeps the set-up of the open animation.
- **Cycle:** shows the render and the photo by turns, see [Cycle](#cycle).
- **Canvas size:** the bottom-most layer present in a frame gives the size. Other
  layers are stretched to it. A [reduced depth image](#reduced-depth-image) counts as one of the size of
  the photo, or of the render when there is no photo.
- **Switching animations:** playback keeps running. The frame number stays when the new
  animation has that many frames, else it starts at the first frame. Ctrl+R keeps the current frame.
- **Distance from the camera:** when the frame shown has `render.z.png`, `render.z.jxl` or `z.jxl` (the first of them), the status line
  adds the distance of the point under the cursor from the camera centre, in metres with
  two decimals (`X: 0, Y: 0 | #6E8FB4FF | distance 2177.29 m from camera`), whether the layer is
  shown or not. The renderer stores whole centimetres in RGB, highest byte first; a
  transparent pixel is infinity (`distance ∞ from camera`, the sky), and `FF FF FF` also
  stands for every larger distance (`distance ≥ 167772.15 m from camera`). A
  depth image that lacks a few columns or rows is scaled to the canvas; between the pixels of a
  [reduced one](#reduced-depth-image) the distance is computed.

### Prompt queue

The combo on the right of the bar lists the templates for the open animation (file names
without `.md`). They are the `*.md` files in a city folder of `assets/prompts`, chosen by
the airport code in the animation folder's name (the renderer names it `<time
stamp>-<ICAO code>-<operation>`, e.g. `2026-12-06-07-58-45-EGLL-approach`):

| Code | Airport | Prompt folder |
|---|---|---|
| EGLL | London Heathrow | `assets/prompts/london` |
| FACT | Cape Town International | `assets/prompts/cape_town` |
| GCRR | Lanzarote | `assets/prompts/lanzarote` |
| LKPR | Praha | `assets/prompts/prague` |
| LOWI | Innsbruck | `assets/prompts/insbruck` |
| LSZH | Zurich | `assets/prompts/zurich` |
| OMDB | Dubai International | `assets/prompts/dubai` |

An animation without one of these codes (e.g. PANC, Anchorage) has no prompts, so Add is
disabled.

A template whose name has a season as a word between `_` (`convert_winter_light_snow`,
`convert_summer`) is for that season. **S** takes the month of `weather_time` from the
frame's `scene.json` (`random.weather_time`, UTC) and picks a random template for its
season: December to February is winter, March to May spring, June to August summer and
September to November autumn. Cape Town (FACT) is in the southern hemisphere, so its
seasons are half a year away: June to August is winter there and December to February
summer. Outside winter it leaves out the templates with `rain` in
the name (`convert_summer_light_rain`); you can still choose them in the combo and Add
them. Dubai, Lanzarote and Cape Town have no snow templates, so their winter is
`convert_winter_no_snow` or `convert_winter_light_rain`.

**Add** is enabled when the current frame has `render.png`, so not for a [compressed](#compress)
animation. It
takes the chosen template, replaces `{SOURCE_IMAGE}` with the absolute path of that
`render.png`, `{DESTINATION_IMAGE}` with `render-photo.png` in the same folder and
`{UTC_TIME}` with the frame's `weather_time` as `2020-02-01 14:37` (UTC; the template
writes "UTC" after it), and writes the result to `prompt_queue/to_process/<hash>.md` in this repository. The hash is the
first 16 hex characters of the SHA-256 of `<absolute render.png path>,<absolute
template path>`, so the same frame with the same prompt always gets the same file, and
adding it again replaces it. The same file is also copied into the frame folder
as `prompt.md`, next to `render.png`, with the [weather the prompt asks for](#custom-weather) in
`custom_weather.json`; each Add (or **S**) replaces both, so they are those of the last prompt
queued for that frame. Every Add is also recorded in the
review log. A frame without a `weather_time` (no `scene.json`, or a sun that was not
drawn at random) gets no prompt: Add and S say why and queue nothing. Another
program processes the queue and moves each finished file to `prompt_queue/processed`;
the app only works with `to_process`.

`{CAMERA_AND_AIRCRAFT}` in a template becomes what is known of the scene, in Czech as the templates:

```
Kamera je 731 m nad terénem. V obraze o velikosti 1672 × 941 px jsou vidět tato letadla (souřadnice v pixelech od levého horního rohu):

- EV-97 Eurostar: vlevo 1270, nahoře 315, vpravo 1672, dole 416, výška 734 m nad terénem
- Boeing 747-400 V2: vlevo 509, nahoře 88, vpravo 769, dole 165, výška 862 m nad terénem
```

- The heights are `height_above_terrain_m` of the `camera` and of each of the `aircraft` in `scene.json`:
  metres above the bare ground, without buildings and trees; an aircraft is measured from its main gear.
  Below 10 m they have one decimal place. One that is missing, `null` or below the terrain is left out.
- The rectangle is what is seen of an aircraft in `render.png`, as `rectangle` in the
  index of an [export](#export): cut by the edge of the image and without what a nearer aircraft covers. It comes
  from the images of the single aircraft, so points changed by hand do not count. Aircraft that are not
  seen are left out, the nearest comes first.
- When nothing at all is known, the whole paragraph with the placeholder is left out.

A scene without any height, or a frame without the images of its aircraft, still gets its prompt; the message
after Add and S and the summary of [Auto Approve](#auto-approve) say what the prompt lacks. A prompt
that is queued already does not change when the heights are added to `scene.json` later: Add it again.

An animation that is no longer approved (the thumbs-up again) or gets a deletion mark (**D**, the
trash, Auto Approve, and Delete Selected before it deletes) loses its prompts: their files leave
`to_process`, also those added with **Add**, and `prompt.md` and `custom_weather.json` are deleted from
their frames, also when the prompt is already processed. **S** queues a new one. A prompt
already processed stays, and so does its `render-photo.png`. One that is being processed at that
moment is not stopped.

Each template has a color, shown as a square in the combo: the templates in
alphabetical order take red, orange, yellow, green, cyan, blue and magenta (the Watch Me
drawing colors), then purple, lime, pink, brown and teal, and start again after that.
Adding or removing a template shifts the colors of the ones after it. Every frame with
a queued prompt gets a short vertical line in that color above its position on the
slider; with several prompts the last one's color wins. The marks come from the review
log, so they are there again when you come back to the animation. A prompt that is no
longer among the templates of the animation's city is shown gray.

#### Custom weather

`custom_weather.json` in the frame folder says what weather the prompt asks for. It comes from the
name of the template, here `convert_winter_deep_snow`:

```json
{
  "season": "winter",
  "precipitation": null,
  "snow_cover": "deep",
  "snow_depth_cm": {
    "min": 50,
    "max": null
  },
  "prompt": "convert_winter_deep_snow"
}
```

| Key | Values | Meaning |
|---|---|---|
| `season` | `spring`, `summer`, `autumn`, `winter` | The season in the name |
| `precipitation` | `light_rain` | The name has `light_rain` |
| `snow_cover` | `none`, `light`, `deep` | The name has `no_snow`, `light_snow` or `deep_snow`. A light rain in winter is `none` too |
| `snow_depth_cm` | `min` and `max` | The depth the text of the template asks for: at most 10 cm of light snow, at least 50 cm of deep snow. `null` inside is no limit |
| `prompt` | | The name of the template without `.md` |

All the keys are always there. `null` is what the prompt does not say, so it is as in the render. The file
says what was asked for, not what the photo really shows; the weather of the render is in `scene.json`.
The depths are also in the code: a test fails when the text of a template has others.

### Keypoints

**Show Keypoints** (or the key **K**) is a toggle, off at every start. Pressing it without a models folder
says that the folder must be chosen first and stays off. While it is pressed, every frame
folder with a `scene.json` gets the keypoints of each aircraft in it:

- `aircraft[].model_id` names the model folder `<models folder>/<model_id>/`, whose
  `keypoints-simple.json` (from `prepare-keypoints` in the airplane-models repository)
  holds the keypoints relative to the aircraft for every wing bend in 0.25° steps;
- the bend comes from `rig_controls` (`Bend_both_deg` or `Wing flex`), rounded to 0.25°. A
  helicopter has the forward tilt of its main rotor instead (`Rotor_tilt_deg`);
- `aircraft[].position` places the keypoints in the scene, and `camera.position` and
  `camera.projection_matrix` project them into the image. The positions stay exact
  (not rounded to pixels), so they stay on the aircraft at every zoom.

They look like Blender's keypoint overlay: a point is a dot in a dark ring and keeps its
size on screen at every zoom, and its color tells whether the camera sees it:

- **green**: visible;
- **orange**: hidden behind a part of its own aircraft. The blades of rotors and propellers
  spin and are blurred, so they hide nothing (`see_through` in `mesh-simple.json`);
- **gray**: not known, because the model has no usable `mesh-simple.json` (the status line
  says so);
- **red**: outside the image, hidden or not. Zoom out to see the area around the image.

A point changed by hand **blinks**: half a second in its color, half a second in violet (see
[Changing keypoints by hand](#changing-keypoints-by-hand)).

While the mouse is within 8 px of a point on screen, a tooltip shows its **name**, the type of
its aircraft and its state, for example `NOSETIP (EV-97 Eurostar) [visible]`. The type is the `type`
in `scene.json`, or `model_id` without one. The state says the same as the color: `[visible]`,
`[occluded]` (hidden behind its own aircraft) or `[off-screen]` (outside the image, hidden or not),
and nothing when it is not known. When several points are there, the tooltip lists all of them, more
than 20 in columns. A sphere is named at its centre, and its state is that of the centre.

The **…** button next to Show Keypoints opens a list of all keypoint names in the models folder
with a checkbox for each; only the ticked ones are drawn. **All** and **None** set them all.
Every change is drawn and saved at once, holds for every aircraft and is still there after a
restart. All are ticked at first, and so is a name that appears in the models later. Some names
lie at the same place (a twin-engine aircraft has `MOTOR_0` and `MOTOR_1` in one point), and
that point goes only when all of them are unticked. The rectangle and the mask always use all
points.

The icon next to a name tells what it is: a small dot for a point, a ball for a sphere. **Aircraft**
above the names picks a model (by the name of its folder) and grays out the names it does not have,
with their ticks as they are; **All** and **None** leave these alone. It only helps in this window:
it changes nothing in the image and starts with **All** again next time.

The right side of that window makes **polygons** of the keypoints, for example a wing:

- **New** and **Polygon** start one, and the **+** next to a name adds that point to the one chosen
  in the list (without any it starts one). Its lines go through the points in their order and from
  the last one back to the first; **▲**, **▼** and **Remove** change them.
- **Name** gives the chosen one a name, which can be typed right after **New**. The list shows it
  instead of `Polygon 1`; without a name the number is back.
- **Line…** and **Fill…** pick the color of the lines and of the area with its transparency (the
  alpha channel). The picture follows while you pick; Cancel takes the color back.
- They are drawn while Show Keypoints is on, on every aircraft, over the image and under the
  points. The points of a polygon are drawn as dots even when they are not ticked.
- What covers what depends on the distance from the camera and not on the order of the list: see
  below.
- A point the model does not have is left out and its neighbours are joined. The aircraft does
  not hide a polygon. What lies behind the camera is cut off.

It also makes **TicTacs**: one outline around two spheres, for example an engine from
`MOTORSPHERE_0` and `MOTORSPHERE_BACK_0`. It has the outer arcs of both and the two lines that touch
both, and nothing inside.

- **New** and **TicTac** start one. While a TicTac is chosen, the points on the left are
  grayed out, and **+** adds exactly two spheres. A click on the chosen row chooses none and
  enables all names again.
- **Name**, **Line…** and **Fill…** are those of the polygons. It is drawn like a polygon, also when its
  spheres are not ticked.
- A sphere in at least one TicTac is not drawn itself, but keeps its name in the tooltip. On an
  aircraft that lacks one of the two spheres, or while one reaches behind the camera, there is no
  TicTac and the ticked sphere is drawn as usual.

**Polygons, TicTacs and spheres** of all aircraft in the frame are drawn from the farthest to the
nearest, each with its area and its line before the next one, so a nearer one covers those behind
it. The distance is that from the camera to the middle of the shape: the mean of the x, y and z of
all points of a polygon, the point halfway between the two centres of a TicTac, and the centre of a
sphere. As a shape has one middle, a large polygon such as a wing can cover something that is nearer
in just that place. A point changed by hand counts where the model has it. At the same distance the
order of the list decides, and spheres are on top.

Polygons and TicTacs are saved at every change like the ticks.

The row on top keeps the ticks and the polygons and TicTacs with their colors under a name:

- **Save as…** asks for the name, and before it replaces a saved one.
- Choosing a name in the list shows it at once. When the current ticks and shapes are not saved
  under any name, it asks first, because they would be lost.
- The list shows the name of the saved keypoints equal to the current ones, and none after a change.
- **Delete** asks and removes the name; the current ticks and shapes stay.

The window does not block the application: move it aside and read the names of the points in the
image, or go to another frame.

**Show rectangle** (or the key **R**) above it is a toggle of its own, also off at every start, and works with or
without Show Keypoints: the smallest upright rectangle around all points of each aircraft. It is
**green** when all of them are inside the image, whether the aircraft hides them or not, and
**yellow** when at least one is outside the image or behind the camera.

The status line shows its width and height after the pixel under the cursor, for example `rectangle 127 x 38 px`:
whole pixels of the image shown, at every zoom, with the part beside the image. With several
aircraft it names the type of each, those in the image first and of them the nearest one first,
and only counts those after the third (`+2`). In a narrow window the text is cut with `…`; its
tooltip has all of it.

`mesh-simple.json` is the simplified outer surface of the aircraft, written into the model
folder by the same `prepare-keypoints`. A point is hidden when that surface crosses the line
from the camera more than 0.3 m before it, as some points sit a little under the surface. It
needs only `scene.json`, so it works for frames without images too. The surface follows the
wing bend or the tilt of the rotor, but the flaps, gear and rudders stay as saved in the model, so a point right next
to them can be wrong now and then. Clouds, terrain and other aircraft do not hide points.

A sphere (`r > 0`) is the outline of the real
sphere, filled cyan at 10 % with a cyan rim, and grows with the zoom. Points behind the
camera are left out. When nothing can be drawn (no `scene.json` in the frame, no
`keypoints-simple.json` for a model) the status line says why.

The **keypoint slider** right under the frame slider picks the frame whose keypoints are
drawn. It offers every frame folder with a `scene.json`, also the ones without images
(which the frame slider does not show), and it is enabled only while Show Keypoints
or Show rectangle is on.
Its label names the frame, for example `keypoints: frame7  (8 / 40)`.

- It starts on the frame shown, and follows the frame slider: whenever another frame is
  shown (dragging, `,` and `.`, playback, another animation), it moves to the same frame.
  When the frame shown has no `scene.json`, it stays where it is, nothing is drawn and
  the status line says why.
- Dragging it alone keeps the image and draws the keypoints of the other frame over it. **←** and **→**
  do the same by one frame and stop at the ends. While the keypoints are hidden, the first press only
  shows them, as K does. In [Cycle](#cycle) the arrows move only what it shows just then.

### Custom keypoints

The **+** next to Show Keypoints opens a window with the 3D model of an aircraft, where you add
points and spheres of your own. It starts with the main aircraft of the frame shown; the list on the
top right has every model with a `keypoints-simple.json` and a `mesh-simple.json`, the simplified
surface that is shown.

| Mouse and keys | |
| --- | --- |
| Drag with the left button | Turns the model |
| Drag with the middle button | Moves it |
| Mouse wheel | Zooms |
| Click on the cube in the top right corner | Looks from there: from the front, the back, the left, the right, the top or the bottom, and at an edge or a corner of the cube from between them. The place and the zoom stay |
| Click, while **Point on plane** is pressed | Adds a point right there on the surface |
| Esc | Releases **Point on plane**; else closes the window |

- **Bend** bends the model shown in this window, from the least to the greatest bend the aircraft has;
  it is gray for one that does not bend. For a helicopter it is called **Rotor tilt** and tilts the
  main rotor forward. The images keep the bend of their scene.
- **Point** and **Sphere** choose what is added next, and the two buttons under them are named after
  it. A sphere has its centre where you clicked and a radius of 1 m.
- **Point on plane** adds one point: press it, click on the aircraft, and it is released. A yellow line
  over the model asks for the click for 5 seconds, and again after a click beside the aircraft. It
  works on a bent wing too: the point stays at that place of the wing at every bend.
- **Point to space** asks for X, Y and Z, and for the radius of a sphere.
- They are called `Custom 01` to `Custom 99`, up to 99 for each model. The number of a deleted one is
  used again only after `Custom 99`.
- X, Y, Z and the radius of the one chosen in the list can be changed under it, and **Delete** removes
  it. They are metres with the wing not bent: X from the nose to the tail, Y to the right, Z up.

Show Keypoints draws them on every aircraft of that model, like the other keypoints: with the same
colors and tooltips. Once the window is closed they **blink**: half a second in that color, half a
second in blue. The rim of a sphere blinks between cyan and blue.

The **…** button lists them for the ticks, polygons and TicTacs. A point added on the plane moves
with a bent wing, one added to space stays exactly where you put it.

- **They are not saved.** Closing the application or choosing another models folder forgets them, and
  so are their ticks. A polygon or TicTac keeps the name, and leaves the point out until there is one
  called so again.
- They cannot be moved with the mouse in the image, only in this window.
- Show rectangle, the filter, Auto Approve, F1 to F6 and the mask do without them.
- The 3D model needs OpenGL 3.3. Without it the window says so, and points can only be added to space.

### Changing keypoints by hand

While **Show Keypoints** is on, the mouse changes the points of the frame shown. The left button no
longer moves the image then; the middle one still does.

| Mouse and keys | |
| --- | --- |
| Drag a point | Moves it. Points lying on each other are taken one by one, the first in `keypoints-simple.json` first |
| Drag beside the points | Draws a rectangle and selects the points in it (a white ring) |
| Drag a selected point | Moves all selected points together |
| Ctrl + click a point | Adds it to the selection or takes it out; a click beside the points selects none |
| Ctrl+A | Selects all points drawn of every aircraft with a part in the image, also those of its points that lie beside it |
| Right click a point | A menu for all selected points: **Visible**, **Hidden**, or **Reset** to the computed place and visibility |
| Ctrl+Z | Takes back the last change, then the one before it. Going to another frame or switching Show Keypoints off forgets them |
| **Shift+R** or the **↺** next to Show Keypoints | Asks, then takes back all changes in the frame shown, also of points that are not ticked. Ctrl+Z brings them back |

- Only the points drawn can be changed, and only while the keypoint slider is on the frame shown
  and nothing is playing. In [Cycle](#cycle) only in a pause with the points on screen.
- Polygons, TicTacs, the label and Show rectangle follow a changed point. Both circles of an engine
  (`MOTORSPHERE_0` and `MOTORSPHERE_BACK_0`) move by as much as its point (`MOTOR_0`) and keep their
  size; they do not turn. The filter, F1 to F6 and the mask still use the computed points.
- A point outside the image is red, whatever its visibility.
- A changed point, moved or with its visibility set, blinks until it is reset: half a second
  in its color, half a second in violet. All of them blink together.
- An animation with at least one changed point, in any of its frames, has a filled **K** in its row,
  left of the tags. It comes with the first change and goes with the last one. Files changed by
  something else are noticed by Ctrl+R or a page change.

Every change is saved at once into `keypoints2d-manual.json` next to `scene.json`. It holds only the
changed points, and goes away with the last one:

```json
{
  "image_size": [1672, 941],
  "aircraft": [
    {
      "id": "aircraft-16",
      "keypoints": [
        {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.725, "visible": true}
      ]
    }
  ]
}
```

- `id` is the `aircraft[].id` of `scene.json`. An aircraft without one of its own cannot be changed.
- `x` and `y` are pixels of an image of `image_size` (the `output_size_px` of `scene.json`, else the
  size of the image shown), from its top left corner. They may lie outside the image.
- `visible` is `null` for a point that was only moved and has no known visibility (a gray one).
- A file with other content is never changed; the status line says so. Rendering into the same
  folder again does not move the points saved here.

### Zoom to an aircraft

The buttons **F1** to **F5** in the bar above the image, and the same keys, zoom to an aircraft
of the frame shown. F1 is the one nearest to the camera, in the same order as the colors of the
aircraft mask. Its rectangle (that of Show rectangle, which need not be on) goes to the middle, as
large as it can be with at least 10 % of the width and height of the image area free on each side.

**F6** zooms the same way to all aircraft together: to the rectangle around the rectangles of all
of them, also of a sixth and further one. It is enabled whenever there is at least one.

- Only aircraft whose rectangle reaches into the image count. The buttons without an aircraft
  are disabled, all of them without a `scene.json` or a models folder.
- The button stays pressed: every other frame or animation shown, also while playing, zooms to the
  aircraft with the same number, or to all of its aircraft. A frame without it is shown whole, and the choice stays.
- Another button switches to its aircraft. The pressed one again releases it and shows the whole
  image. Nothing is pressed after a start.
- The mouse can change the zoom at any time; it holds until the next frame is shown.
- An aircraft right at the camera can have a rectangle hundreds of images wide. What lies more
  than two image sizes beside the image is cut off for the zoom.

### Camera focus

The checkbox in the bar above the image, off at every start, shows the image as if a camera
had focused at one distance: that part is sharp, and everything in front of it and behind
it gets more and more blurred. It needs `render.z.png` in the frame; without it the checkbox
is disabled and the image stays as it is. Nothing is written to the disk.

- The **upper slider** is the distance in focus, logarithmic from 1 m to 10 km, with infinity
  at its right end. The status line shows the distance of the point under the cursor, so you
  can read there what to set.
- The **lower slider** is how much around that distance is sharp. The label shows it, for
  example `80 – 125 m` at 100 m. It grows with the distance: the same position gives
  `800 m – 1.2 km` at 1 km.

The blur starts at zero at the edges of the sharp part and grows with the distance like in a
lens, up to a radius of 0.84 % of the image width (14 px at 1672 px). A real lens has nearly
everything sharp at hundreds of metres, so the blur is stronger here on purpose.

- All visible layers are blurred together. Keypoints and rectangles stay sharp.
- While a slider is dragged, the blurred part is computed at half the size; the full quality
  follows when it is released. Playback waits for every frame, so it can be slower than 10 fps.
- `render-photo.png` is made from the render by an AI. Where its outlines moved, a thin sharp
  or blurred edge can appear around an object. Propellers and light beams are blurred by the
  distance of what is behind them.

### Aircraft mask

**Mask (M)** in the Layers panel, or the key **M**, is a toggle, off at every start. While it is on, every
aircraft in the frame is filled with one color over the image; everything else stays as it
is. The mask is made of the images of single aircraft: PNG files with `aircraft-<number>` in
their name, like `aircraft_aircraft-15_sun.png`, whether their layers are shown or not. Their
alpha is kept. The mask exists only in memory and nothing is written to the disk;
a [compressed](#compress) frame has it as `mask.jxl`, which is shown instead.

- **Colors:** a fixed palette of 25 (0 to 24). The aircraft nearest to the camera gets color 0
  (red), the next one color 1, and so on, so a color belongs to the order and not to an
  aircraft. Beyond 25 aircraft the colors repeat.
- **Order:** by the distance from `camera.position` in `scene.json` to the middle of the
  aircraft, which is the middle of the box around its keypoints in the models folder. Without
  that model `aircraft[].position` is used, which lies at the nose. The aircraft are drawn
  farthest first, so a nearer one covers those behind it.
- **Hidden parts:** only aircraft hide each other. An aircraft behind a hill, a building or a cloud is
  whole in the mask. `render.z.png` cannot tell: the renderer writes clouds and even thin haze into it
  like a solid surface, so aircraft in plain sight would be missing.
- The status line says when something is missing: without `scene.json` the colors go by the aircraft
  number.

The arrow on the button picks how the mask is shown, and turns it on:

- **Mask:** all the time.
- **Mask 2:** it blinks, half a second with the mask and half a second without it, also while
  playing.

The button shows the one picked, and **M** switches it on and off. Every start begins with Mask.

The mask stays sharp with the camera focus on, and keypoints are drawn over it.

### Cycle

**Cycle** in the combo next to Layers compares the render with the photo and both with the keypoints.
It shows one image alone, again and again, longer without the keypoints:

| | Image | Keypoints | Lasts |
|---|---|---|---|
| 1 | `render.png` | no | 1 s |
| 2 | `render-photo.png` | no | 1 s |
| 3 | `render-photo.png` | yes | 0.5 s |
| 4 | `render.png` | yes | 0.5 s |

- The eyes and **Show Keypoints** show the phase on screen. Show Keypoints and Show rectangle cannot be
  pressed meanwhile; afterwards they are what they were before.
- **C** pauses it, and again lets it go on. In a pause with the keypoints on screen they can be
  [changed by hand](#changing-keypoints-by-hand); while Cycle runs they cannot. The combo says
  **Paused** then.
- Cycle goes on in the next animation, from its first phase. A pause holds there too, in the same
  phase, so you can change the points of one animation after another.
- **Default** ends it with the preset, **Custom** with the layers as they were before. A click on an eye
  or R and a moved layer end it as well, with what was on screen.
- A phase whose image the frame does not have is left out. With neither image the Default layers stay,
  and the status line says so. It also says why there are no keypoints.
- The camera focus and the [mask](#aircraft-mask) work as usual. Every start begins with Default.

### Review log

`ai-mod-config.json` in the animation folder (times are local, with the UTC offset):

```json
{
  "approved": true,
  "approved_changed_at": "2026-11-24T06:35:12+01:00",
  "marked_for_deletion": false,
  "marked_changed_at": "2026-11-24T06:35:12+01:00",
  "prompts": [
    {"prompt": "convert_autumn.md", "frame": "frame3",
     "queued_at": "2026-11-24T06:36:40+01:00", "queue_file": "3f9a0c1d2e4b5a67.md"}
  ]
}
```

`approved_changed_at` changes with every approve and un-approve, `marked_changed_at` with every
deletion mark set or removed; what was never set is not there. `prompts` gets one entry per Add. A
prompt taken out of the queue again stays there with the time in `removed_at`. Other keys in the
file are kept.

### Auto Approve

**Auto Approve** decides about every gray animation in the list, on all pages; with a
[filter](#filter) only about those it lets through. It needs the models folder. It takes two steps:

1. The dialog checks the animations as soon as it opens and says how many it would approve and how many
   it would mark for deletion. Change the limits and it counts again at once. **Nothing is written yet**:
   **Cancel**, Esc or closing the dialog leave everything as it was.
2. The button with both numbers (**Approve 613, mark 189**) stores the decisions and queues the prompts.
   It also remembers the limits. Enter in a field only takes the number.

| Field | Default | An aircraft does not fit when |
|---|---|---|
| Small aircraft up to | 256 x 256 px | its rectangle is at most that wide and high, but not entirely inside the image |
| Overflow at most | 20 % | it is larger and more than that part of the rectangle's area is outside the image |
| Max overflow top, right, bottom, left | 1000 px | the rectangle reaches further than that beyond this side |

- The rectangle is the one **Show rectangle** draws, with the points changed by hand. Every aircraft
  that reaches into the image must fit. One that also reaches behind the camera does not.
- An animation is judged by its first frame with `render.png`. When it fits, it is approved and gets a
  prompt as with **S**. Otherwise it is marked for deletion, also when no aircraft is in the image.
  Nothing is deleted.
- An animation that cannot be judged (no `render.png`, as when it is [compressed](#compress), no
  `scene.json` or no model) stays gray.
- The animations are not shown meanwhile. In the second step **Stop** or Esc ends it after the animation
  it is on; what is decided by then stays. The summary names the animations without an aircraft, those
  approved without a prompt, those whose prompt [lacks something of the scene](#prompt-queue) and those
  not judged.
- An animation that something else decided about between the two steps is left as it is.

Go through the list afterwards (**Ctrl+↑** and **Ctrl+↓** go from one marked animation to the other)
and change what you do not agree with (**D**, **S**), then press **Delete Selected**.

### Compress

**Compress** in the left panel saves space: it turns the PNG images of the listed animations into five JPEG XL
files each and then **permanently deletes all their PNG images** (no Recycle Bin). With a [filter](#filter)
it takes only those it lets through, on all pages. It needs the models folder.

| New file | Made of | Compression | Effort (1 to 10) |
|---|---|---|---|
| `mask.jxl` | the images of single aircraft: the mask as **M** shows it | lossless | 7 |
| `render-photo.jxl` | `render-photo.png` | lossy, 90 % | 10 |
| `render.jxl` | `render.png` | lossy, 90 % | 10 |
| `render.z.jxl` | `render.z.png`, whole | lossless | 7 |
| `z.jxl` | `render.z.png`, every n-th pixel: a [reduced depth image](#reduced-depth-image) for the export | lossless | 7 |

`compressed.json` beside them says that they are complete and where each aircraft is in the mask. The
dialog shows the compression, which is fixed; only the range **From**, **To** and **z.jxl, every n-th pixel**
(1 to 16, at first 4) can be changed. The last one is remembered, and Export has the same.

- **Another n for animations compressed already:** run Compress again. It makes `z.jxl` anew of `render.z.jxl`
  and changes nothing else. So it does when `z.jxl` is missing.
- A `render.z.png` that is much smaller than the scene says is refused, and the animation stays as it is.

- **This cannot be undone.** `render_scene.png` and the images of single aircraft are gone, and the render
  stays only as the lossy `render.jxl`. So no prompt can be added any more, by Add, S, Alt+S or Auto Approve,
  and no new photo made. Everything else works as before: the layers, the mask, the distances, Cycle, the
  keypoints, the tags and the export. The dialog asks once more before it starts.
- **Only PNG images are deleted**, in the frame folders with images. `scene.json`, the tags, the review, the
  keypoints changed by hand, JPG images and all other files stay.
- **An animation without `render-photo.png` is left as it is**, and so is one that lacks `render.png`,
  `render.z.png`, `scene.json` or the images of its aircraft, or whose prompt still waits in the queue or
  is being processed. The summary says which and why.
- The PNG images are deleted only after the new files of the animation are written, read again from the disk
  and compared: the lossless ones must be the same, the lossy ones close to the original.
- **Stop** or Esc finishes the animations being compressed and starts no more. A full disk does the same. Run
  it again to go on: what is compressed already is skipped, and an interrupted animation is finished. A PNG
  image newer than the compressed ones, such as another photo, is not deleted; the summary names it.
- Up to 16 processes work at once, half of the logical processors at most. As a rough guide, 1000 animations with one frame of images take
  17 minutes and shrink from 8.9 GB to 2.5 GB.

### Export

**Export → Export…** writes a dataset of the listed animations into another folder; with a
[filter](#filter) only of those it lets through, on all pages. It needs the models folder. Nothing in
the folder with the renders changes.

| Field | Default | What |
|---|---|---|
| Folder | the last one | Where to export. It must not be, hold or lie in the folder with the renders or the models |
| render-photo.png | Lossy, 90 % | How the photo is compressed, with the greatest effort; it cannot be changed. 90 % is visually lossless |
| render.z.png | Lossless | How the depth image is compressed; it cannot be changed |
| z.jxl, every n-th pixel | 4, then the last one | How much the depth image is [reduced](#reduced-depth-image), 1 to 16; 1 keeps every pixel. Compress has the same |
| Mask | Lossless | How the aircraft mask is compressed; it cannot be changed |
| Animation must have at least one tag | on | Only says so: an animation without a [tag](#tags) is not exported |
| Animations From, To | all | Which of the listed animations, in the order of the list; both are included |

The depth image and the mask are lossless: a distance is one number in three color channels, so at
90 % nearly every pixel would be wrong, typically by kilometres. A lossless mask is also the smaller one.

- **The images of a [compressed](#compress) animation are copied** as they are, which is much faster and gives
  the same dataset. `render.jxl` and `render.z.jxl` are not exported. When `z.jxl` is missing or has another n than
  the dialog, it is made of `render.z.jxl`; nothing changes in the folder with the renders.

- **The aircraft models are checked first**, as soon as the dialog opens: every model needs a usable
  `keypoints-simple.json`, `keypoints-description.json` and `mesh-simple.json`. A problem shows in the
  dialog with the number of animations it concerns, and **Export** is off while the chosen range uses such a model. **Check
  again** looks once more after you added the file.
- **An animation that lacks something is not exported**: the photo, the depth image, the images of the
  aircraft, `scene.json` or a tag of the image. The summary and `export-log.txt` in the target folder say which and why;
  every export adds an entry to that file.
- **All images but `z.jxl` have the size the scene says**, `output_size_px`. In a smaller photo or depth image the
  last column and then the last row are repeated until it has it. The log says how many photos that
  were, and names those that lacked more than 8 columns or rows. An animation with a larger image is not
  exported.
- A folder of the same name in `data` is **deleted and made again**; the dialog says how many there
  are. The new one takes its place only when it is complete. Other folders there stay.
- An `index-extended.json` that is not one of an export, or has another version, is never overwritten: **Export**
  is off and the dialog says why.
- **Stop** or Esc finishes the animations being exported and starts no more. A full disk does the same.
- The folder is remembered. Up to 16 processes work at once, half of the logical processors at most.
  As a rough guide, 1000 animations with 40 frames of 1672 x 941 take 11 minutes, compressed ones
  3 minutes, and 3 GB, almost half of it for the status bar of the [viewer](#viewer).

The target folder then holds:

| Name | What |
|---|---|
| `data/` | A folder for every animation, see below |
| `aircraft/` | A folder for every aircraft model the exported animations use, with its `keypoints-simple.json`, `keypoints-description.json` and `mesh-simple.json`. An older one is deleted and made again, others stay |
| `index/index.json` | The names of the folders in `data`, read quickly also with many thousands of them, see [below](#indexjson) |
| `index/index-extended.json` | What is in those folders, to search them, see [below](#indexjson) |
| `manifest.json` | The name of the project and the paths of the license and of both indexes |
| `LICENSE.txt` | The license of the dataset |
| `viewer.html`, `viewer/` | A page to look at the dataset in a browser, see [below](#viewer) |
| `export-log.txt` | An entry for every export |

`manifest.json` and `LICENSE.txt` are copied from the folder `html` of this repository, over older ones.
**Change the name of the project and the license there**; the viewer shows both when it opens. The license is
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/): anybody may do anything with the dataset. It
gives away only the rights you have, so not those to the 3D models or the logos of the airlines of others.
The program and the viewer have the license in `LICENSE`.

Every animation gets a folder of its name in `data`:

| File | What |
|---|---|
| `render-photo.jxl` | `render-photo.png` of the first frame that has one, as JPEG XL (without its metadata, but see below) |
| `z.jxl` | Every n-th pixel of `render.z.png` of that frame, see [below](#reduced-depth-image). In clouds and haze it has their distance, not that of the aircraft behind them |
| `mask.jxl` | The mask as **M** shows it, with its alpha (see [Aircraft mask](#aircraft-mask)) |
| `scene.json` | The one of that frame, unchanged |
| `keypoints2d.json` | The keypoints of that frame in the image, see below |
| `scene-animation.json` | `{"scenes": […]}`: the `scene.json` of every frame that has one, also of those without images, in the order of the frames |
| `keypoints2d-animation.json` | `{"frames": […]}`: a `keypoints2d.json` for each of them |

#### Reduced depth image

`z.jxl` has every n-th pixel of every n-th row of the depth image, from the first one on: in Python
`depth[::n, ::n]`. With n = 4 an image of 1672 x 941 has 418 x 236 of them, in about a tenth of the
bytes. No file says n: it follows from the size of the photo, separately for the width and the height.
To get the distances of all pixels:

1. **Decode first**: `R * 65536 + G * 256 + B` centimetres, alpha 0 is infinity. A mean of two colors is no
   distance.
2. The sample `i` lies exactly at the pixel `i * n`. Most functions that resize an image, such as `cv2.resize`,
   take the middle of a block instead and shift the result by 1.5 pixels.
3. Compute the pixels between them with a bicubic (Catmull-Rom) curve, kept within the four nearest samples.
4. Take the nearest sample instead where one of the 4 x 4 samples around is infinity or `FF FF FF`, and where
   the four nearest differ by more than 25 %: that is the edge of something.

The application and the viewer do just that (`core/depth.py`). Measured on ten renders with n = 4, half of the
pixels are wrong by less than 0.03 %, nine tenths by less than 1.1 %. The rest are edges and details
thinner than n pixels, which the samples do not have.

#### The other files

All three images have in their metadata the copyright `www.pilandrome.com` (Exif `Copyright`, XMP `dc:rights`)
and the license CC0 1.0 Universal with its address (XMP `xmpRights:UsageTerms`, `xmpRights:WebStatement` and
`cc:license`; Exif has no field for it). Both are `RIGHTS` in `core/frame_pictures.py`: change the license there and in
`html/LICENSE.txt`. There are no other metadata, and the files of [Compress](#compress) have the same.

```json
{
  "image_size": [1672, 941],
  "aircraft": [
    {
      "id": "aircraft-18",
      "model_id": "a320",
      "keypoints": [
        {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.725, "visible": true, "distance": 41.873},
        {"name": "MOTORSPHERE_1", "x": 588.104, "y": 487.95, "visible": false, "distance": 38.206, "radius": 29.871}
      ]
    }
  ]
}
```

- All keypoints of the models are there, also [your own](#custom-keypoints) and those not ticked in the
  Keypoints dialog. [Changes by hand](#changing-keypoints-by-hand) count.
- `x` and `y` are pixels from the top left corner of an image of `image_size`, the size of all the
  images. A point beside the image keeps its place there; one behind the camera is left out.
- `visible` is `false` when a part of its own aircraft hides the point. Other aircraft, terrain and
  clouds do not count, nor does the edge of the image. Of a sphere its centre counts, which mostly lies
  inside the aircraft.
- `distance` is the straight line from the camera in metres, as in `render.z.png`; of a sphere to its
  centre, and of a point moved by hand from where the model has it.
- `radius` in pixels is only there for a sphere. It is that of a circle, without the stretching of a
  sphere towards the edges of the image.

#### index.json

It is small, with one line for every folder. The path of one is `pathPrefix` and its name:

```json
{
  "version": "1.0.0",
  "pathPrefix": "./data/",
  "folders": [
    "2026-12-26-14-38-10-LKPR-takeoff"
  ]
}
```

`index-extended.json` has the same folders in the same order, also with one line for each. Here it is with
more of them:

```json
{
  "version": "1.0.0",
  "folders": [
    {
      "path": "./data/2026-12-26-14-38-10-LKPR-takeoff",
      "original_folder_name": "2026-12-26-14-38-10-LKPR-takeoff",
      "tags": [1],
      "output_size_px": [1672, 941],
      "focus_rectangle": [492, 100, 890, 266],
      "airport": "LKPR",
      "camera": {
        "location": [-4904.021, 3051.057, 774.343],
        "rotation": [1.05972, 0.05745, -2.35807],
        "fov_deg": [72.359, 44.744]
      },
      "weather": {"visibility_km": 82.646, "sampled_local_time": "2020-08-12T17:08+02:00"},
      "controls": {
        "Sun_azimuth_deg": 256.058,
        "Sun_elevation_deg": 30.308,
        "Cloud_type": 0,
        "Cloud_coverage_pct": 0,
        "Cloud_base_m": 697
      },
      "aircraft": [
        {
          "id": "aircraft-04",
          "model_id": "dhc 6 otter",
          "type": "DHC-6 Twin Otter",
          "operation": "takeoff",
          "livery": {"id": "avianca", "name": "AVIANCA"},
          "distance": 63.15,
          "rectangle": [492, 100, 890, 266],
          "location": [-4862.324, 3018.12, 755.469],
          "rotation": [0.0, 0.0512, -0.52391]
        }
      ]
    }
  ]
}
```

- Exporting an animation again replaces its entry, found by `original_folder_name`; all others stay. The
  entry of a folder you delete by hand stays too.
- `location` is in metres from the centre of the airport: east, north and above the sea. `rotation` is
  in radians, around X, then Y, then Z. For the camera both come from its matrix `position` in
  `scene.json`, whose own `location` and `rotation` are relative to the camera's parent.
- `fov_deg` is the field of view of the camera in degrees, horizontal and vertical, across the whole
  image. It comes from the `projection_matrix`; the first number is `FOV_deg` of the `controls` in
  `scene.json`. The status line shows the diagonal one, which follows from them:
  `2 · atan(√(tan²(horizontal / 2) + tan²(vertical / 2)))`, here 80°.
- `aircraft` lists those **seen in the image**, the main one first, then by their distance.
  `rectangle` is around the visible pixels of one, `focus_rectangle` around those of all: left, top,
  right, bottom, the last two just outside. Without any it is `null`.
- `distance` is from the camera to the middle of the aircraft in metres.
- `operation` is `takeoff`, `approach` or `flyby` (`flight` in `scene.json`). `model_id` is the folder in
  `aircraft`.
- `tags` are the [tags](#tags) of the image. What a scene lacks is `null`.

#### Viewer

`viewer.html` in the target folder shows the dataset: open it with a double click. It needs no internet
and nothing installed, only a current **Firefox, Chrome or Brave**; Edge cannot show JPEG XL images and
the page says so. It only reads: nothing in the dataset changes.

- First it shows the name of the project with the license, and after **OK** the keys. Another **OK** and it can be
  used; the first image is read meanwhile.
- Every window can be dragged by its title.
- On the left are the folders with their tags, a hundred on a page. The first one of a page shows at
  once, a click shows another, **↑** and **↓** go to the one before and after, also on another page.
- **Light** and **Dark** above them are the colors of the page. The place around the image stays dark.
- The inner edge of both panels can be dragged. The left one is 220 to 700 pixels wide, the right one 240
  to 520; dragged below that a panel hides. The buttons with an arrow at the sides of the image, blue
  while the mouse is over their panel, hide and show them too.
- The wheel zooms at the mouse, dragging moves the image. The names of the keypoints near the mouse show
  beside it, each with `[visible]`, `[occluded]` or `[off-screen]` as in the app.
- The bar under the image is the status line of the app: the zoom, the diagonal field of view, the pixel under
  the mouse with its color and distance from the camera, and the size of the rectangles. The color is that
  of the exported image, so in a lossy photo it can differ a little from the app.
- The card **Info** has the airport, the local time, the weather and the aircraft from `index-extended.json`.
- The card **General** has the rest:

| Control | Key | What |
|---|---|---|
| `mask.jxl` | M | The eye shows and hides the layer; at the start it is hidden |
| `render-photo.jxl`, `z.jxl` | | The same. The depth lies under the photo, so hide the photo to see it |
| Show Rectangle | R | A rectangle around every aircraft, as in the app |
| Auto Focus | F | Zooms to all aircraft, also of the folders you open next; again: the whole image |
| Show Keypoints | K | The keypoints with the changes by hand, in the colors of the app |
| + | | [Custom keypoints](#custom-keypoints) on the 3D models. They show on every aircraft of the model in all folders |
| … | | Which keypoints are drawn, polygons, TicTacs and saved sets of them, see [Keypoints](#keypoints). The sets saved in the app as **default** and **basic** are there from the export; until you change something, default is in use. You can save others under these names, and **Delete** brings back those of the dataset |
| Keypoints animation | ←, → | Moves the keypoints, with the polygons, TicTacs and spheres, through the frames before and after the photo, as a rule from 2 s before it to 1.9 s after it. The images, the rectangles and the status bar stay those of the photo. Another folder starts at the photo again. While the keypoints are hidden, the first press of an arrow only shows them |

A tooltip on a button tells its key.

Your keypoints, polygons, ticks and sets are kept **in that browser** (its `localStorage`), not in the
dataset, and so are the colors of the page and the widths of the panels. They can get lost when the folder moves or the data of the browser are deleted.

Browsers do not let a page opened from a folder read JSON, so the export writes what the page needs
as scripts too:

| File in `viewer/data` | What |
|---|---|
| `manifest.js` | The name of the project and the text of the license |
| `index.js` | The same as `index.json` |
| `index-extended/<n>.js` | The folders of `index-extended.json`, a thousand in each. The page reads only those it lists, so the tags, the card Info and the field of view can come a moment after the image |
| `folders/<animation>.js` | The keypoints in the image and in the aircraft, the camera and the rectangles |
| `animations/<animation>.js` | Where the aircraft and their keypoints are in every frame, with its time from the photo (from `offset_ms` in the `scene.json`; without it there is no animation) |
| `pixels/<animation>/<image>.js` | The three `.jxl` images once more, in base64. A page opened from a folder may show an image file, but not read its pixels, which the status bar needs |
| `models/<model>.js` | `mesh-simple.json` of the model |
| `models.js` | The names of the keypoints of every model |
| `sets.js` | The saved keypoints `default` and `basic`, as they were in the app at the last export. One that is not saved there is left out; without `default` the page starts with all keypoints |

Animations exported before there was a viewer have no such file: the page shows their images, but no
keypoints. Those exported before it had a status bar lack the color, the distance or the field of view
there, and those before it had an animation cannot move the keypoints. Export them again.

### Filter

**Filter**, next to Show rectangle, asks which animations the list on the left shows. Its funnel is
full while a filter is on and empty otherwise. Every row of boxes starts with **All**.

| Field | What it compares |
|---|---|
| Airport, Type | The end of the folder's name: `EGLL` and `approach` in `…-EGLL-approach` |
| Main aircraft | The type of the aircraft the picture was made of (`target_slot` in `scene.json`) |
| Aircraft in image | The types in `scene.json`. **All** the ticked ones must be there, others may be |
| Aircraft count | How many aircraft `scene.json` has |
| Main aircraft min. | Width and height in pixels of its rectangle (as Show rectangle draws it) within the image; 0 is any. It needs the models folder |
| Tags | The [tags](#tags) 1 to 9: **All**, or **Custom** with an [expression](#tag-expressions) such as `[1,2] and not 4` |
| Date, Time | The local date and time **in the scene**, not those of the render. Both ends count. A range may go over the new year or midnight |

- In a row one of the ticked values is enough (except for Aircraft in image), and all rows must
  fit. The dialog counts the animations that do at every change.
- **Apply** changes the list, **Cancel** does not. **Clear** empties the fields.
- **Save as…** keeps the fields under a name. Choosing a saved filter fills the fields, **Delete**
  removes it. The saved filters and the one applied last hold after a restart.
- The pages, the arrows, D, S, the tags and Alt+S work with the animations listed. The open one
  stays when it fits, otherwise the first one that fits opens.
- The list never changes by itself: a row stays after a new tag until Apply or Ctrl+R.
- **Delete Selected** deletes only marked animations that are listed. It says how many the filter
  hides; those stay, marked.
- An animation without what the filter asks for, such as `scene.json`, is left out. The first frame
  with an image speaks for the animation.

Everything but the airport and the type has to be read from the files first. That happens in the
background, and the list or the dialog shows how far it is. For 17,000 animations the first time
takes about 40 seconds, and the first filter by size about 20 more. The result is kept in the user's
cache folder, so later starts take a few seconds: they only read the scenes that changed.

#### Tag expressions

With **Custom** in the row Tags, a field takes a logical expression:

| Written | Finds the images |
|---|---|
| `3` | with the tag 3, alone or with others |
| `[1,2]` | with at least one of these tags |
| `none` | without any tag |
| `1 and 4`, `1 or 4`, `not 4` | with both, with one of them, without the tag (also those without any) |
| `(1 or 2) and 3 and not [4,7]` | with 3, and 1 or 2 with it, but neither 4 nor 7 |

`not` comes first, then `and`, then `or`; round brackets change that. Upper and lower case are the
same. An empty field finds everything. While the expression is wrong, the dialog says where in
place of the number of animations, and neither Apply nor Save as… works. **Info** opens a window
with many more examples, which can stay open beside the dialog.

### Tags

**1** to **9** switch the tags of the image shown on and off: the first press gives the tag, the
same key again takes it away. An image can have any of them at the same time. **0** takes them all
away. The animation stays selected, so that more tags can follow; ↓ goes to the next one. The
numbers appear in the row left of the thumbs-up. The tags have nothing to do with the approval.

They are stored at the beginning of `tags.json` in the frame folder, next to `scene.json`, each as
an entry of its own:

```json
[
  {"name": "grade", "value": 1},
  {"name": "grade", "value": 3}
]
```

Other entries in the file are kept, and the file goes away with its last entry. A file with other
content is not overwritten: the status line says so. With several images in an animation each has
its own tags, and the row shows those of the first tagged image. On Windows the top row of a Czech
keyboard works without Shift too (`+ ě š č ř ž ý á í é`).

### Grading by an agent

The tags **1** to **3** are also grades. They say how well the aircraft in `render-photo.png` still
fits `render.png`, and with it the keypoints:

| Tag | Meaning |
|---|---|
| **1** | It fits. A shift that is small for the size of the aircraft is fine. |
| **2** | It is beside its place, or has a small made-up detail. |
| **3** | It cannot be used: most of the aircraft is outside the image, or a part of it is made up. |

An image with several aircraft gets the worst of their grades. When the agent hesitated between two
grades, the image gets the better one and the tag **4** beside it: write 4 in the [filter](#filter) to go
through them, and press **4** to take it away once you have decided. An obviously unreal photo, such as
a giant aircraft parked among houses, gets the tag **5** beside its normal grade. `prompt_queue/tag_prompt.md` is a
prompt for an agent (Claude Code) that gives these tags: tell it to follow that file. It asks for one
of the saved filters and grades the images of it that have none of the three tags. The folder
`prompt_queue` is not in the repository, so neither is the prompt.
The agent uses these commands, which read the folders and filters from the settings of the app and
print JSON:

```
uv run python -m ai_mod_painter.tagging filters
uv run python -m ai_mod_painter.tagging prepare --filter my_filter
uv run python -m ai_mod_painter.tagging apply --out <the folder prepare printed>
```

- `prepare` makes a picture of every aircraft: the render, the photo, the photo with the outline from
  `render_aircraft.png` or `mask.jxl`, and the whole photo. It measures how far the whole aircraft moved and how many
  of its points lie in the image, and writes batches of 24 images into
  `prompt_queue/tagging/<date and time>/`. An image it cannot compare is named with the reason.
- `apply` checks the results of the agents and writes the tags, 4 and 5 included. An image that has a grade by then
  keeps it, and so do all other tags. `applied.json` in the same folder lists what was written, with
  the reasons. It can run again and again: the prompt runs it after every batch, once the results of
  the batch are checked. Press Ctrl+R in the app to see the new tags.
- `prepare --check` takes the images that already have a grade, without telling it. `apply` then
  lists the differences and writes nothing. The examples in `assets/tag_examples` are left out.

### Shortcuts

| Key | Action |
|---|---|
| Space | Play / Stop |
| ↑ / ↓ | Previous / next animation (across pages; stops at the first and the last) |
| Ctrl+↑ / Ctrl+↓ | Previous / next animation marked for deletion (red row; across pages, only those the filter lists); nothing when there is none in that direction. Right after opening a folder or Ctrl+R it only says so until the marks of all pages are read |
| ← / → | The keypoints of the previous / next frame over the same image (the keypoint slider, stops at the ends); hidden keypoints are shown first |
| `,` / `.` | Previous / next frame (wraps around) |
| D | Trash of the selected animation (gray or green row turns red and its prompt leaves the queue, red turns gray), then the next animation |
| S | Approve the selected animation (never takes an approval back), pick a random prompt for the season of the frame's `weather_time` (see [Prompt queue](#prompt-queue)) and Add it for the frame shown, then the next animation; without such a prompt, without `weather_time` or without `render.png` in the frame it only approves and moves on; an approved animation with a prompt gets no other one (use Add); while the animation is still loading it does nothing |
| M | Show / hide the [aircraft mask](#aircraft-mask) |
| C | Pause [Cycle](#cycle) / let it go on |
| K | Show Keypoints on / off (see [Keypoints](#keypoints)); nothing while [Cycle](#cycle) runs or pauses |
| R | Show rectangle on / off; nothing while [Cycle](#cycle) runs or pauses |
| Shift+R | Asks, then takes back all manual changes of the keypoints in the frame shown (see [Changing keypoints by hand](#changing-keypoints-by-hand)) |
| Ctrl+A | Select all keypoints drawn, to move or change them together |
| F1 – F5 | [Zoom to an aircraft](#zoom-to-an-aircraft), F1 to the nearest one; again: the whole image |
| F6 | Zoom to all aircraft together; again: the whole image |
| Alt+S | S on every gray row of the page, top first (green and red rows are skipped), each with the first frame with `render.png` when the frame shown has none; see [Alt+S](#alts) |
| Ctrl+Z | Take back the last manual change of the keypoints (see [Changing keypoints by hand](#changing-keypoints-by-hand)) |
| Ctrl+Space | Show / hide `render_aircraft.png`, like a click on its eye; nothing when the frame shown has no such image (Watch Me Recorder also uses Ctrl+Space while it runs) |
| F | Zoom to fit |
| 1 – 9 | Give the image shown this [tag](#tags); again: take it away |
| 0 | Take all its tags away |
| Ctrl+1 | 100 % |
| Ctrl+R | List the folder again (new animations, frames, files and prompts; keeps the page) |
| Ctrl+O | Open folder |

The arrows, D, S, M, C, K, R, 0 to 9, F1 to F6, Alt+S, Shift+R, Ctrl+A, Ctrl+Z, Ctrl+↑, Ctrl+↓ and Ctrl+Space work wherever the focus is in the window;
only the text fields keep the arrows (also with Ctrl), letters, digits, Ctrl+A and Ctrl+Z for typing (the others work there too).

### Alt+S

Alt+S does what S does on every gray row of the page shown, one row after the other: it
selects the row, waits until the animation is loaded, approves it and queues a prompt
for its season. The status line shows how far it is.

- It **stops on a gray row without `render.png` in any frame**. The row stays selected
  and gray. Decide with the thumbs-up or D, then press Alt+S again: rows that are done are green, so
  it goes on where it stopped.
- A row S approves **without a prompt** (no `weather_time`, no template for the season,
  an airport without prompts) does not stop it. The final message names such rows.
- After the last row it **selects the first row of the next page and stops** there.
  Press Alt+S again for that page. On the last page it stays where it is.
- Esc, another key of the table above, a click on a row, a page change, Ctrl+R,
  opening a folder or Delete Selected **cancels** it after the row it is on.

## Development

```
uv run pytest
uv run ruff check
uv run ruff format --check
```

The source is in `src/ai_mod_painter`:

- `core/` holds the folder model, the layer state, the Default layer preset and the phases of Cycle, the
  review file and deletion, the tags, the filter with its tag expressions and what it knows of the animations, the prompt queue, the image size check, the keypoint
  projection, which keypoints are hidden, those changed by hand and the polygons and TicTacs made of them, the camera focus, the aircraft mask, the
  export and the compression with their JPEG XL encoder, the compositor and the image cache.
- `ui/` holds the widgets.

The [viewer](#viewer) of an exported dataset is in `viewer-src`: TypeScript, React and Mantine. Vite
builds it into `html`, which the export copies and which is in git, so only who changes the viewer needs
Node.js (20.19 or later):

```
cd viewer-src
npm install
npm run check
npm test
npm run build
```

Commit `html` with every change of `viewer-src`. The computations of keypoints exist twice, in `core/`
and in `viewer-src/src/geometry`; `tests/viewer_golden.py` makes the results both are tested with, see
there what to do after a change.

The design and the decisions behind it are in `implementation-plan.md` and
`implementation-plan-2.md` to `implementation-plan-35.md`.
