import "@mantine/core/styles.css";
import { MantineProvider } from "@mantine/core";
import { createRoot } from "react-dom/client";
import { App } from "./components/App";
import { AskProvider } from "./components/ask";

createRoot(document.getElementById("root")!).render(
  <MantineProvider forceColorScheme="dark">
    <AskProvider>
      <App />
    </AskProvider>
  </MantineProvider>,
);
