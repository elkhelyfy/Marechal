const TOKEN_RE =
  /("(?:\\.|[^"\\])*"(?=\s*:))|("(?:\\.|[^"\\])*")|(-?\d+\.?\d*(?:[eE][+-]?\d+)?)|(\btrue\b|\bfalse\b|\bnull\b)/g;

function highlight(line: string) {
  const tokens = line.split(TOKEN_RE);
  return tokens.map((tok, i) => {
    if (!tok) return null;
    const group = (i - 1) % 4;
    let cls = "";
    if (group === 0) cls = "text-sky-300";
    else if (group === 1) cls = "text-amber-300";
    else if (group === 2) cls = "text-emerald-300";
    else if (group === 3) cls = "text-purple-300";
    return (
      <span key={i} className={cls || undefined}>
        {tok}
      </span>
    );
  });
}

export function JsonView({ text }: { text: string }) {
  let pretty = text;
  let isJson = false;
  try {
    pretty = JSON.stringify(JSON.parse(text), null, 2);
    isJson = true;
  } catch {
  }

  if (!isJson) {
    return (
      <pre className="whitespace-pre-wrap font-mono text-xs leading-6 text-white/85">{text}</pre>
    );
  }

  const lines = pretty.split("\n");
  return (
    <div className="flex font-mono text-xs leading-6">
      <div className="select-none pr-3 text-right text-white/25" aria-hidden="true">
        {lines.map((_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
      </div>
      <pre className="flex-1 whitespace-pre-wrap text-white/85">
        {lines.map((line, i) => (
          <div key={i}>{highlight(line)}</div>
        ))}
      </pre>
    </div>
  );
}
