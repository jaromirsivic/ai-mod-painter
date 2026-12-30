/** What the card Info says of a folder: what the scene does not state is left out. */

import type { FolderDetails, IndexAircraft } from "./dataset";

export type Fact = [name: string, value: string];

const isNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
const rounded = (value: number, digits: number) => String(Number(value.toFixed(digits)));

/** The parts that are known, joined by commas. */
function parts(...found: [unknown, digits: number, (value: string) => string][]): string {
  return found
    .filter(([value]) => isNumber(value))
    .map(([value, digits, text]) => text(rounded(value as number, digits)))
    .join(", ");
}

/** `2020-11-25T09:41+00:00` as `2020-11-25 09:41 (UTC+00:00)`. */
function localTime(value: unknown): string {
  if (typeof value !== "string") return "";
  const found = /^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)[\d:.]*([+-]\d\d:\d\d)?/.exec(value);
  if (!found) return value;
  return `${found[1]} ${found[2]}${found[3] ? ` (UTC${found[3]})` : ""}`;
}

const known = (facts: Fact[]) => facts.filter(([, value]) => value !== "");

export function sceneFacts({ airport, weather, controls }: FolderDetails): Fact[] {
  const { visibility_km, sampled_local_time } = weather ?? {};
  const sun = controls ?? {};
  return known([
    ["Airport", airport ?? ""],
    ["Local time", localTime(sampled_local_time)],
    ["Visibility", parts([visibility_km, 1, (km) => `${km} km`])],
    [
      "Sun",
      parts(
        [sun.Sun_elevation_deg, 1, (deg) => `${deg}° above the horizon`],
        [sun.Sun_azimuth_deg, 1, (deg) => `azimuth ${deg}°`],
      ),
    ],
    [
      "Clouds",
      parts(
        [sun.Cloud_coverage_pct, 0, (pct) => `${pct} %`],
        [sun.Cloud_type, 1, (type) => `type ${type}`],
        [sun.Cloud_base_m, 0, (m) => `base ${m} m`],
      ),
    ],
  ]);
}

export function aircraftFacts(aircraft: IndexAircraft): Fact[] {
  return known([
    ["Livery", aircraft.livery?.name || aircraft.livery?.id || ""],
    ["Operation", aircraft.operation ?? ""],
    ["Distance", parts([aircraft.distance, 1, (m) => `${m} m`])],
  ]);
}
