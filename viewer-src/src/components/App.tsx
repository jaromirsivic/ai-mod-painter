import { Alert, Center, Loader, Tabs, Text } from "@mantine/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  FIRST_SET,
  type FolderEntry,
  knowsJxl,
  LAYERS,
  loadIndex,
  loadManifest,
  loadModels,
  loadSets,
  type Manifest,
  type ModelNames,
} from "../data/dataset";
import { makeOverlay } from "../geometry/overlay";
import type { Point } from "../geometry/matrix";
import { atFrame, useAnimation } from "../state/animation";
import { customOf, numbersIn } from "../state/custom";
import { useDetails } from "../state/details";
import { useMeshes } from "../state/meshes";
import { keepLook, readLook } from "../state/look";
import { PAGE_SIZE, pageOf, stepFrom } from "../state/pages";
import { draggedWidth, type Side, WIDTHS } from "../state/panels";
import { browserStorage, useSaved } from "../state/saved";
import { EMPTY_SET, type KeypointSet, sameSet } from "../state/shapes";
import { useShownFolder } from "../state/shown";
import { CustomWindow } from "./CustomWindow";
import { FolderList } from "./FolderList";
import { FIRST_SHOWN, GeneralCard, type Shown, switchedBy } from "./GeneralCard";
import { Icon } from "./icons";
import { ImageView } from "./ImageView";
import { InfoCard } from "./InfoCard";
import { KeypointsWindow } from "./KeypointsWindow";
import { PanelEdge } from "./PanelEdge";
import { Welcome } from "./Welcome";
import classes from "./viewer.module.css";

const NO_JXL =
  "This browser cannot show JPEG XL images. Please open this page in a current Firefox, Chrome or Brave.";
const NO_MODELS: ModelNames = { models: {}, spheres: [] };

/** That of an image, when the data of the folder cannot be read. */
const sizeOf = (images: Record<string, HTMLImageElement>): Point => {
  // The depth image is smaller than the others.
  const [image] = Object.values(images).sort((a, b) => b.naturalWidth - a.naturalWidth);
  return [image?.naturalWidth || 1, image?.naturalHeight || 1];
};

/** Reads the index first, and then shows the viewer behind the windows that welcome the user. */
export function App() {
  const [folders, setFolders] = useState<FolderEntry[] | null>(null);
  /** `null` when it cannot be read, `undefined` until then. */
  const [manifest, setManifest] = useState<Manifest | null>();
  const [models, setModels] = useState(NO_MODELS);
  const [sets, setSets] = useState<Record<string, KeypointSet>>({});
  const [problem, setProblem] = useState("");
  const [hasJxl, setHasJxl] = useState(true);
  useEffect(() => {
    loadIndex().then(setFolders, (error: Error) =>
      setProblem(`${error.message}. Export the dataset again, or copy the whole folder.`),
    );
    loadManifest().then(setManifest, () => setManifest(null));
    loadModels().then(setModels, () => {}); // the windows then say that there are none
    loadSets().then(setSets, () => {}); // all keypoints are then shown first
    knowsJxl().then(setHasJxl);
  }, []);
  if (problem) {
    return (
      <Center h="100vh">
        <Text p="xl">{problem}</Text>
      </Center>
    );
  }
  return (
    <>
      {folders ? (
        <Viewer folders={folders} models={models} sets={sets} hasJxl={hasJxl} />
      ) : (
        <Center h="100vh">
          <Loader />
        </Center>
      )}
      {manifest !== undefined && <Welcome manifest={manifest} />}
    </>
  );
}

/** Keys belong to a field being typed in or an open window, and the arrows to a slider. */
function isTaken(event: KeyboardEvent): boolean {
  if (event.ctrlKey || event.altKey || event.metaKey || event.defaultPrevented) return true;
  if (document.querySelector("[aria-modal=true]")) return true;
  const target = event.target as Element | null;
  if (target?.matches?.("[role=slider]")) return event.key.startsWith("Arrow");
  const fields = "input:not([type=checkbox]), textarea, [role=menu], [role=menu] *";
  return target?.matches?.(fields) ?? false;
}

interface ViewerProps {
  folders: readonly FolderEntry[];
  models: ModelNames;
  /** Those of the dataset. */
  sets: Record<string, KeypointSet>;
  hasJxl: boolean;
}

function Viewer({ folders, models, sets, hasJxl }: ViewerProps) {
  /** `null` only in a dataset without folders. */
  const [selected, setSelected] = useState(folders.length ? 0 : null);
  const page = selected === null ? 0 : pageOf(selected);
  const details = useDetails(selected === null ? null : page);
  const selectedDetails = selected === null ? undefined : details.of.get(folders[selected].name);
  const [shown, setShown] = useState<Shown>(FIRST_SHOWN);
  const [card, setCard] = useState<string | null>("general");
  const [isOpen, setPanel] = useState({ left: true, right: true });
  const [widths, setWidths] = useState(() => readLook(browserStorage()).widths);
  const [open, setOpen] = useState({ custom: false, keypoints: false });
  /** How many frames after the photo the keypoints are shown. */
  const [step, setStep] = useState(0);
  const { saved, change } = useSaved();
  const first = sets[FIRST_SET] ?? EMPTY_SET;
  const chosen = saved.chosen ?? first;
  const meshes = useMeshes();

  const files = LAYERS.filter(({ id }) => shown.layers[id]).map(({ file }) => file);
  const folder = useShownFolder(selected === null ? null : folders[selected], files);

  const select = useCallback((index: number) => {
    setSelected(index);
    setStep(0);
  }, []);
  const data = folder?.data ?? null;
  const animation = useAnimation(folder?.entry ?? null, shown.keypoints);
  const frame = animation?.frames[animation.photo + step];
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (isTaken(event)) return;
      const later = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (later) {
        event.preventDefault();
        if (!shown.keypoints) {
          setShown({ ...shown, keypoints: true });
          setStep(0);
        } else if (animation?.frames[animation.photo + step + later]) setStep(step + later);
        return;
      }
      const by = { ArrowUp: -1, ArrowDown: 1 }[event.key] as 1 | -1 | undefined;
      const next = by && selected !== null ? stepFrom(selected, by, folders.length) : null;
      const switched = event.repeat ? null : switchedBy(event.key, shown);
      if (next !== null) select(next);
      if (switched) setShown(switched);
      if (by || switched) event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected, folders.length, shown, select, animation, step]);

  const { load } = meshes;
  useEffect(() => {
    // They tell how the wing moves the custom keypoints and what hides them.
    if (!shown.keypoints || !data) return;
    for (const { model_id } of data.aircraft) {
      if (customOf(saved.custom, model_id).points.length) load(model_id);
    }
  }, [data, saved.custom, shown.keypoints, load]);
  const overlay = useMemo(
    () =>
      shown.keypoints && data
        ? makeOverlay(
            // The frame of the photo is in the data themselves.
            step && frame ? atFrame(data, frame) : data,
            (model) => customOf(saved.custom, model).points,
            meshes.ready,
            new Set(chosen.unticked),
            chosen.polygons,
          )
        : null,
    [shown.keypoints, data, step, frame, saved.custom, chosen, meshes.ready],
  );
  // The lowest layer is drawn first.
  const images = useMemo(
    () =>
      [...LAYERS]
        .reverse()
        .filter(({ id }) => shown.layers[id])
        .flatMap(({ file }) => {
          const image = folder?.images[file];
          return image ? [[file, image] as const] : [];
        }),
    [folder, shown.layers],
  );
  const boxes = useMemo(() => (shown.rectangle && data?.boxes) || [], [shown.rectangle, data]);

  /** The names of every model with the custom ones, and which names are spheres. */
  const [names, spheres, byModel] = useMemo(() => {
    const byModel = Object.fromEntries(
      Object.entries(models.models).map(([model, own]) => {
        const added = customOf(saved.custom, model).points.map((point) => point.name);
        return [model, [...new Set([...own, ...added])]];
      }),
    );
    const added = Object.values(saved.custom).flatMap((model) => model.points);
    const spheres = new Set(models.spheres);
    for (const { name, r } of added) if (r > 0) spheres.add(name);
    return [[...new Set(Object.values(byModel).flat())].sort(), spheres, byModel];
  }, [models, saved.custom]);
  const taken = (model: string) => {
    const here = data?.aircraft.filter(({ model_id }) => model_id === model) ?? [];
    const shownNames = here.flatMap(({ keypoints }) => keypoints.map(({ name }) => name));
    return numbersIn([...(models.models[model] ?? []), ...shownNames]);
  };

  const problems = [...(hasJxl ? [] : [NO_JXL]), ...(folder?.problems ?? [])];

  const panelStyle = (side: Side) => ({ width: widths[side], minWidth: WIDTHS[side].min });
  const edge = (side: Side) => (
    <div className={classes.edgePlace}>
      <PanelEdge
        side={side}
        isOpen={isOpen[side]}
        onDrag={(wanted) => {
          const other = side === "left" ? "right" : "left";
          const room = window.innerWidth - (isOpen[other] ? widths[other] : 0);
          const width = draggedWidth(side, wanted, room);
          setPanel({ ...isOpen, [side]: width !== null });
          if (width !== null) setWidths({ ...widths, [side]: width });
        }}
        onEnd={() => keepLook(browserStorage(), { widths })}
      />
    </div>
  );

  return (
    <div className={classes.page}>
      {isOpen.left && (
        <aside className={`${classes.panel} ${classes.left}`} style={panelStyle("left")}>
          <FolderList
            folders={folders}
            details={details.of}
            selected={selected}
            page={page}
            onSelect={select}
            onPage={(next) => select(next * PAGE_SIZE)}
          />
        </aside>
      )}
      {edge("left")}
      <main className={classes.image}>
        {folder ? (
          <ImageView
            entry={folder.entry}
            imageSize={data?.image_size ?? sizeOf(folder.images)}
            fov={details.of.get(folder.entry.name)?.camera?.fov_deg}
            images={images}
            focus={shown.autoFocus ? (data?.focus ?? null) : null}
            overlay={overlay}
            boxes={boxes}
            blinks={!open.custom}
          />
        ) : (
          <>
            <Center flex={1}>
              <Text c="dimmed">
                {!folders.length && "The dataset has no folders."}
              </Text>
            </Center>
            <footer className={classes.status} aria-label="Status" />
          </>
        )}
        {problems.length > 0 && (
          <Alert className={classes.message} color="orange" variant="filled" p="xs" role="alert">
            {problems.map((problem) => (
              <div key={problem}>{problem}</div>
            ))}
          </Alert>
        )}
        {(["left", "right"] as const).map((side) => (
          <PanelToggle
            key={side}
            side={side}
            isOpen={isOpen[side]}
            onClick={() => setPanel({ ...isOpen, [side]: !isOpen[side] })}
          />
        ))}
      </main>
      {edge("right")}
      {isOpen.right && (
        <aside className={`${classes.panel} ${classes.right}`} style={panelStyle("right")}>
          <Tabs
            value={card}
            onChange={setCard}
            // The arrows move the keypoints again; one who came by the keyboard stays.
            onPointerUp={(event) => (event.target as Element).closest<HTMLElement>("[role=tab]")?.blur()}
            display="flex"
            flex={1}
            mih={0}
            style={{ flexDirection: "column" }}
          >
            <Tabs.List grow>
              <Tabs.Tab value="general">General</Tabs.Tab>
              <Tabs.Tab value="info">Info</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="general" p="sm" style={{ overflowY: "auto" }}>
              <GeneralCard
                shown={shown}
                onShown={setShown}
                onAdd={() => setOpen({ ...open, custom: true })}
                onSelect={() => setOpen({ ...open, keypoints: true })}
                animation={animation}
                step={step}
                onStep={setStep}
              />
            </Tabs.Panel>
            <Tabs.Panel value="info" p="sm" style={{ overflowY: "auto" }}>
              <InfoCard folder={selectedDetails} isMissing={details.isMissing} />
            </Tabs.Panel>
          </Tabs>
        </aside>
      )}
      {open.keypoints && (
        <KeypointsWindow
          names={names}
          spheres={spheres}
          models={byModel}
          value={chosen}
          // Without a change of the user the next export may start with another one.
          onChange={(next) => change({ chosen: sameSet(next, first) ? null : next })}
          givenSets={sets}
          sets={saved.sets}
          onSets={(sets) => change({ sets })}
          onClose={() => setOpen({ ...open, keypoints: false })}
        />
      )}
      {open.custom && (
        <CustomWindow
          models={Object.keys(models.models).sort()}
          first={selectedDetails?.aircraft[0]?.model_id ?? null}
          meshes={meshes}
          custom={saved.custom}
          taken={taken}
          onChange={(custom) => change({ custom })}
          onClose={() => setOpen({ ...open, custom: false })}
        />
      )}
    </div>
  );
}

interface ToggleProps {
  side: Side;
  isOpen: boolean;
  onClick: () => void;
}

/** In the middle of the inner edge of a panel, also when the panel is hidden. */
function PanelToggle({ side, isOpen, onClick }: ToggleProps) {
  const label = `${isOpen ? "Hide" : "Show"} the ${side} panel`;
  return (
    <button
      type="button"
      className={classes.toggle}
      data-side={side}
      aria-label={label}
      title={label}
      onClick={(event) => {
        event.currentTarget.blur();
        onClick();
      }}
    >
      <Icon name={isOpen === (side === "left") ? "left" : "right"} size={14} />
    </button>
  );
}
