import type { ReactNode } from "react";

interface MarkdownTextProps {
  content: string;
  isStreaming?: boolean;
}

/**
 * Safe, lightweight Markdown renderer that emits pure React elements only.
 * Never uses dangerouslySetInnerHTML and never executes raw HTML.
 * Supports: headings (#-####), ordered/unordered lists, paragraphs,
 * **bold** (medium weight for calm typography), *italic*, and `inline code`.
 */
function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  // Matches: **bold**, *italic*, or `code`
  const pattern = /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let partIdx = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const token = match[0];
    const key = `${keyPrefix}-${partIdx++}`;

    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(
        <strong key={key} className="font-medium text-ink">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith("*") && token.endsWith("*")) {
      nodes.push(
        <em key={key} className="italic">
          {token.slice(1, -1)}
        </em>
      );
    } else if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="px-1.5 py-0.5 rounded bg-ivory border border-border text-[13px] font-mono text-ink"
        >
          {token.slice(1, -1)}
        </code>
      );
    }

    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

type Block =
  | { type: "heading"; level: number; text: string }
  | { type: "ul"; items: string[] }
  | { type: "ol"; items: string[] }
  | { type: "paragraph"; lines: string[] };

function parseBlocks(raw: string): Block[] {
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    const headingMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      blocks.push({
        type: "heading",
        level: headingMatch[1].length,
        text: headingMatch[2],
      });
      i++;
      continue;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ""));
        i++;
      }
      blocks.push({ type: "ul", items });
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i++;
      }
      blocks.push({ type: "ol", items });
      continue;
    }

    const paraLines: string[] = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (
        !cur ||
        /^(#{1,4})\s+/.test(cur) ||
        /^[-*]\s+/.test(cur) ||
        /^\d+\.\s+/.test(cur)
      ) {
        break;
      }
      paraLines.push(lines[i]);
      i++;
    }
    blocks.push({ type: "paragraph", lines: paraLines });
  }

  return blocks;
}

export function MarkdownText({ content, isStreaming = false }: MarkdownTextProps) {
  const blocks = parseBlocks(content);
  const cursor = isStreaming ? (
    <span
      aria-hidden="true"
      className="inline-block w-[2px] h-[1em] align-[-0.15em] ml-0.5 bg-forest animate-pulse"
    />
  ) : null;

  if (blocks.length === 0) {
    return cursor ? <div className="leading-[1.68]">{cursor}</div> : null;
  }

  return (
    <div className="space-y-2.5 text-[14.5px] leading-[1.68] text-ink break-words max-w-[68ch]">
      {blocks.map((block, idx) => {
        const isLast = idx === blocks.length - 1;
        const key = `blk-${idx}`;

        if (block.type === "heading") {
          const sizeClass =
            block.level === 1
              ? "text-[18px] font-medium text-ink tracking-[-0.015em] pt-1"
              : block.level === 2
                ? "text-[16px] font-medium text-ink tracking-[-0.01em] pt-0.5"
                : "text-[14.5px] font-medium text-ink";
          const HeadingTag =
            block.level === 1
              ? "h2"
              : block.level === 2
                ? "h3"
                : "h4";
          return (
            <HeadingTag key={key} className={sizeClass}>
              {renderInline(block.text, key)}
              {isLast && cursor}
            </HeadingTag>
          );
        }

        if (block.type === "ul") {
          return (
            <ul key={key} className="list-disc pl-5 space-y-1.5 marker:text-ink-tertiary">
              {block.items.map((item, itemIdx) => (
                <li key={`${key}-${itemIdx}`} className="pl-0.5">
                  {renderInline(item, `${key}-${itemIdx}`)}
                  {isLast && itemIdx === block.items.length - 1 && cursor}
                </li>
              ))}
            </ul>
          );
        }

        if (block.type === "ol") {
          return (
            <ol key={key} className="list-decimal pl-5 space-y-1.5 marker:text-ink-tertiary marker:tabular-nums">
              {block.items.map((item, itemIdx) => (
                <li key={`${key}-${itemIdx}`} className="pl-0.5">
                  {renderInline(item, `${key}-${itemIdx}`)}
                  {isLast && itemIdx === block.items.length - 1 && cursor}
                </li>
              ))}
            </ol>
          );
        }

        return (
          <p key={key} className="whitespace-pre-wrap">
            {block.lines.map((line, lineIdx) => (
              <span key={`${key}-l-${lineIdx}`}>
                {lineIdx > 0 && "\n"}
                {renderInline(line, `${key}-l-${lineIdx}`)}
              </span>
            ))}
            {isLast && cursor}
          </p>
        );
      })}
    </div>
  );
}
