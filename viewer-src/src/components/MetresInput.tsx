/** A length in metres. A number being typed counts only after Enter or on leaving the field. */

import { NumberInput } from "@mantine/core";
import { useEffect, useState } from "react";

const DECIMALS = 3;
const FARTHEST = 1000;

interface Props {
  label: string;
  tip: string;
  value: number;
  min?: number;
  disabled?: boolean;
  onChange: (value: number) => void;
}

export function MetresInput({ label, tip, value, min = -FARTHEST, disabled, onChange }: Props) {
  const [typed, setTyped] = useState<number | string>(value);
  useEffect(() => setTyped(value), [value]);
  const use = (next: number | string) => {
    const isValid = next !== "" && Number.isFinite(Number(next));
    const wanted = isValid ? Math.min(Math.max(Number(next), min), FARTHEST) : value;
    setTyped(wanted);
    if (wanted !== value) onChange(wanted);
  };
  return (
    <NumberInput
      size="xs"
      label={label}
      title={tip}
      value={typed}
      min={min}
      max={FARTHEST}
      step={0.1}
      decimalScale={DECIMALS}
      suffix=" m"
      disabled={disabled}
      onValueChange={({ floatValue }, { source }) => {
        setTyped(floatValue ?? "");
        // The arrows, not the keyboard.
        if ((source as string) !== "event" && (source as string) !== "prop") use(floatValue ?? "");
      }}
      onBlur={() => use(typed)}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          use(typed);
        }
      }}
    />
  );
}
