"""Commands for an agent that grades images: ``python -m ai_mod_painter.tagging``.

``filters`` lists the filters saved in the app. ``prepare`` makes a picture of every aircraft
(``core/comparison.py``) in each image of a filter without a grade, and shares the images out
to batches. The agents look at the pictures and write a result file next to each batch.
``apply`` checks the results and tags the images; one with several aircraft gets the worst of
their grades, one the agent was not sure of the tag 4 as well, and an obviously unreal one the
tag 5. How to grade is said in the prompt that uses these commands, not here.

Nothing but ``apply`` changes the render output, and that only adds tags to images that have no
grade. After ``prepare --check``, which takes the images that have one, it compares the results
with the tags and writes none. Every command prints JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths

from ai_mod_painter import APP_NAME, ORGANIZATION
from ai_mod_painter.core.animation_filter import AnimationFilter, load_filter, load_saved
from ai_mod_painter.core.animation_index import Facts, load_facts, update_facts
from ai_mod_painter.core.comparison import ComparisonError, compare, read_image
from ai_mod_painter.core.keypoints import KeypointError, KeypointLibrary, aircraft_in_image
from ai_mod_painter.core.layer_presets import (
    AIRCRAFT_LAYER,
    MASK_LAYER,
    PHOTO_LAYER,
    RENDER_LAYER,
    image_of,
)
from ai_mod_painter.core.library import Frame, list_animations, scan_animation
from ai_mod_painter.core.prompt_queue import PROJECT_DIR, QUEUE_ROOT
from ai_mod_painter.core.tags import GRADES, TagsError, add_grade, read_tags

RUNS_DIR = QUEUE_ROOT / "tagging"
EXAMPLES_DIR = PROJECT_DIR / "assets" / "tag_examples"
BATCH_SIZE = 24
WORKERS = 4
RUN_FILE = "run.json"
LOG_FILE = "applied.json"
RESULT_SUFFIX = ".result.json"


class TaggingError(Exception):
    """Nothing can be done; the message is for the user."""


@dataclass
class Source:
    """The folders and filters the app has saved."""

    root: Path
    models: Path | None
    saved: dict[str, AnimationFilter]
    current: AnimationFilter
    cache_dir: Path | None = None

    @classmethod
    def from_settings(cls, settings: QSettings, cache_dir: Path | None = None) -> Source:
        def text(key: str) -> str:
            return settings.value(key, "", type=str)

        root, models = text("root"), text("models_folder")
        if not root or not Path(root).is_dir():
            raise TaggingError("the app has no folder with animations open")
        return cls(
            root=Path(root),
            models=Path(models) if models and Path(models).is_dir() else None,
            saved=load_saved(text("saved_filters")),
            current=load_filter(text("filter")),
            cache_dir=cache_dir,
        )

    def library(self) -> KeypointLibrary:
        if self.models is None:
            raise TaggingError("the app has no folder with aircraft models")
        return KeypointLibrary(self.models)

    def facts(self, sizes: bool) -> Facts:
        """Those of every animation. The file with them belongs to the app: only read here."""
        library = self.library() if sizes else None
        facts: Facts = {}
        if self.cache_dir is not None:
            facts = load_facts(self.cache_dir, self.root, library.state() if library else "")
        update_facts(list_animations(self.root), facts, library)
        return {path: facts[path] for path in list_animations(self.root) if path in facts}


def is_graded(folder: Path) -> bool:
    return not read_tags(folder).isdisjoint(GRADES)


def _write_json(path: Path, data: object) -> None:
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


# --- filters --------------------------------------------------------------------------------


def list_filters(source: Source) -> list[dict]:
    facts = source.facts(any(chosen.needs_sizes() for chosen in source.saved.values()))
    result = []
    for name, chosen in source.saved.items():
        found = [path for path, known in facts.items() if chosen.matches(known)]
        folders = [path / frame for path in found for frame in facts[path].frames]
        result.append(
            {
                "name": name,
                "in_use": chosen == source.current,
                "animations": len(found),
                "images": len(folders),
                "ungraded": sum(not is_graded(folder) for folder in folders),
            }
        )
    return result


# --- prepare --------------------------------------------------------------------------------


def _examples() -> set[str]:
    """The animations shown to the agents as examples: ``<kind>_<animation>.jpg``."""
    return {path.stem.partition("_")[2] for path in EXAMPLES_DIR.glob("*.jpg")}


def _frames(source: Source, chosen: AnimationFilter, check: bool) -> Iterator[tuple[str, Frame]]:
    examples = _examples() if check else set()
    for path, known in source.facts(chosen.needs_sizes()).items():
        if not chosen.matches(known) or path.name in examples:
            continue
        for frame in scan_animation(path).frames:
            if is_graded(frame.path) == check:
                yield f"{path.name}/{frame.name}", frame


def picture_aircraft(frame: Frame, library: KeypointLibrary, target: Path) -> list[dict]:
    """Write a picture of every aircraft in the image, and say what was measured.

    ``target`` is the picture of the first one; the others get ``+2``, ``+3`` behind the name.
    Raises ``ComparisonError`` or ``KeypointError``.
    """
    images = {layer: image_of(frame, layer) for layer in (RENDER_LAYER, PHOTO_LAYER)}
    # The mask of a compressed frame has the same outline.
    images[AIRCRAFT_LAYER] = frame.files.get(AIRCRAFT_LAYER) or frame.files.get(MASK_LAYER)
    for layer, path in images.items():
        if path is None:
            raise ComparisonError(f"no {layer}")
    render, photo, cutout = images.values()
    height, width = read_image(render).shape[:2]
    found = aircraft_in_image(frame.path, library, (width, height))
    if not found:
        raise ComparisonError("no aircraft in the image")
    result = []
    for number, (box, inside) in enumerate(found, start=1):
        comparison = compare(render, photo, cutout, box)
        path = target if number == 1 else target.with_stem(f"{target.stem}+{number}")
        written, data = cv2.imencode(".jpg", comparison.picture, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not written:
            raise ComparisonError("the picture cannot be written")
        data.tofile(path)
        result.append(
            {
                "type": box.aircraft,
                "picture": str(path),
                "inside": round(100 * inside),
                "shift": comparison.shift,
                "seen": comparison.seen,
            }
        )
    return result


def prepare(source: Source, name: str, out: Path, check: bool = False) -> dict:
    if name not in source.saved:
        raise TaggingError(f"no filter is saved as {name!r}; there are {sorted(source.saved)}")
    if out.exists() and any(out.iterdir()):
        raise TaggingError(f"{out} is not empty")
    library = source.library()
    frames = list(_frames(source, source.saved[name], check))
    pictures = out / "pictures"
    pictures.mkdir(parents=True, exist_ok=True)

    def work(item: tuple[str, Frame]) -> dict:
        image_id, frame = item
        target = pictures / f"{image_id.replace('/', '_')}.jpg"
        try:
            return {"id": image_id, "aircraft": picture_aircraft(frame, library, target)}
        except (ComparisonError, KeypointError, OSError) as error:
            return {"id": image_id, "skipped": str(error)}

    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(pool.map(work, frames))
    images = [entry for entry in done if "skipped" not in entry]
    batches = []
    for start in range(0, len(images), BATCH_SIZE):
        path = out / f"batch-{start // BATCH_SIZE + 1:02}.json"
        _write_json(path, images[start : start + BATCH_SIZE])
        batches.append(str(path))
    folders = {image_id: str(frame.path) for image_id, frame in frames}
    run = {
        "filter": name,
        "check": check,
        "images": {
            entry["id"]: {"folder": folders[entry["id"]], "aircraft": len(entry["aircraft"])}
            for entry in images
        },
    }
    _write_json(out / RUN_FILE, run)
    return {
        "out": str(out),
        "images": len(images),
        "batches": batches,
        "skipped": [entry for entry in done if "skipped" in entry],
    }


# --- apply ----------------------------------------------------------------------------------


def _read_results(out: Path, images: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
    """The usable results by image, and what is wrong with the others."""
    found: list[dict] = []
    problems = []
    for path in sorted(out.glob(f"*{RESULT_SUFFIX}")):
        try:
            entries = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            entries = None
        if not isinstance(entries, list):
            problems.append(f"{path.name}: not a JSON list")
            continue
        for entry in entries:
            problem = _problem(entry, images)
            if problem is None:
                found.append(entry)
            else:
                problems.append(f"{path.name}: {problem}")
    times = Counter(entry["id"] for entry in found)
    problems += [f"{image_id}: {n} results" for image_id, n in times.items() if n > 1]
    return {entry["id"]: entry for entry in found if times[entry["id"]] == 1}, problems


def _problem(entry: object, images: dict[str, dict]) -> str | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
        return "an entry without an id"
    if entry["id"] not in images:
        return f"{entry['id']}: not an image of this run"
    grades, count = entry.get("grades"), images[entry["id"]]["aircraft"]
    if not isinstance(grades, list) or len(grades) != count:
        return f"{entry['id']}: grades must be a list of {count}, one for each aircraft"
    given = [grade for grade in grades if grade is not None]
    if not given or not all(type(grade) is int and grade in GRADES for grade in given):
        return f"{entry['id']}: a grade must be 1, 2 or 3, and null only beside another one"
    for key in ("sure", "unreal"):
        if type(entry.get(key)) is not bool:
            return f"{entry['id']}: {key} must be true or false"
    return None


def _worst(entry: dict) -> int:
    """The grade of an image; ``null`` is an aircraft that cannot be seen in the render."""
    return max(grade for grade in entry["grades"] if grade is not None)


def apply(out: Path) -> dict:
    try:
        run = json.loads((out / RUN_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise TaggingError(f"{out} is not a folder made by prepare") from None
    images = run["images"]
    results, problems = _read_results(out, images)
    report = {
        "missing": [image_id for image_id in images if image_id not in results],
        "problems": problems,
    }
    if run["check"]:
        return {**_compared(images, results), **report}

    written, kept = [], []
    for image_id, entry in results.items():
        grade = _worst(entry)
        try:
            added = add_grade(
                Path(images[image_id]["folder"]), grade, sure=entry["sure"], unreal=entry["unreal"]
            )
        except (OSError, TagsError) as error:
            problems.append(f"{image_id}: {error}")
            continue
        if added:
            written.append({**entry, "grade": grade})
        else:
            kept.append(image_id)
    log = out / LOG_FILE
    before = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    _write_json(log, before + written)
    return {
        "written": len(written),
        "grades": dict(sorted(Counter(entry["grade"] for entry in written).items())),
        "unsure": sum(not entry["sure"] for entry in written),
        "unreal": sum(entry["unreal"] for entry in written),
        "already_graded": kept,
        **report,
        "log": str(log),
    }


def _compared(images: dict[str, dict], results: dict[str, dict]) -> dict:
    """The results against the worst grade the user gave; nothing is written."""
    differences = []
    for image_id, entry in results.items():
        mine = _worst(entry)
        theirs = read_tags(Path(images[image_id]["folder"])) & set(GRADES)
        if theirs and max(theirs) != mine:
            differences.append({"id": image_id, "user": max(theirs), "agent": mine, **entry})
    return {
        "check": True,
        "compared": len(results),
        "same": len(results) - len(differences),
        "differences": differences,
    }


# --- the command line -----------------------------------------------------------------------


def _app_source() -> Source:
    QCoreApplication.setOrganizationName(ORGANIZATION)
    QCoreApplication.setApplicationName(APP_NAME)
    cache = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    return Source.from_settings(QSettings(), Path(cache) if cache else None)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ai_mod_painter.tagging", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("filters", help="the saved filters and how many images lack a grade")
    prepares = commands.add_parser("prepare", help="pictures and batches of a filter's images")
    prepares.add_argument("--filter", required=True, help="the name of a saved filter")
    prepares.add_argument("--out", type=Path, help="an empty folder; a new one by default")
    prepares.add_argument(
        "--check", action="store_true", help="take the graded images, to compare the results"
    )
    applies = commands.add_parser("apply", help="tag the images with the results")
    applies.add_argument("--out", type=Path, required=True, help="the folder prepare printed")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        if args.command == "filters":
            result: object = list_filters(_app_source())
        elif args.command == "prepare":
            out = args.out or RUNS_DIR / datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
            result = prepare(_app_source(), args.filter, out.absolute(), args.check)
        else:
            result = apply(args.out.absolute())
    except (TaggingError, OSError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
