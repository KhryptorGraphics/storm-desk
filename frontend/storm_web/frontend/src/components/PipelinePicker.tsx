import type { Pipeline } from "../types";

interface Props {
  value: Pipeline;
  onChange: (p: Pipeline) => void;
}

export default function PipelinePicker({ value, onChange }: Props) {
  return (
    <div style={{ display: "flex", gap: "1rem" }}>
      <label>
        <input
          type="radio"
          style={{ width: "auto" }}
          checked={value === "storm"}
          onChange={() => onChange("storm")}
        />{" "}
        STORM Wiki
      </label>
      <label>
        <input
          type="radio"
          style={{ width: "auto" }}
          checked={value === "costorm"}
          onChange={() => onChange("costorm")}
        />{" "}
        Co-STORM
      </label>
    </div>
  );
}