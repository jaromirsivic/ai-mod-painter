/** The saved sets of keypoints: a list to choose from, Save as… and Delete. */

import { Button, Group, Select } from "@mantine/core";
import { EMPTY_SET, type KeypointSet, sameSet } from "../state/shapes";
import { useAsk } from "./ask";

interface Props {
  /** Those of the dataset, which stay as they are. */
  given: Record<string, KeypointSet>;
  /** Those of the user; one with the name of a given one takes its place. */
  own: Record<string, KeypointSet>;
  /** What the window shows now. */
  current: KeypointSet;
  onChoose: (set: KeypointSet) => void;
  onSets: (sets: Record<string, KeypointSet>) => void;
}

export function SavedRow({ given, own, current, onChoose, onSets }: Props) {
  const ask = useAsk();
  const sets = { ...given, ...own };
  const names = Object.keys(sets).sort((a, b) => a.localeCompare(b));
  const name = names.find((one) => sameSet(sets[one], current)) ?? null;

  const choose = async (wanted: string | null) => {
    if (wanted === null || wanted === name) return;
    const question =
      "The current ticks, polygons and TicTacs are not saved under a name. Replace them?";
    const isLost = name === null && !sameSet(current, EMPTY_SET);
    if (!isLost || (await ask.confirm("Keypoints", question, "Replace"))) onChoose(sets[wanted]);
  };
  const save = async () => {
    const wanted = await ask.name("Save keypoints", name ?? "");
    if (wanted === null) return;
    const question = `Replace the saved keypoints “${wanted}”?`;
    if (Object.hasOwn(sets, wanted) && !(await ask.confirm("Keypoints", question, "Replace"))) {
      return;
    }
    onSets({ ...own, [wanted]: current });
  };
  const remove = async () => {
    const back = Object.hasOwn(given, name!) ? " Those of the dataset come back." : "";
    const question = `Delete the saved keypoints “${name}”?${back}`;
    if (!(await ask.confirm("Keypoints", question, "Delete"))) return;
    onSets(Object.fromEntries(Object.entries(own).filter(([one]) => one !== name)));
    if (back) onChoose(given[name!]);
  };
  return (
    <Group gap="xs" wrap="nowrap">
      <Select
        flex={1}
        size="xs"
        aria-label="Saved keypoints"
        placeholder={names.length ? "Choose saved keypoints" : "No saved keypoints"}
        data={names}
        value={name}
        disabled={!names.length}
        onChange={choose}
        comboboxProps={{ zIndex: 500 }}
      />
      <Button size="xs" variant="default" onClick={save}>
        Save as…
      </Button>
      <Button
        size="xs"
        variant="default"
        disabled={name === null || !Object.hasOwn(own, name)}
        onClick={remove}
      >
        Delete
      </Button>
    </Group>
  );
}
