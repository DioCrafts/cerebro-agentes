import React from "react";

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\[[A-Z0-9_-]+\]|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-slate-900 dark:text-slate-100">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("[") && part.endsWith("]")) {
      return (
        <span
          key={idx}
          className="font-mono text-xs font-semibold text-blue-700 dark:text-blue-400 tabular-nums"
        >
          {part}
        </span>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className="font-mono text-xs text-slate-800 dark:text-slate-200 bg-slate-100 dark:bg-slate-800 px-1 py-0.5 rounded"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function MarkdownLite({ texto }: { texto: string }) {
  const lines = texto.split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let currentList: string[] = [];

  const flushList = (keyBase: string) => {
    if (currentList.length === 0) return;
    blocks.push(
      <ul key={keyBase} className="list-disc pl-5 space-y-1.5 text-sm text-slate-700 dark:text-slate-300">
        {currentList.map((item, i) => (
          <li key={i} className="leading-relaxed">
            {renderInline(item)}
          </li>
        ))}
      </ul>
    );
    currentList = [];
  };

  lines.forEach((rawLine, index) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(`list-${index}`);
      return;
    }
    if (line.startsWith("### ")) {
      flushList(`list-${index}`);
      blocks.push(
        <h4
          key={`h4-${index}`}
          className="text-sm font-semibold text-slate-900 dark:text-slate-100 pt-2"
        >
          {renderInline(line.slice(4))}
        </h4>
      );
      return;
    }
    if (line.startsWith("## ") || line.startsWith("# ")) {
      flushList(`list-${index}`);
      const clean = line.replace(/^#+\s*/, "");
      blocks.push(
        <h3
          key={`h3-${index}`}
          className="text-base font-semibold text-slate-900 dark:text-slate-100 pt-2"
        >
          {renderInline(clean)}
        </h3>
      );
      return;
    }
    if (/^[-*]\s+/.test(line) || /^\d+\.\s+/.test(line)) {
      currentList.push(line.replace(/^([-*]|\d+\.)\s+/, ""));
      return;
    }
    flushList(`list-${index}`);
    blocks.push(
      <p key={`p-${index}`} className="text-sm leading-relaxed text-slate-700 dark:text-slate-300">
        {renderInline(line)}
      </p>
    );
  });

  flushList("list-final");

  return <div className="space-y-2.5">{blocks}</div>;
}
