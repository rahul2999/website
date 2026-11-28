"""Generate llms.txt from index.html, or serve a live preview with --serve PORT."""
import argparse
import re
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import TreeBuilder

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://rahulbits.com/"
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tree = TreeBuilder()

    def handle_starttag(self, tag, attrs):
        self.tree.start(tag, dict(attrs))
        if tag in VOID:
            self.tree.end(tag)

    def handle_endtag(self, tag):
        if tag not in VOID:
            self.tree.end(tag)

    def handle_data(self, data):
        self.tree.data(data)


def render(node):
    tag, attrs = node.tag, node.attrib
    if attrs.get("aria-hidden") == "true" or "hidden" in attrs or tag in {"script", "style", "nav"}:
        return ""
    if attrs.get("id") == "local-time":
        return "\n\nTime zone: Europe/London\n\n"
    content = (node.text or "") + "".join(render(c) + (c.tail or "") for c in node)
    text = " ".join(content.split())
    if tag == "img":
        return f"![{attrs.get('alt', '')}]({urljoin(BASE, attrs['src'])})"
    if tag == "a":
        return f"[{text}]({urljoin(BASE, attrs['href'])})"
    if re.fullmatch("h[1-6]", tag):
        return "\n\n" + "#" * int(tag[1]) + " " + text + "\n\n"
    if attrs.get("id") == "last-updated":
        return "\n\n" + text.replace("Last updated ", "Last updated: ", 1)
    if tag == "li":
        return "\n- " + text + "\n"
    if tag in {"p", "summary", "div", "article", "section", "details", "ul", "ol"}:
        return "\n\n" + content.strip() + "\n\n"
    return content


def markdown(root):
    parser = Document()
    parser.feed((root / "index.html").read_text())
    parser.close()
    tree = parser.tree.close()
    blocks = []
    for selector in (".//header", ".//main[@id='human-view']", ".//footer"):
        node = tree.find(selector)
        if node is None:
            raise ValueError(f"Missing portfolio section: {selector}")
        if node.tag == "footer":
            blocks.append("---")
        blocks.append(render(node))
    text = "\n\n".join(blocks)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in text.splitlines())).strip() + "\n"


class Preview(SimpleHTTPRequestHandler):
    def do_GET(self):
        if urlsplit(self.path).path != "/llms.txt":
            return super().do_GET()
        data = markdown(Path(self.directory)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=int, metavar="PORT")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.serve:
        handler = partial(Preview, directory=str(args.root))
        ThreadingHTTPServer(("127.0.0.1", args.serve), handler).serve_forever()
    else:
        (args.root / "llms.txt").write_text(markdown(args.root))
