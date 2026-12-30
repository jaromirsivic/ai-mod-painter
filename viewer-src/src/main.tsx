import "@mantine/core/styles.css";
import { MantineProvider } from "@mantine/core";
import { createRoot } from "react-dom/client";
import { App } from "./components/App";
import { AskProvider } from "./components/ask";
import { schemeManager } from "./state/look";

createRoot(document.getElementById("root")!).render(
  <MantineProvider colorSchemeManager={schemeManager} defaultColorScheme="dark">
    <AskProvider>
      <App />
    </AskProvider>
  </MantineProvider>,
);
