export const STAGES = [
  { id: "fetching", label: "Fetching" },
  { id: "chat", label: "Analyzing chat" },
  { id: "audio", label: "Analyzing audio" },
  { id: "gameplay", label: "Analyzing gameplay" },
  { id: "picking", label: "Picking moments" },
  { id: "rendering", label: "Rendering" },
] as const;

export const stageIndex = (stage: string) =>
  stage === "done" ? STAGES.length : STAGES.findIndex((s) => s.id === stage);
