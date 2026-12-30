/** The card General: what of the folder is shown and what is drawn over it. */

import { ActionIcon, Button, Divider, Group, Kbd, Stack, Text, Tooltip } from "@mantine/core";
import { LAYERS, type LayerId } from "../data/dataset";
import type { Animation } from "../state/animation";
import { AnimationSlider } from "./AnimationSlider";
import { Icon } from "./icons";

export interface Shown {
  layers: Record<LayerId, boolean>;
  rectangle: boolean;
  keypoints: boolean;
  autoFocus: boolean;
}

export const FIRST_SHOWN: Shown = {
  layers: Object.fromEntries(LAYERS.map(({ id, shown }) => [id, shown])) as Shown["layers"],
  rectangle: false,
  keypoints: false,
  autoFocus: false,
};

/** What a key switches, `null` for another key. */
export function switchedBy(key: string, shown: Shown): Shown | null {
  switch (key.toLowerCase()) {
    case "m":
      return { ...shown, layers: { ...shown.layers, mask: !shown.layers.mask } };
    case "r":
      return { ...shown, rectangle: !shown.rectangle };
    case "k":
      return { ...shown, keypoints: !shown.keypoints };
    case "f":
      return { ...shown, autoFocus: !shown.autoFocus };
    default:
      return null;
  }
}

interface Props {
  shown: Shown;
  onShown: (shown: Shown) => void;
  onAdd: () => void;
  onSelect: () => void;
  /** Of the folder shown; `null` until it is read. */
  animation: Animation | null;
  /** How many frames after the photo the keypoints are shown. */
  step: number;
  onStep: (step: number) => void;
}

export function GeneralCard(props: Props) {
  const { shown, onShown, onAdd, onSelect, animation, step, onStep } = props;
  const toggle = (key: string, label: string, isOn: boolean) => (
    <Tooltip label={`Keyboard shortcut: ${key}`}>
      <Button
        flex="auto"
        px={6}
        variant={isOn ? "filled" : "default"}
        aria-pressed={isOn}
        onClick={() => onShown(switchedBy(key, shown)!)}
      >
        {label}
      </Button>
    </Tooltip>
  );
  return (
    <Stack gap="sm">
      <Stack gap={4}>
        {LAYERS.map(({ id, file }) => {
          const isOn = shown.layers[id];
          return (
            <Group key={id} gap="xs" wrap="nowrap">
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label={`${isOn ? "Hide" : "Show"} ${file}`}
                aria-pressed={isOn}
                title={`${isOn ? "Hide" : "Show"} ${file}`}
                onClick={() => onShown({ ...shown, layers: { ...shown.layers, [id]: !isOn } })}
              >
                <Icon name={isOn ? "eye" : "eyeOff"} />
              </ActionIcon>
              <Text size="sm" flex={1} c={isOn ? undefined : "dimmed"}>
                {file}
              </Text>
              {id === "mask" && <Kbd size="xs">M</Kbd>}
            </Group>
          );
        })}
      </Stack>
      <Divider />
      <Group gap={6} wrap="nowrap">
        {toggle("R", "Show Rectangle", shown.rectangle)}
        {toggle("F", "Auto Focus", shown.autoFocus)}
      </Group>
      <Divider />
      <Group gap={6} wrap="nowrap">
        {toggle("K", "Show Keypoints", shown.keypoints)}
        <ActionIcon
          size={36}
          variant="default"
          aria-label="Custom keypoints"
          title="Add custom keypoints to the 3D models"
          onClick={onAdd}
        >
          <Icon name="plus" />
        </ActionIcon>
        <ActionIcon
          size={36}
          variant="default"
          aria-label="Select keypoints"
          title="Select keypoints, polygons and TicTacs"
          onClick={onSelect}
        >
          <Icon name="more" />
        </ActionIcon>
      </Group>
      <AnimationSlider
        animation={animation}
        isOn={shown.keypoints}
        step={step}
        onStep={onStep}
      />
    </Stack>
  );
}
