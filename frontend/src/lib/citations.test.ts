import { describe, expect, it } from "vitest";
import { footnotes } from "./citations";

const A = "11111111-2222-3333-4444-555555555555";
const B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

describe("footnotes", () => {
  it("numbers citations by first appearance and reuses numbers", () => {
    const { markdown, notes } = footnotes(`Try X [job:${A}] or Y [evidence:${B}]; X again [job:${A}].`);
    expect(notes).toEqual([
      { n: 1, kind: "job", id: A },
      { n: 2, kind: "evidence", id: B },
    ]);
    expect(markdown).toBe(`Try X [1](#cite-job:${A}) or Y [2](#cite-evidence:${B}); X again [1](#cite-job:${A}).`);
  });

  it("leaves ordinary brackets and malformed ids alone", () => {
    const text = "Use [this] and [job:not-a-uuid].";
    expect(footnotes(text)).toEqual({ markdown: text, notes: [] });
  });

  it("treats ids case-insensitively", () => {
    const { notes } = footnotes(`[job:${A.toUpperCase()}] [job:${A}]`);
    expect(notes).toHaveLength(1);
  });
});
