import { Fragment, type ReactNode } from "react";

/**
 * Renders the small Markdown subset AI answers use: paragraphs, "-"/"*"/"1."
 * lists (one level of nesting), "#" headings, **bold**, *italic* and `code`.
 * It builds React elements, never HTML strings, so answer text can't inject markup.
 */
export function SimpleMarkdown({ text, className = "" }: { text: string; className?: string }) {
  return <div className={`flex flex-col gap-2 ${className}`}>{blocks(text)}</div>;
}

type ListItem = { text: string; children: string[] };

function blocks(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let paragraph: string[] = [];
  let list: { ordered: boolean; items: ListItem[] } | null = null;

  const flushParagraph = () => {
    if (paragraph.length) {
      out.push(
        <p key={out.length}>
          {paragraph.map((l, i) => (
            <Fragment key={i}>
              {i > 0 && <br />}
              {inline(l)}
            </Fragment>
          ))}
        </p>
      );
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list) {
      const Tag = list.ordered ? "ol" : "ul";
      out.push(
        <Tag key={out.length} className={`${list.ordered ? "list-decimal" : "list-disc"} flex flex-col gap-1 pl-5`}>
          {list.items.map((item, i) => (
            <li key={i}>
              {inline(item.text)}
              {item.children.length > 0 && (
                <ul className="mt-1 flex list-[circle] flex-col gap-0.5 pl-5">
                  {item.children.map((c, j) => (
                    <li key={j}>{inline(c)}</li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </Tag>
      );
      list = null;
    }
  };

  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    const bullet = /^(\s*)([-*•]|\d+[.)])\s+(.*)$/.exec(line);
    const heading = /^#{1,6}\s+(.*)$/.exec(line.trim());
    if (!line.trim()) {
      flushParagraph();
      flushList();
    } else if (heading) {
      flushParagraph();
      flushList();
      out.push(
        <p key={out.length} className="font-semibold">
          {inline(heading[1])}
        </p>
      );
    } else if (bullet) {
      flushParagraph();
      const nested = bullet[1].length >= 2;
      const ordered = /\d/.test(bullet[2]);
      if (nested && list?.items.length) {
        list.items[list.items.length - 1].children.push(bullet[3]);
      } else {
        if (!list || list.ordered !== ordered) {
          flushList();
          list = { ordered, items: [] };
        }
        list.items.push({ text: bullet[3], children: [] });
      }
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  flushList();
  return out;
}

const INLINE = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\s][^*]*\*)/g;

function inline(text: string): ReactNode[] {
  return text.split(INLINE).map((part, i) => {
    if (/^(\*\*|__).+\1$/.test(part)) return <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>;
    if (/^`.+`$/.test(part)) return <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">{part.slice(1, -1)}</code>;
    if (/^\*[^*\s][^*]*\*$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}
