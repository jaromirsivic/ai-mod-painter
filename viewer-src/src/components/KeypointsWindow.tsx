/**
 * The window of the … button: which keypoints are drawn, and the polygons and TicTacs of them.
 *
 * Every change shows in the image at once. See `ui/keypoints_dialog.py`.
 */

import {
  ActionIcon,
  Button,
  Checkbox,
  CloseButton,
  ColorPicker,
  FloatingWindow,
  Group,
  Menu,
  Popover,
  Select,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from "@mantine/core";
import { useState } from "react";
import {
  cssColor,
  describe,
  fromCssColor,
  isFull,
  isTicTac,
  type KeypointSet,
  namesOf,
  newShape,
  type Shape,
  withNames,
} from "../state/shapes";
import { Icon } from "./icons";
import { SavedRow } from "./SavedRow";
import classes from "./viewer.module.css";

const ALL_AIRCRAFT = "All aircraft";

interface Props {
  names: readonly string[];
  spheres: ReadonlySet<string>;
  /** The names of every model. */
  models: Record<string, readonly string[]>;
  value: KeypointSet;
  onChange: (value: KeypointSet) => void;
  /** The saved ones of the dataset, and those of the user. */
  givenSets: Record<string, KeypointSet>;
  sets: Record<string, KeypointSet>;
  onSets: (sets: Record<string, KeypointSet>) => void;
  onClose: () => void;
}

export function KeypointsWindow(props: Props) {
  const { names, spheres, models, value, onChange, givenSets, sets, onSets, onClose } = props;
  const [model, setModel] = useState<string | null>(null);
  const [row, setRow] = useState(0);
  const [pointRow, setPointRow] = useState(0);
  const shapes = value.polygons;
  const shape: Shape | undefined = shapes[row];
  const points = shape ? namesOf(shape) : [];
  const unticked = new Set(value.unticked);

  /** Whether the chosen aircraft has it and a chosen TicTac can take it. */
  const canUse = (name: string) =>
    (!shape || !isTicTac(shape) || spheres.has(name)) &&
    (model === null || (models[model]?.includes(name) ?? false));
  const setUnticked = (next: Set<string>) => onChange({ ...value, unticked: [...next].sort() });
  const setAll = (isOn: boolean) => {
    const next = new Set(unticked);
    for (const name of names.filter(canUse)) isOn ? next.delete(name) : next.add(name);
    setUnticked(next);
  };
  const setShapes = (polygons: Shape[]) => onChange({ ...value, polygons });
  const change = (next: Shape) => setShapes(shapes.map((one, i) => (i === row ? next : one)));
  const choose = (index: number, point = 0) => {
    setRow(index);
    setPointRow(point);
  };
  const start = (kind: "polygon" | "tictac") => {
    setShapes([...shapes, newShape(kind, shapes)]);
    choose(shapes.length);
  };
  const addPoint = (name: string) => {
    if (shape) {
      change(withNames(shape, [...points, name]));
      setPointRow(points.length);
    } else {
      setShapes([...shapes, withNames(newShape("polygon", shapes), [name])]);
      choose(shapes.length);
    }
  };
  const movePoint = (by: number) => {
    const moved = [...points];
    moved.splice(pointRow + by, 0, ...moved.splice(pointRow, 1));
    change(withNames(shape!, moved));
    setPointRow(pointRow + by);
  };

  return (
    <FloatingWindow
      className={classes.window}
      withBorder
      shadow="xl"
      radius="md"
      zIndex={150}
      role="dialog"
      aria-label="Keypoints"
      dragHandleSelector={`.${classes.windowTitle}`}
      excludeDragHandleSelector="button"
      constrainToViewport
      constrainOffset={8}
      initialPosition={{ top: 60, right: 310 }}
    >
      <div className={classes.windowTitle}>
        <Text fw={600}>Keypoints</Text>
        <CloseButton aria-label="Close" onClick={onClose} />
      </div>
      <Stack p="sm" gap="sm" flex={1} mih={0}>
        <SavedRow
          given={givenSets}
          own={sets}
          current={value}
          onChoose={(set) => {
            onChange(set);
            choose(0);
          }}
          onSets={onSets}
        />
        <Group align="stretch" gap="md" flex={1} mih={0} wrap="nowrap">
          <Stack gap="xs" flex={1} miw={0}>
            <Select
              size="xs"
              aria-label="Aircraft"
              title="Disables the keypoints this aircraft does not have"
              data={[ALL_AIRCRAFT, ...Object.keys(models).sort()]}
              value={model ?? ALL_AIRCRAFT}
              allowDeselect={false}
              onChange={(next) => setModel(next === ALL_AIRCRAFT ? null : next)}
              comboboxProps={{ zIndex: 500 }}
            />
            <div className={classes.items}>
              {names.map((name) => {
                const isUsable = canUse(name);
                const canAdd = isUsable && !points.includes(name) && !(shape && isFull(shape));
                return (
                  <div key={name} className={classes.item} data-disabled={!isUsable || undefined}>
                    <Checkbox
                      size="xs"
                      flex={1}
                      label={name}
                      disabled={!isUsable}
                      checked={!unticked.has(name)}
                      onChange={(event) => {
                        const next = new Set(unticked);
                        if (event.currentTarget.checked) next.delete(name);
                        else next.add(name);
                        setUnticked(next);
                      }}
                    />
                    <span className={classes.kind} title={spheres.has(name) ? "Sphere" : "Point"}>
                      <Icon name={spheres.has(name) ? "sphere" : "point"} size={14} />
                    </span>
                    <ActionIcon
                      size="xs"
                      variant="default"
                      aria-label={`Add ${name}`}
                      title="Add to the one chosen on the right"
                      disabled={!canAdd}
                      onClick={() => addPoint(name)}
                    >
                      <Icon name="plus" size={12} />
                    </ActionIcon>
                  </div>
                );
              })}
            </div>
            <Group gap="xs">
              <Button size="xs" variant="default" onClick={() => setAll(true)}>
                All
              </Button>
              <Button size="xs" variant="default" onClick={() => setAll(false)}>
                None
              </Button>
            </Group>
          </Stack>

          <Stack gap="xs" flex={1} miw={0}>
            <Text size="sm">Polygons and TicTacs</Text>
            <div className={classes.items} role="listbox" aria-label="Polygons and TicTacs">
              {shapes.map((one, i) => (
                <UnstyledButton
                  // The order is their only identity.
                  key={i}
                  className={classes.item}
                  role="option"
                  aria-selected={i === row}
                  data-selected={i === row || undefined}
                  onClick={() => choose(i)}
                >
                  <span
                    className={classes.swatch}
                    style={{ background: cssColor(one.fill), borderColor: cssColor(one.line) }}
                  />
                  {describe(shapes, i)}
                </UnstyledButton>
              ))}
            </div>
            <Group gap="xs">
              <Menu zIndex={500} position="bottom-start">
                <Menu.Target>
                  <Button size="xs" variant="default">
                    New
                  </Button>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item onClick={() => start("polygon")}>Polygon</Menu.Item>
                  <Menu.Item onClick={() => start("tictac")}>TicTac</Menu.Item>
                </Menu.Dropdown>
              </Menu>
              <Button
                size="xs"
                variant="default"
                disabled={!shape}
                onClick={() => {
                  setShapes(shapes.filter((_, i) => i !== row));
                  choose(Math.max(Math.min(row, shapes.length - 2), 0));
                }}
              >
                Delete
              </Button>
              <TextInput
                size="xs"
                flex={1}
                miw={0}
                aria-label="Name"
                placeholder="Name"
                disabled={!shape}
                value={shape?.title ?? ""}
                onChange={(event) => change({ ...shape!, title: event.currentTarget.value })}
                onBlur={() => shape && change({ ...shape, title: shape.title.trim() })}
              />
            </Group>
            <Text size="sm">
              {shape && isTicTac(shape) ? "Spheres, exactly two" : "Points, joined in this order"}
            </Text>
            <div className={classes.items} role="listbox" aria-label="Points">
              {points.map((name, i) => (
                <UnstyledButton
                  key={name}
                  className={classes.item}
                  role="option"
                  aria-selected={i === pointRow}
                  data-selected={i === pointRow || undefined}
                  onClick={() => setPointRow(i)}
                >
                  {i + 1}&ensp;{name}
                </UnstyledButton>
              ))}
            </div>
            <Group gap={4} wrap="nowrap">
              <ActionIcon
                size={30}
                variant="default"
                aria-label="Move the point up"
                disabled={!shape || isTicTac(shape) || pointRow <= 0 || pointRow >= points.length}
                onClick={() => movePoint(-1)}
              >
                <Icon name="up" size={14} />
              </ActionIcon>
              <ActionIcon
                size={30}
                variant="default"
                aria-label="Move the point down"
                disabled={!shape || isTicTac(shape) || pointRow >= points.length - 1}
                onClick={() => movePoint(1)}
              >
                <Icon name="down" size={14} />
              </ActionIcon>
              <Button
                size="xs"
                px={8}
                variant="default"
                disabled={pointRow >= points.length}
                onClick={() => {
                  change(withNames(shape!, points.filter((_, i) => i !== pointRow)));
                  setPointRow(Math.max(Math.min(pointRow, points.length - 2), 0));
                }}
              >
                Remove
              </Button>
              <ColorButton
                label="Line"
                color={shape?.line}
                onChange={(line) => change({ ...shape!, line })}
              />
              <ColorButton
                label="Fill"
                color={shape?.fill}
                onChange={(fill) => change({ ...shape!, fill })}
              />
            </Group>
          </Stack>
        </Group>
      </Stack>
    </FloatingWindow>
  );
}

interface ColorProps {
  label: string;
  color: string | undefined;
  onChange: (color: string) => void;
}

function ColorButton({ label, color, onChange }: ColorProps) {
  return (
    <Popover zIndex={500} position="top">
      <Popover.Target>
        <Button
          size="xs"
          variant="default"
          px={8}
          disabled={!color}
          title={`Color and transparency of the ${label.toLowerCase()}`}
          leftSection={
            color && (
              <span
                className={classes.swatch}
                style={{ background: cssColor(color), borderColor: "transparent" }}
              />
            )
          }
        >
          {label}
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <ColorPicker
          format="hexa"
          value={color && cssColor(color)}
          onChange={(next) => onChange(fromCssColor(next))}
        />
      </Popover.Dropdown>
    </Popover>
  );
}
