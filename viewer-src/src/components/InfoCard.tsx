/** The card Info: what the index says of the folder shown. */

import { Stack, Table, Text, Title } from "@mantine/core";
import type { FolderDetails } from "../data/dataset";
import { aircraftFacts, type Fact, sceneFacts } from "../data/facts";

function Facts({ facts }: { facts: Fact[] }) {
  return (
    <Table withRowBorders={false} verticalSpacing={3} horizontalSpacing={0}>
      <Table.Tbody>
        {facts.map(([name, value]) => (
          <Table.Tr key={name}>
            <Table.Td c="dimmed" w={84} style={{ verticalAlign: "top" }}>
              {name}
            </Table.Td>
            <Table.Td>{value}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

interface Props {
  /** Not there until it is read. */
  folder: FolderDetails | undefined;
  /** It cannot be read. */
  isMissing: boolean;
}

export function InfoCard({ folder, isMissing }: Props) {
  if (!folder) return isMissing && <Text c="dimmed">Cannot read what the index says.</Text>;
  const scene = sceneFacts(folder);
  return (
    <Stack gap="md">
      {scene.length > 0 && <Facts facts={scene} />}
      {folder.aircraft.map((aircraft, i) => (
        <div key={aircraft.id}>
          {i === 0 && folder.aircraft.length > 1 && (
            <Text size="xs" c="dimmed">
              Main aircraft
            </Text>
          )}
          <Title order={5}>{aircraft.type || aircraft.model_id}</Title>
          <Facts facts={aircraftFacts(aircraft)} />
        </div>
      ))}
    </Stack>
  );
}
