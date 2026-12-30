/** Moves the keypoints through the frames before and after the photo. */

import { Group, Slider, Text, Tooltip } from "@mantine/core";
import { useRef } from "react";
import { type Animation, formatTime } from "../state/animation";

interface Props {
  /** `null` until it is read. */
  animation: Animation | null;
  /** The keypoints are shown. */
  isOn: boolean;
  /** How many frames after the photo. */
  step: number;
  onStep: (step: number) => void;
}

export function AnimationSlider({ animation, isOn, step, onStep }: Props) {
  const isDragged = useRef(false);
  const { frames, photo, problem } = animation ?? { frames: [], photo: 0, problem: "" };
  const count = frames.length;
  // Without frames the thumb is in the middle.
  const [min, max] = count ? [-photo, count - 1 - photo] : [-1, 1];
  const time = (at: number) => formatTime(frames[photo + at]?.time ?? 0);
  const marks = [...new Set(count ? [min, 0, max] : [0])];
  const tip = isOn
    ? problem || "Keyboard shortcut: ← and →"
    : "Turn on Show Keypoints first";
  return (
    <Tooltip label={tip}>
      <div>
        <Group justify="space-between">
          <Text size="sm" c={isOn && count ? undefined : "dimmed"}>
            Keypoints animation
          </Text>
          <Text size="sm" c={isOn && count ? undefined : "dimmed"}>
            {time(step)}
          </Text>
        </Group>
        <Slider
          size="sm"
          mx="sm"
          mt={6}
          mb="lg"
          thumbLabel="Keypoints animation"
          thumbValueText={time(step)}
          label={null}
          min={min}
          max={max}
          step={1}
          startPointValue={0}
          marks={marks.map((at) => ({
            value: at,
            label: <Text size="xs">{at ? time(at) : "0"}</Text>,
          }))}
          value={step}
          disabled={!isOn || !count}
          onChange={onStep}
          onPointerDown={() => {
            isDragged.current = true;
          }}
          onChangeEnd={() => {
            // The arrows go through the folders again; one who came by the keyboard stays.
            if (isDragged.current) (document.activeElement as HTMLElement | null)?.blur();
            isDragged.current = false;
          }}
        />
      </div>
    </Tooltip>
  );
}
