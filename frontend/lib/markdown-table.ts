export type MarkdownTable = {
  caption: string | null;
  header: string[];
  rows: string[][];
};

const SEPARATOR = /^\s*\|?[\s:|-]+\|?\s*$/;

function isSeparator(line: string): boolean {
  return SEPARATOR.test(line) && line.includes("-");
}

function cells(line: string): string[] {
  const trimmed = line.trim();
  const inner = trimmed.replace(/^\|/, "").replace(/\|$/, "");
  return inner.split("|").map((cell) => cell.trim());
}

export function parseMarkdownTable(text: string): MarkdownTable | null {
  const lines = text.split("\n").filter((line) => line.trim() !== "");
  if (lines.length < 2) return null;

  const separatorIndex = lines.findIndex(isSeparator);
  if (separatorIndex < 1) return null;

  const header = cells(lines[separatorIndex - 1]);
  if (header.length < 2) return null;

  const caption = lines
    .slice(0, separatorIndex - 1)
    .join(" ")
    .trim();

  const rows = lines
    .slice(separatorIndex + 1)
    .filter((line) => line.includes("|"))
    .map(cells)
    .map((row) => {
      if (row.length === header.length) return row;
      const padded = row.slice(0, header.length);
      while (padded.length < header.length) padded.push("");
      return padded;
    });

  if (rows.length === 0) return null;

  return { caption: caption === "" ? null : caption, header, rows };
}
