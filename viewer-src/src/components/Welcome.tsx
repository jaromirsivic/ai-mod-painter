/** What a visitor sees first: the project with its license, and then the keys. */

import { Button, Group, Kbd, Stack, Text, Textarea, Title } from "@mantine/core";
import { Fragment, useEffect, useState } from "react";
import type { Manifest } from "../data/dataset";
import { Icon } from "./icons";
import { DRAG_HANDLE, MovableModal } from "./MovableModal";
import classes from "./viewer.module.css";

const KEYS: [keys: string[], what: string][] = [
  [["↑", "↓"], "The previous and the next image"],
  [["←", "→"], "Show the keypoints, and then move them back and forward in time"],
  [["F"], "Auto Focus: zoom to the aircraft, and back to the whole image"],
  [["K"], "Show and hide the keypoints"],
  [["R"], "Show and hide a rectangle around every aircraft"],
  [["M"], "Show and hide the mask"],
];

/** `manifest` is `null` when it cannot be read: then there are only the tips. */
export function Welcome({ manifest }: { manifest: Manifest | null }) {
  const [step, setStep] = useState<"license" | "tips" | "done">(manifest ? "license" : "tips");
  const isLicense = step === "license" && manifest !== null;
  const after = isLicense ? "tips" : "done";
  useEffect(() => {
    if (step === "done") return;
    // Wherever the focus is: a click beside the button takes it away. Held, it does not go on.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      if (!event.repeat) setStep(after);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, after]);
  return (
    // Only OK closes it: whoever clicks beside it would miss the tips.
    <MovableModal
      // The next one opens in the middle again.
      key={step}
      opened={step !== "done"}
      onClose={() => {}}
      closeOnClickOutside={false}
      closeOnEscape={false}
      withCloseButton={false}
      size={isLicense ? 720 : 560}
      padding="lg"
      aria-label={isLicense ? manifest.projectName : "Tips"}
    >
      <Stack>
        <Title order={1} className={`${classes.welcomeTitle} ${DRAG_HANDLE}`}>
          {isLicense ? manifest.projectName : "Tips"}
        </Title>
        {isLicense ? (
          <Textarea
            readOnly
            aria-label="License"
            value={manifest.license}
            classNames={{ input: classes.license }}
          />
        ) : (
          <Tips />
        )}
        <Group justify="flex-end">
          <Button autoFocus data-autofocus miw={96} onClick={() => setStep(after)}>
            OK
          </Button>
        </Group>
      </Stack>
    </MovableModal>
  );
}

function Tips() {
  return (
    <>
      <Text>The viewer is best controlled with the keyboard:</Text>
      <div className={classes.arrows} role="img" aria-label="The arrow keys of a keyboard">
        {(["up", "left", "down", "right"] as const).map((name) => (
          <span key={name} className={classes.arrow} data-key={name}>
            <Icon name={name} size={28} />
          </span>
        ))}
      </div>
      <div className={classes.keys}>
        {KEYS.map(([keys, what]) => (
          <Fragment key={what}>
            <Group gap={4} justify="flex-end" wrap="nowrap">
              {keys.map((key) => (
                <Kbd key={key} size="md">
                  {key}
                </Kbd>
              ))}
            </Group>
            <Text size="sm">{what}</Text>
          </Fragment>
        ))}
      </div>
    </>
  );
}
