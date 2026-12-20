export interface HeadingItem {
  id: string;
  text: string;
  level: number;
}

/** GitHub-style heading slug shared by the TOC and the Markdown renderer. */
export function slugifyHeading(text: string): string {
  const base = text
    .toLowerCase()
    .replace(/\[(\d+(?:\s*,\s*\d+)*)\]/g, '')
    .replace(/[`*_~]/g, '')
    .replace(/&[a-z]+;/g, '')
    .replace(/[^a-z0-9\s-]/g, '')
    .trim()
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-');
  return base || 'section';
}

/** Extract headings from Markdown (outside fenced code blocks) with de-duplicated slugs. */
export function extractHeadings(markdown: string): HeadingItem[] {
  const headings: HeadingItem[] = [];
  const counts = new Map<string, number>();
  let inFence = false;
  for (const rawLine of (markdown || '').split(/\r?\n/)) {
    const line = rawLine.trimEnd();
    if (/^\s*(```|~~~)/.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const match = /^(#{1,4})\s+(.+?)\s*#*$/.exec(line);
    if (!match) continue;
    const level = match[1].length;
    const text = match[2].replace(/\[(\d+(?:\s*,\s*\d+)*)\]/g, '').replace(/[`*_]/g, '').trim();
    const base = slugifyHeading(text);
    const seen = counts.get(base) ?? 0;
    counts.set(base, seen + 1);
    const id = seen === 0 ? base : `${base}-${seen}`;
    headings.push({ id, text, level });
  }
  return headings;
}

export function tableOfContents(markdown: string): HeadingItem[] {
  return extractHeadings(markdown).filter(
    (h) => (h.level === 2 || h.level === 3) && h.text.toLowerCase() !== 'references',
  );
}
