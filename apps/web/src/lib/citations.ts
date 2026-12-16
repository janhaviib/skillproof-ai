// The agent cites tool results as [job:<uuid>] and [evidence:<uuid>]. We turn them into
// numbered footnotes, in order of first appearance, linked to a sources list.

export interface Footnote {
  n: number;
  kind: "job" | "evidence";
  id: string;
}

const CITATION = /\[(job|evidence):([0-9a-fA-F-]{36})\]/g;

export function footnotes(text: string): { markdown: string; notes: Footnote[] } {
  const notes: Footnote[] = [];
  const index = new Map<string, number>();
  const markdown = text.replace(CITATION, (_, kind: "job" | "evidence", id: string) => {
    const key = `${kind}:${id.toLowerCase()}`;
    let n = index.get(key);
    if (n === undefined) {
      n = notes.length + 1;
      index.set(key, n);
      notes.push({ n, kind, id: id.toLowerCase() });
    }
    return `[${n}](#cite-${key})`;
  });
  return { markdown, notes };
}
