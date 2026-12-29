/** Small windows that ask: for a yes, or for a name. */

import { Button, Group, Modal, Text, TextInput } from "@mantine/core";
import { createContext, type ReactNode, useCallback, useContext, useState } from "react";

export interface Ask {
  confirm: (title: string, question: string, yes: string) => Promise<boolean>;
  /** `null` when the user gives none. */
  name: (title: string, value: string) => Promise<string | null>;
}

const AskContext = createContext<Ask | null>(null);
export const useAsk = () => useContext(AskContext)!;

interface Question {
  title: string;
  text?: string;
  yes: string;
  /** Asks for a name, starting with this one. */
  name?: string;
  answer: (value: string | null) => void;
}

export function AskProvider({ children }: { children: ReactNode }) {
  const [question, setQuestion] = useState<Question | null>(null);
  const [name, setName] = useState("");
  const ask = useCallback(
    (asked: Omit<Question, "answer">) =>
      new Promise<string | null>((resolve) => {
        setName(asked.name ?? "");
        setQuestion({
          ...asked,
          answer: (value) => {
            setQuestion(null);
            resolve(value);
          },
        });
      }),
    [],
  );
  const [value] = useState<Ask>(() => ({
    confirm: async (title, text, yes) => (await ask({ title, text, yes })) !== null,
    name: async (title, start) => (await ask({ title, yes: "Save", name: start }))?.trim() || null,
  }));
  return (
    <AskContext value={value}>
      {children}
      <Modal
        opened={question !== null}
        onClose={() => question?.answer(null)}
        title={question?.title}
        zIndex={1000}
        centered
        transitionProps={{ duration: 0 }}
      >
        {question && (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              question.answer(name);
            }}
          >
            {question.text && <Text size="sm">{question.text}</Text>}
            {question.name !== undefined && (
              <TextInput
                label="Name"
                data-autofocus
                value={name}
                onChange={(event) => setName(event.currentTarget.value)}
              />
            )}
            <Group justify="flex-end" mt="md">
              <Button variant="default" onClick={() => question.answer(null)}>
                Cancel
              </Button>
              <Button type="submit">{question.yes}</Button>
            </Group>
          </form>
        )}
      </Modal>
    </AskContext>
  );
}
