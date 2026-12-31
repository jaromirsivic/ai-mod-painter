/**
 * The window of the + button: keypoints the user adds to a 3D model.
 *
 * The bend is only that of the model shown here; the coordinates are always those at bend 0. Every
 * change holds at once. See `ui/custom_keypoints_dialog.py`.
 */

import {
  Button,
  Center,
  Group,
  Loader,
  Radio,
  Select,
  Slider,
  Stack,
  Text,
  UnstyledButton,
} from "@mantine/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Vec3 } from "../geometry/matrix";
import { type Anchor, BEND_STEP } from "../geometry/mesh";
import { bentPlace, HIDDEN_TOLERANCE } from "../geometry/overlay";
import type { Meshes } from "../state/meshes";
import {
  addCustom,
  changeCustom,
  type CustomKeypoints,
  customOf,
  MAX_CUSTOM,
  nextNumber,
  removeCustom,
} from "../state/custom";
import { Icon } from "./icons";
import { MetresInput } from "./MetresInput";
import { ModelView } from "./ModelView";
import { MovableModal } from "./MovableModal";
import classes from "./viewer.module.css";

const NEW_RADIUS = 1;
const SMALLEST_RADIUS = 0.01;
/** How long the bend stays the same before it is found out which points the aircraft hides. */
const BEND_SETTLED_MS = 200;
const AXES = [
  ["x", "X", "From the nose to the tail"],
  ["y", "Y", "To the right wing; the left one is negative"],
  ["z", "Z", "Up"],
] as const;

const rounded = (value: number) => Math.round(value * 1000) / 1000;

interface Props {
  models: readonly string[];
  /** Shown first. */
  first: string | null;
  meshes: Meshes;
  custom: CustomKeypoints;
  /** The numbers of the custom keypoints that came with the dataset. */
  taken: (model: string) => number[];
  onChange: (custom: CustomKeypoints) => void;
  onClose: () => void;
}

export function CustomWindow(props: Props) {
  const { models, first, meshes, custom, taken, onChange, onClose } = props;
  const [model, setModel] = useState(first && models.includes(first) ? first : models[0]);
  const [bend, setBend] = useState(0);
  const [settledBend, setSettledBend] = useState<number | null>(0);
  const [kind, setKind] = useState<"Point" | "Sphere">("Point");
  const [chosen, setChosen] = useState<string | null>(null);
  const [isPlacing, setPlacing] = useState(false);
  const [isAsking, setAsking] = useState(false);

  const { load } = meshes;
  useEffect(() => load(model), [load, model]);
  const mesh = meshes.ready.get(model);
  const problem = meshes.problems.get(model);

  useEffect(() => {
    setSettledBend(null);
    const timer = setTimeout(() => setSettledBend(bend), BEND_SETTLED_MS);
    return () => clearTimeout(timer);
  }, [bend, model]);

  const { points } = customOf(custom, model);
  const point = points.find(({ name }) => name === chosen) ?? points[0];
  const isFull = nextNumber(customOf(custom, model), taken(model)) === null;
  const surface = useMemo(() => mesh?.surface(bend), [mesh, bend]);
  const places = useMemo(
    () => points.map((one) => ({ name: one.name, r: one.r, place: bentPlace(one, mesh, bend) })),
    [points, mesh, bend],
  );
  const hides = useCallback(
    (eye: Vec3, place: Vec3) => mesh!.occluder(settledBend!).hides(eye, place, HIDDEN_TOLERANCE),
    [mesh, settledBend],
  );

  const add = (place: Vec3, r: number, onPlane: boolean) => {
    const [x, y, z] = place.map(rounded);
    const [next, name] = addCustom(custom, model, { x, y, z, r, onPlane }, taken(model));
    setChosen(name);
    onChange(next);
  };
  const addOnPlane = (anchor: Anchor) => {
    setPlacing(false);
    // The place is kept as it is at bend 0.
    add(mesh!.surface().at(anchor), kind === "Sphere" ? NEW_RADIUS : 0, true);
  };
  const change = (values: Parameters<typeof changeCustom>[3]) =>
    onChange(changeCustom(custom, model, point.name, values));
  const [low, high] = mesh?.bends() ?? [0, 0];
  const bendTitle = mesh?.tiltsRotor ? "Rotor tilt" : "Bend";
  const bendTip = mesh?.tiltsRotor
    ? "Tilts the rotor of the model shown here"
    : "Bends the model shown here";

  return (
    <MovableModal
      opened
      onClose={() => (isPlacing ? setPlacing(false) : onClose())}
      closeOnClickOutside={false}
      title="Custom keypoints"
      size="86vw"
    >
      <Group align="stretch" wrap="nowrap" h="calc(86vh - 80px)" gap="md">
        {surface ? (
          <ModelView
            key={model}
            surface={surface}
            points={places}
            chosen={point?.name ?? null}
            isPlacing={isPlacing}
            onPlaced={addOnPlane}
            hides={settledBend === null ? null : hides}
          />
        ) : (
          <Center className={classes.model}>
            {problem ? <Text p="xl">{problem}</Text> : <Loader />}
          </Center>
        )}
        <Stack w={270} gap="sm" style={{ flex: "none", overflowY: "auto" }}>
          <Select
            size="xs"
            label="Aircraft model"
            data={models}
            value={model}
            allowDeselect={false}
            onChange={(next) => {
              setModel(next!);
              setBend(0);
              setChosen(null);
              setPlacing(false);
            }}
          />
          <div>
            <Group justify="space-between">
              <Text size="xs">{bendTitle}</Text>
              <Text size="xs">{bend.toFixed(2)}°</Text>
            </Group>
            <Slider
              size="sm"
              thumbLabel={bendTitle}
              label={null}
              min={Math.ceil(low / BEND_STEP) * BEND_STEP}
              max={Math.floor(high / BEND_STEP) * BEND_STEP}
              step={BEND_STEP}
              value={bend}
              disabled={low >= high}
              title={low < high ? bendTip : "This model does not bend"}
              onChange={setBend}
            />
          </div>
          <Radio.Group
            value={kind}
            onChange={(next) => setKind(next as typeof kind)}
            aria-label="What is added next"
          >
            <Group>
              <Radio size="xs" value="Point" label="Point" />
              <Radio size="xs" value="Sphere" label="Sphere" />
            </Group>
          </Radio.Group>
          <Group grow gap="xs">
            <Button
              size="xs"
              px={4}
              variant={isPlacing ? "filled" : "default"}
              aria-pressed={isPlacing}
              disabled={!surface || isFull}
              title="Then click on the aircraft; Esc releases the button"
              onClick={() => setPlacing(!isPlacing)}
            >
              {kind} on plane
            </Button>
            <Button
              size="xs"
              px={4}
              variant="default"
              disabled={isFull}
              title="Add one anywhere, by its coordinates"
              onClick={() => {
                setPlacing(false);
                setAsking(true);
              }}
            >
              {kind} to space
            </Button>
          </Group>
          <div className={classes.items} role="listbox" aria-label="Custom keypoints">
            {points.map((one) => (
              <UnstyledButton
                key={one.name}
                className={classes.item}
                role="option"
                aria-selected={one === point}
                data-selected={one === point || undefined}
                onClick={() => setChosen(one.name)}
              >
                <Icon name={one.r > 0 ? "sphere" : "point"} size={14} />
                {one.name}
              </UnstyledButton>
            ))}
          </div>
          <Group justify="space-between">
            <Button
              size="xs"
              variant="default"
              disabled={!point}
              onClick={() => {
                const row = points.indexOf(point);
                setChosen((points[row + 1] ?? points[row - 1])?.name ?? null);
                onChange(removeCustom(custom, model, point.name));
              }}
            >
              Delete
            </Button>
            <Text size="xs" c="dimmed">
              {points.length} / {MAX_CUSTOM}
            </Text>
          </Group>
          <Group grow gap="xs" wrap="nowrap">
            {AXES.map(([axis, label, tip]) => (
              <MetresInput
                key={`${model} ${point?.name} ${axis}`}
                label={label}
                tip={tip}
                value={point?.[axis] ?? 0}
                disabled={!point}
                onChange={(value) => change({ [axis]: value })}
              />
            ))}
          </Group>
          <MetresInput
            key={`${model} ${point?.name} r`}
            label="Radius"
            tip="Radius of the sphere"
            value={point?.r ?? 0}
            min={point?.r ? SMALLEST_RADIUS : 0}
            disabled={!point?.r}
            onChange={(r) => change({ r })}
          />
        </Stack>
      </Group>
      {isAsking && (
        <SpaceWindow
          kind={kind}
          onClose={() => setAsking(false)}
          onAdd={(place, r) => {
            setAsking(false);
            add(place, r, false);
          }}
        />
      )}
    </MovableModal>
  );
}

interface SpaceProps {
  kind: "Point" | "Sphere";
  onAdd: (place: Vec3, radius: number) => void;
  onClose: () => void;
}

/** Asks for the coordinates of a new point, and for the radius of a sphere. */
function SpaceWindow({ kind, onAdd, onClose }: SpaceProps) {
  const [place, setPlace] = useState({ x: 0, y: 0, z: 0 });
  const [radius, setRadius] = useState(NEW_RADIUS);
  return (
    <MovableModal
      opened
      onClose={onClose}
      title={`Add ${kind.toLowerCase()} to space`}
      zIndex={300}
    >
      <Group grow align="end">
        {AXES.map(([axis, label, tip]) => (
          <MetresInput
            key={axis}
            label={label}
            tip={tip}
            value={place[axis]}
            onChange={(value) => setPlace((now) => ({ ...now, [axis]: value }))}
          />
        ))}
        {kind === "Sphere" && (
          <MetresInput
            label="Radius"
            tip="Radius of the sphere"
            value={radius}
            min={SMALLEST_RADIUS}
            onChange={setRadius}
          />
        )}
      </Group>
      <Group justify="flex-end" mt="md">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button
          onClick={() =>
            onAdd([place.x, place.y, place.z], kind === "Sphere" ? radius : 0)
          }
        >
          Add
        </Button>
      </Group>
    </MovableModal>
  );
}
