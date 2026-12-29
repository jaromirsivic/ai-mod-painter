/** The card General: what of the folder is shown and what is drawn over it. */

import { ActionIcon, Button, Divider, Group, Kbd, Stack, Text } from "@mantine/core";
import { LAYERS, type LayerId } from "../data/dataset";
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
  /** Something is saved in the browser. */
  canForget: boolean;
  onForget: () => void;
  isLost: boolean;
}

export function GeneralCard(props: Props) {
  const { shown, onShown, onAdd, onSelect, canForget, onForget, isLost } = props;
  const toggle = (key: string, label: string, isOn: boolean, tip: string) => (
    <Button
      fullWidth
      variant={isOn ? "filled" : "default"}
      aria-pressed={isOn}
      title={tip}
      justify="space-between"
      rightSection={<Kbd size="xs">{key}</Kbd>}
      onClick={() => onShown(switchedBy(key, shown)!)}
    >
      {label}
    </Button>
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
      {toggle("R", "Show Rectangle", shown.rectangle, "A rectangle around every aircraft")}
      <Group gap={6} wrap="nowrap">
        {toggle("K", "Show Keypoints", shown.keypoints, "The keypoints of every aircraft")}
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
          title="Select keypoints, polygons and tic tacs"
          onClick={onSelect}
        >
          <Icon name="more" />
        </ActionIcon>
      </Group>
      {toggle("F", "Auto Focus", shown.autoFocus, "Zoom to the aircraft of every folder")}
      <Divider />
      <Text size="xs" c={isLost ? "orange" : "dimmed"}>
        {isLost
          ? "This browser does not let the page save: your keypoints, polygons and tic tacs last until you close it."
          : "Your keypoints, polygons and tic tacs are saved in this browser only, never in the dataset."}
      </Text>
      <Button variant="default" size="xs" disabled={!canForget} onClick={onForget}>
        Forget all…
      </Button>
    </Stack>
  );
}
