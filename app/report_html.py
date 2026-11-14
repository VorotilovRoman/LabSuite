"""Portable HTML report rendering, independent of Qt and external Markdown viewers."""
from __future__ import annotations
import base64
from html import escape, unescape
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image
import markdown


class ImageEmbedder(HTMLParser):
    def __init__(self, root):
        super().__init__(convert_charrefs=False)
        self.root = Path(root)
        self.parts = []
        self.missing = []
        self.images = 0

    def handle_starttag(self, tag, attrs):
        if tag != 'img':
            self.parts.append(self.get_starttag_text())
            return
        attrs = dict(attrs)
        src = attrs.get('src', '')
        if src.startswith('data:image/'):
            self.images += 1
        else:
            parsed = urlsplit(unescape(src))
            path = Path(unquote(parsed.path))
            if not path.is_absolute():
                path = self.root / path
            if parsed.scheme not in ('', 'file') or not path.is_file():
                self.missing.append(src)
                self.parts.append('<p><b>Изображение недоступно:</b> ' + escape(src) + '</p>')
                return
            try:
                with Image.open(path) as original:
                    image = original.convert('RGBA')
                    image.thumbnail((1000, 1000))
                    data = BytesIO()
                    image.save(data, format='PNG')
                    attrs.update(src='data:image/png;base64,' + base64.b64encode(data.getvalue()).decode('ascii'),
                                 width=str(image.width), height=str(image.height))
                self.images += 1
            except (OSError, ValueError):
                self.missing.append(src)
                self.parts.append('<p><b>Не удалось прочитать изображение:</b> ' + escape(src) + '</p>')
                return
        self.parts.append('<img ' + ' '.join(f'{key}="{escape(value or "", quote=True)}"' for key, value in attrs.items()) + '>')

    def handle_startendtag(self, tag, attrs):
        if tag == 'img':
            self.handle_starttag(tag, attrs)
        else:
            self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag): self.parts.append(f'</{tag}>')
    def handle_data(self, data): self.parts.append(data)
    def handle_entityref(self, name): self.parts.append(f'&{name};')
    def handle_charref(self, name): self.parts.append(f'&#{name};')
    def handle_comment(self, data): self.parts.append('<!--' + data + '-->')


def render_html(source, root):
    renderer = ImageEmbedder(root)
    renderer.feed(markdown.markdown(source, extensions=['tables', 'fenced_code', 'sane_lists']))
    html = '''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Лабораторный отчёт</title><style>
body { font-family: sans-serif; line-height: 1.5; color: #20242a; background: white; margin: 24px; }
img { max-width: 100%; height: auto; } table { border-collapse: collapse; margin: 12px 0; }
th, td { border: 1px solid #aab2bd; padding: 6px; text-align: left; }
th { background: #eaf0f7; } pre { white-space: pre-wrap; background: #f3f5f7; padding: 12px; }
blockquote { border-left: 3px solid #9aa9be; padding-left: 12px; color: #465065; }
</style></head><body>''' + ''.join(renderer.parts) + '</body></html>'
    return html, {'images': renderer.images, 'missing': renderer.missing}


def export_html(report):
    report = Path(report)
    html, status = render_html(report.read_text(encoding='utf-8-sig'), report.parent)
    target = report.with_suffix('.html')
    target.write_text(html, encoding='utf-8')
    return target, status
