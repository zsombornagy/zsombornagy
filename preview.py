"""Run python3 preview.py to preview this profile. Requires Python 3.9+.

The first run installs the HTML and Markdown parsers in a private environment.
GitHub supplies the public profile and styles. Local Markdown stays on this Mac.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
PROFILE = "https://github.com/zsombornagy"
IMAGES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif"}
DEPS = ["beautifulsoup4==4.13.5", "mistune==3.1.4"]


def setup():
    import venv
    cache = Path.home() / ".cache" / "zsombornagy-preview"
    env = cache / f"py{sys.version_info.major}.{sys.version_info.minor}"
    if Path(sys.prefix) == env:
        return
    python = env / "bin/python"
    marker = env / "requirements.txt"
    if not python.exists() or not marker.exists() or marker.read_text() != str(DEPS):
        print(f"Installing preview dependencies in {env}", flush=True)
        venv.create(env, with_pip=True)
        subprocess.run([python, "-m", "pip", "install", "-q", *DEPS], check=True)
        marker.write_text(str(DEPS))
    os.execv(python, [str(python), *sys.argv])


def load_profile(theme):
    from bs4 import BeautifulSoup
    with urlopen(PROFILE, timeout=20) as response:
        page = BeautifulSoup(response.read().decode(), "html.parser")
    article = page.select_one("article.markdown-body")
    if not article:
        raise SystemExit("GitHub's public profile did not contain a README.")
    # Keep GitHub's layout and CSS without running its scripts or login forms.
    for tag in page.select("script, template, iframe, form, meta[http-equiv]"):
        tag.decompose()
    for tag in page.select('[href^="/"]'):
        tag["href"] = urljoin(PROFILE, tag["href"])
    page.html["data-color-mode"] = theme
    page.title.string = "Local preview · Zsombor Nagy"
    article.clear()
    article.append("PREVIEW_README_CONTENT")
    page.body.append(page.new_tag("script", src="/reload.js"))
    return str(page)


def render():
    import mistune
    from bs4 import BeautifulSoup
    markdown = mistune.create_markdown(escape=False, plugins=["table", "strikethrough", "task_lists"])
    content = markdown((ROOT / "README.md").read_text(encoding="utf-8"))
    html = BeautifulSoup(content, "html.parser")
    for image in html.select("img"):
        image["style"] = "max-width: 100%;"
    for heading in html.select("h1,h2,h3,h4,h5,h6"):
        heading["class"] = "heading-element"
        heading.wrap(html.new_tag("div", attrs={"class": "markdown-heading", "dir": "auto"}))
    for table in html.select("table"):
        table.wrap(html.new_tag("markdown-accessiblity-table"))
    return str(html)


def revision():
    files = [ROOT / "README.md", *sorted((ROOT / "previews").rglob("*"))]
    return str(hash(tuple((p, p.stat().st_mtime_ns) for p in files if p.is_file())))


WATCH = """
const version = document.currentScript.dataset.version;
setInterval(async () => {
  try {
    const response = await fetch('/revision');
    if (response.ok && await response.text() !== version)
      location.reload();
  } catch {} // The preview server may have stopped.
}, 800);
"""


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            version = revision()
            page = self.server.profile.replace('PREVIEW_README_CONTENT', render(), 1)
            page = page.replace('src="/reload.js"', f'src="/reload.js" data-version="{version}"')
            self.send_data(page.encode(), "text/html")
        elif path == "/reload.js":
            self.send_data(WATCH.encode(), "text/javascript")
        elif path == "/revision":
            self.send_data(revision().encode(), "text/plain")
        elif path.startswith("/previews/"):
            file = (ROOT / path[1:]).resolve()
            mime = IMAGES.get(file.suffix.lower())
            if file.is_relative_to(ROOT / "previews") and file.is_file() and mime:
                return self.send_data(file.read_bytes(), mime)
            self.send_error(404)
        else:
            self.send_error(404)

    def send_data(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy",
                         "script-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", choices=["auto", "light", "dark"], default="auto")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    setup()
    with ThreadingHTTPServer(("127.0.0.1", 0), Preview) as server:
        server.profile = load_profile(args.theme)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Preview at {url} (Ctrl-C to stop)", flush=True)
        if not args.no_open:
            if sys.platform == "darwin":
                subprocess.run(["open", "-a", "Safari", url], check=False)
            else:
                webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
