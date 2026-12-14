import { Pipe, PipeTransform } from '@angular/core';

/**
 * Minimal, safe Markdown renderer for assistant replies.
 * Input is HTML-escaped first, so only the tags produced here can appear.
 * Supports: paragraphs, headings, **bold**, *italic*, `code`, ``` blocks,
 * bullet lists and numbered lists.
 */
@Pipe({ name: 'markdown' })
export class MarkdownPipe implements PipeTransform {
  transform(value: string | null | undefined): string {
    if (!value) {
      return '';
    }

    const lines = escapeHtml(value).replace(/\r\n/g, '\n').split('\n');
    const out: string[] = [];
    let list: 'ul' | 'ol' | null = null;
    let inCode = false;
    let code: string[] = [];
    let para: string[] = [];

    const flushPara = () => {
      if (para.length) {
        out.push(`<p>${inline(para.join('<br>'))}</p>`);
        para = [];
      }
    };
    const closeList = () => {
      if (list) {
        out.push(`</${list}>`);
        list = null;
      }
    };

    for (const line of lines) {
      if (line.trim().startsWith('```')) {
        if (inCode) {
          out.push(`<pre><code>${code.join('\n')}</code></pre>`);
          code = [];
          inCode = false;
        } else {
          flushPara();
          closeList();
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        code.push(line);
        continue;
      }

      const heading = /^\s*(#{1,6})\s+(.*)$/.exec(line);
      const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
      const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);

      if (heading) {
        flushPara();
        closeList();
        out.push(`<h4 class="md-heading">${inline(heading[2])}</h4>`);
      } else if (bullet || numbered) {
        flushPara();
        const kind = bullet ? 'ul' : 'ol';
        if (list !== kind) {
          closeList();
          out.push(`<${kind}>`);
          list = kind;
        }
        out.push(`<li>${inline((bullet ?? numbered)![1])}</li>`);
      } else if (!line.trim()) {
        flushPara();
        closeList();
      } else {
        closeList();
        para.push(line);
      }
    }

    if (inCode) {
      out.push(`<pre><code>${code.join('\n')}</code></pre>`);
    }
    flushPara();
    closeList();
    return out.join('');
  }
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function inline(s: string): string {
  return s
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>');
}
