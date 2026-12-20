import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { slugifyHeading } from '../lib/markdown';

const CITATION_PATTERN = /\[(\d+(?:\s*,\s*\d+)*)\]/g;

/** Remark plugin: turns inline citation markers like [1] or [2, 4] into anchors to the reference list. */
function remarkCitations() {
  return (tree: unknown) => {
    const walk = (node: any) => {
      if (!node || !Array.isArray(node.children)) return;
      if (['code', 'inlineCode', 'link', 'linkReference', 'definition'].includes(node.type)) return;
      const next: any[] = [];
      for (const child of node.children) {
        if (child.type === 'text' && typeof child.value === 'string' && /\[\d+(?:\s*,\s*\d+)*\]/.test(child.value)) {
          const text: string = child.value;
          const regex = new RegExp(CITATION_PATTERN.source, 'g');
          let lastIndex = 0;
          let match: RegExpExecArray | null;
          while ((match = regex.exec(text)) !== null) {
            if (match.index > lastIndex) {
              next.push({ type: 'text', value: text.slice(lastIndex, match.index) });
            }
            const numbers = match[1]
              .split(',')
              .map((part) => parseInt(part.trim(), 10))
              .filter((n) => !Number.isNaN(n) && n > 0);
            next.push({
              type: 'link',
              url: `#ref-${numbers[0] ?? 1}`,
              data: { hProperties: { className: ['citation-link'], 'data-citations': match[1].trim() } },
              children: [{ type: 'text', value: match[0] }],
            });
            lastIndex = match.index + match[0].length;
          }
          if (lastIndex < text.length) {
            next.push({ type: 'text', value: text.slice(lastIndex) });
          }
        } else {
          if (child.children) walk(child);
          next.push(child);
        }
      }
      node.children = next;
    };
    walk(tree);
  };
}

function hastText(node: any): string {
  if (!node) return '';
  if (node.type === 'text') return node.value ?? '';
  if (Array.isArray(node.children)) return node.children.map(hastText).join('');
  return '';
}

/** Rehype plugin: adds deterministic heading ids and `ref-N` ids to reference list items. */
function rehypeArticleIds() {
  return (tree: unknown) => {
    const counts = new Map<string, number>();
    let inReferences = false;
    let refIndex = 0;
    const walk = (node: any) => {
      if (!node) return;
      if (node.type === 'element' && /^h[1-4]$/.test(node.tagName)) {
        const text = hastText(node).trim();
        const base = slugifyHeading(text);
        const seen = counts.get(base) ?? 0;
        counts.set(base, seen + 1);
        const normalized = text.toLowerCase().replace(/[^a-z]/g, '');
        const isRefs = ['references', 'bibliography', 'sources', 'workscited'].includes(normalized);
        node.properties = {
          ...(node.properties ?? {}),
          id: isRefs ? 'references' : seen === 0 ? base : `${base}-${seen}`,
        };
        if (node.tagName === 'h2' || node.tagName === 'h3') {
          inReferences = isRefs;
          if (isRefs) refIndex = 0;
        }
      }
      if (inReferences && node.type === 'element' && node.tagName === 'li') {
        refIndex += 1;
        node.properties = { ...(node.properties ?? {}), id: `ref-${refIndex}` };
        return;
      }
      if (Array.isArray(node.children)) node.children.forEach(walk);
    };
    walk(tree);
  };
}

const components: Components = {
  a: ({ node: _node, href, children, ...props }) => {
    if (href && href.startsWith('#ref-')) {
      return (
        <a href={href} className="citation-link" {...props}>
          {children}
        </a>
      );
    }
    return (
      <a href={href} target="_blank" rel="noreferrer noopener" {...props}>
        {children}
      </a>
    );
  },
  table: ({ node: _node, children, ...props }) => (
    <div className="my-5 overflow-x-auto rounded-xl border border-white/10">
      <table {...props}>{children}</table>
    </div>
  ),
};

export function MarkdownArticle({ markdown }: { markdown: string }) {
  return (
    <div className="article-prose">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkCitations]}
        rehypePlugins={[rehypeArticleIds]}
        components={components}
      >
        {markdown}
      </ReactMarkdown>
    </div>
  );
}
