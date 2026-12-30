/** The left panel: the folders of the dataset with their tags, a hundred on a page. */

import {
  ActionIcon,
  SegmentedControl,
  Text,
  TextInput,
  UnstyledButton,
  useMantineColorScheme,
} from "@mantine/core";
import { useEffect, useRef, useState } from "react";
import type { FolderDetails, FolderEntry } from "../data/dataset";
import { PAGE_SIZE, pageTotal, typedPage } from "../state/pages";
import { Icon } from "./icons";
import classes from "./viewer.module.css";

interface Props {
  folders: readonly FolderEntry[];
  /** By the names of the folders; their tags show as soon as they are here. */
  details: ReadonlyMap<string, FolderDetails>;
  selected: number | null;
  page: number;
  onSelect: (index: number) => void;
  onPage: (page: number) => void;
}

export function FolderList({ folders, details, selected, page, onSelect, onPage }: Props) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current!.scrollTop = 0;
  }, [page]);
  useEffect(() => {
    list.current!.querySelector("[data-selected]")?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  const first = page * PAGE_SIZE;
  return (
    <>
      <div className={classes.head}>
        <SchemeSwitch />
        <div className={classes.columns}>
          <span>Name</span>
          <span>Tag</span>
        </div>
      </div>
      <div className={classes.list} ref={list} role="listbox" aria-label="Folders">
        {folders.slice(first, first + PAGE_SIZE).map((folder, i) => (
          <UnstyledButton
            key={folder.path}
            className={classes.row}
            role="option"
            tabIndex={-1}
            aria-selected={first + i === selected}
            data-selected={first + i === selected || undefined}
            title={folder.name}
            onClick={() => onSelect(first + i)}
          >
            <span className={classes.rowName}>{folder.name}</span>
            {details.get(folder.name)?.tags.map((tag) => (
              <span key={tag} className={classes.tag} title={`Tag ${tag}`}>
                {tag}
              </span>
            ))}
          </UnstyledButton>
        ))}
      </div>
      <Pager page={page} total={pageTotal(folders.length)} onPage={onPage} />
    </>
  );
}

function SchemeSwitch() {
  const { colorScheme, setColorScheme } = useMantineColorScheme();
  return (
    <SegmentedControl
      size="xs"
      m={8}
      display="flex"
      aria-label="Colors of the page"
      data={[
        { value: "light", label: "Light" },
        { value: "dark", label: "Dark" },
      ]}
      value={colorScheme}
      onChange={(scheme) => {
        setColorScheme(scheme as "light" | "dark");
        // The arrows go through the folders again.
        (document.activeElement as HTMLElement | null)?.blur();
      }}
    />
  );
}

function Pager({ page, total, onPage }: { page: number; total: number; onPage: Props["onPage"] }) {
  /** What is being typed, `null` when nothing is. */
  const [text, setText] = useState<string | null>(null);
  return (
    <div className={classes.pager}>
      <ActionIcon
        variant="default"
        aria-label="Previous page"
        disabled={page === 0}
        onClick={() => onPage(page - 1)}
      >
        <Icon name="left" />
      </ActionIcon>
      <TextInput
        size="xs"
        w={56}
        aria-label="Page"
        value={text ?? String(page + 1)}
        onChange={(event) => setText(event.currentTarget.value)}
        onBlur={() => setText(null)}
        onKeyDown={(event) => {
          if (event.key !== "Enter" && event.key !== "Escape") return;
          const wanted = event.key === "Enter" ? typedPage(text ?? "", total) : null;
          if (wanted !== null) onPage(wanted);
          setText(null);
          event.currentTarget.blur();
        }}
        styles={{ input: { textAlign: "center" } }}
      />
      <Text size="sm">/ {total}</Text>
      <ActionIcon
        variant="default"
        aria-label="Next page"
        disabled={page >= total - 1}
        onClick={() => onPage(page + 1)}
      >
        <Icon name="right" />
      </ActionIcon>
    </div>
  );
}
