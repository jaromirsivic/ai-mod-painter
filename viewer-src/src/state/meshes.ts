/** The surfaces of the models, each read when it is needed for the first time. */

import { useCallback, useRef, useState } from "react";
import { loadMesh } from "../data/dataset";
import { Mesh } from "../geometry/mesh";

export interface Meshes {
  ready: ReadonlyMap<string, Mesh>;
  problems: ReadonlyMap<string, string>;
  load: (model: string) => void;
}

export function useMeshes(): Meshes {
  const asked = useRef(new Set<string>());
  const [ready, setReady] = useState<ReadonlyMap<string, Mesh>>(new Map());
  const [problems, setProblems] = useState<ReadonlyMap<string, string>>(new Map());
  const load = useCallback((model: string) => {
    if (asked.current.has(model)) return;
    asked.current.add(model);
    loadMesh(model).then(
      (data) => setReady((all) => new Map(all).set(model, new Mesh(data))),
      (error: Error) => setProblems((all) => new Map(all).set(model, error.message)),
    );
  }, []);
  return { ready, problems, load };
}
