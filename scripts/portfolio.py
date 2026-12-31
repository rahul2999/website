"""Generate llms.txt from index.html, or serve a live preview with --serve PORT."""
import argparse
import re
from datetime import datetime
from functools import partial
from io import BytesIO
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import TreeBuilder

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FILES = ("index.html", "CNAME", "brands", "links", "rahul.png", "favicon.ico")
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


def markdown(source):
    parser = Document()
    parser.feed(source)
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


def dated_page(root):
    source = (root / "index.html").read_text(encoding="utf-8")
    stamp = subprocess.check_output(
        ["git", "log", "-1", "--format=%ct", "--", *PUBLIC_FILES, "scripts/portfolio.py"],
        cwd=root, text=True,
    ).strip()
    day = datetime.fromtimestamp(int(stamp), ZoneInfo("Europe/London")).date()
    label = f"{day.day} {day:%B %Y}"
    source, count = re.subn(
        r'(<span id="last-updated"[^>]*>.*?<time datetime=")[^"]*(">)[^<]*(</time>)',
        lambda m: f"{m[1]}{day.isoformat()}{m[2]}{label}{m[3]}",
        source, flags=re.DOTALL,
    )
    if count != 1:
        raise ValueError("Expected one last-updated date in the portfolio footer")
    return source


def build(root, output):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Build into an empty directory to avoid publishing stale files")
    source = dated_page(root)
    for name in PUBLIC_FILES:
        if name == "index.html":
            (output / name).write_text(source, encoding="utf-8")
        elif (root / name).is_dir():
            shutil.copytree(root / name, output / name)
        else:
            shutil.copy2(root / name, output / name)
    (output / "llms.txt").write_text(markdown(source), encoding="utf-8")


class Preview(SimpleHTTPRequestHandler):
    def send_head(self):
        path = urlsplit(self.path).path
        if path not in {"/", "/index.html", "/llms.txt"}:
            return super().send_head()
        source = dated_page(Path(self.directory))
        raw = path == "/llms.txt"
        data = (markdown(source) if raw else source).encode()
        self.send_response(200)
        self.send_header("Content-Type", ("text/plain" if raw else "text/html") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return BytesIO(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve", type=int, metavar="PORT")
    mode.add_argument("--build", type=Path, metavar="OUTPUT")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.serve:
        handler = partial(Preview, directory=str(args.root))
        ThreadingHTTPServer(("127.0.0.1", args.serve), handler).serve_forever()
    elif args.build:
        build(args.root, args.build)
    else:
        source = (args.root / "index.html").read_text(encoding="utf-8")
        (args.root / "llms.txt").write_text(markdown(source), encoding="utf-8")
