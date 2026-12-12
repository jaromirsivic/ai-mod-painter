# Implementation plan 9: UTC time in prompts, no rain outside winter

Source: chat on 2026-12-12, after commit `ac427eb` ("Localize seasonal image prompts for
four airports and remove snowy Dubai variants") and the uncommitted deletion of
`convert.md` in all four city folders.
Status: **draft 1, approved (all four assumptions) and implemented 2026-12-12.**

## What changed in the templates

- **A new placeholder `{UTC_TIME}`**, exactly once in each of the 38 templates, in the
  sentence "Čas scény je {UTC_TIME} UTC." It lets the image generator decide whether it
  is dark enough to light the street lamps. The app does not fill it yet, so today every
  queued prompt still holds the literal `{UTC_TIME}`.
- **Each city has its own text** (a paragraph about the airport and its surroundings, the
  street lamp paragraph, and city-specific season paragraphs).
- **New rain variants** `convert_spring_light_rain`, `convert_autumn_light_rain` in every
  city (`convert_summer_light_rain` and `convert_winter_light_rain` were there before).
- **Dubai has no snow**: `convert_winter_deep_snow` and `convert_winter_light_snow` are
  gone from `dubai`; its winter is `convert_winter_no_snow` and
  `convert_winter_light_rain`.
- **`convert.md` (any season) is deleted** in all four cities (not committed yet). The
  app uses it when a frame has no `weather_time`, and the test
  `test_every_city_has_a_prompt_for_each_season_and_one_for_any` fails now (4 failed,
  148 passed).

Per city and season, the templates are now:

| Season | london, prague, insbruck | dubai |
|---|---|---|
| spring | `spring`, `spring_light_rain` | `spring`, `spring_light_rain` |
| summer | `summer`, `summer_light_rain` | `summer`, `summer_light_rain` |
| autumn | `autumn`, `autumn_light_rain` | `autumn`, `autumn_light_rain` |
| winter | `winter_no_snow`, `winter_light_snow`, `winter_deep_snow`, `winter_light_rain` | `winter_no_snow`, `winter_light_rain` |

## Goal

1. **`{UTC_TIME}` is always filled.** Add and S replace it with the frame's
   `random.weather_time` from `scene.json`, as `2020-02-01 14:37` (date and time in UTC;
   the template itself writes "UTC" after it). A frame without a usable weather time
   gets no prompt: the queue never holds an unfilled `{UTC_TIME}`.
2. **S picks no rain outside winter.** In spring, summer and autumn S leaves out the
   templates with `rain` in the name, so it queues `convert_<season>.md`. In winter it
   picks at random among all winter templates of the city, rain included (for Dubai:
   `winter_no_snow` or `winter_light_rain`).
3. **Dubai needs no special rule**: S only picks from the files in the city folder, and
   the snow templates are not there.
4. **No "any season" template.** Without `weather_time` there is neither season nor
   time, so S only approves and says why.

## Changes

### `core/prompt_queue.py`

- `UTC_PLACEHOLDER = "{UTC_TIME}"`; `fill_template(text, source, destination,
  utc_time)` also replaces it; `format_utc(time)` gives `YYYY-MM-DD HH:MM` in UTC (a
  time without a zone is taken as UTC).
- `enqueue(template, source, utc_time, queue_dir)` takes the time. The queue file name
  stays the hash of the image and template paths (the time is fixed for a frame).
- `RAIN_WORD = "rain"`, `RAIN_SEASONS = ("winter",)`; `season_prompts(prompts, season)`
  leaves out templates with the word `rain` when `season` is not in `RAIN_SEASONS`.
  `season` is no longer optional (the "any season" case goes away).
- Module docstring: the new placeholder and the rain rule.

### `ui/main_window.py`

- A helper reads the weather time of the current frame (`read_weather_time`) and
  returns it or an error text ("no weather_time in scene.json", or the
  `KeypointError` message).
- **Add** (button): reads the weather time first; without one it shows the error and
  queues nothing. The button stays enabled when the frame has `render.png` (reading
  `scene.json` on every frame change only for the button is not worth it); the error
  says why it did nothing.
- **S**: the weather time is required; without it it only approves and shows the
  error. The season comes from it as now, `season_prompts` already drops the rain.
  The message keeps "(winter, weather_time …)".

### Tests

- `test_prompt_queue.py`: `{UTC_TIME}` is filled; `format_utc` for `Z`, an offset and
  a naive time; `season_prompts` drops rain in spring/summer/autumn and keeps it in
  winter; the repository test becomes: every city has at least one template for each
  season after the rain rule, and every template holds `{SOURCE_IMAGE}`,
  `{DESTINATION_IMAGE}` and `{UTC_TIME}`.
- `test_main_window.py`: Add and S fill the time; Add without `weather_time` queues
  nothing and says why; S in summer with `convert_summer` and
  `convert_summer_light_rain` always queues `convert_summer`; S in winter picks rain
  too; the "no weather_time → `convert.md`" case becomes "only approves".

### Docs

- README, Prompt queue: the `{UTC_TIME}` placeholder, the rain rule, Add/S without a
  weather time; the S row of the key table.
- CLAUDE.md: the rain word joins the season words as a name rule of
  `core/prompt_queue.py`.

### Commit

One commit with the code, tests, docs and the deletion of the four `convert.md` files.
`assets/prompts_old/` and `assets/scripts/` stay out.

## Assumptions to confirm

1. **Rain in winter stays allowed** for S, also in Dubai (`convert_winter_light_rain`).
2. **The rain rule is only for S.** In the combo you can still choose
   `convert_spring_light_rain` and the others by hand and Add them.
3. **Time format `2020-02-01 14:37`** (no seconds, no `Z`, since the template adds
   "UTC").
4. **Add refuses a frame without `weather_time`** (message, nothing queued) rather than
   being disabled.
