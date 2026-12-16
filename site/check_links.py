"""Check the internal links of a built site: python3 check_links.py <folder>.

Every href and src that starts with / or is relative must reach a file (/x/ is x/index.html), and an #anchor
must be an id in the page it reaches. Prints "<page>: <href> is missing" for each fault and exits 1, else prints
"<n> pages, <m> links, all found" and exits 0. A page that makes a request to another host is a fault too:
a src, srcset or poster, the href of a link that the browser fetches, an @import or a url(), each naming
http(s):// or //host/ , in a page or a .css file. A plain <a href> to another site is no request and stays
allowed. Prints "<page>: <url> is an outside request". Python standard library only."""
import os
import posixpath
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit


# The rel values of a <link> that makes the browser fetch a file.
FETCHED_RELS = {"stylesheet", "preload", "modulepreload", "prefetch", "preconnect", "dns-prefetch", "icon",
                "manifest"}
_CSS_URL = re.compile(r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)\s]*))\s*\)", re.I)
_CSS_IMPORT = re.compile(r"@import\s*(?:url\(\s*)?(?:\"([^\"]*)\"|'([^']*)'|([^)\s;]*))", re.I)


def _outside(url):
    # type: (str) -> bool
    """True when url names another host: http(s):// or //host/, as a browser reads it (blanks and line
    breaks inside are dropped, and \\ counts as /)."""
    url = re.sub(r"[\t\r\n]", "", url).strip().replace("\\", "/")
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") or (not parts.scheme and bool(parts.netloc))


def css_outside(text):
    # type: (str) -> list
    """The outside URLs of a url() or an @import in CSS text, in order."""
    found = [next(part for part in match.groups() if part is not None) for match in _CSS_URL.finditer(text)]
    found += [next(part for part in match.groups() if part is not None) for match in _CSS_IMPORT.finditer(text)]
    return [url for url in found if _outside(url)]


class _Page(HTMLParser):
    """The href and src values of one page, in order, its ids, and the outside requests it makes."""

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.links, self.ids, self.outside = [], set(), []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        values = dict((name, value) for name, value in attrs if value)
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)
            elif name in ("href", "src") and value:
                self.links.append(value)
        for name in ("src", "poster"):
            if name in values and _outside(values[name]):
                self.outside.append(values[name])
        if "srcset" in values:
            for candidate in values["srcset"].split(","):
                words = candidate.split()
                if words and _outside(words[0]):
                    self.outside.append(words[0])
        if tag == "link" and "href" in values and FETCHED_RELS & set(values.get("rel", "").lower().split()) \
                and _outside(values["href"]):
            self.outside.append(values["href"])
        if tag == "image":
            for attr in ("href", "xlink:href"):
                if attr in values and _outside(values[attr]):
                    self.outside.append(values[attr])
        if "style" in values:
            self.outside += css_outside(values["style"])
        self._in_style = tag == "style"

    def handle_endtag(self, tag):
        self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.outside += css_outside(data)


def _read(path):
    # type: (str) -> _Page
    page = _Page()
    with open(path, encoding="utf-8") as handle:
        page.feed(handle.read())
    page.close()
    return page


def _reached(root, page, path):
    # type: (str, str, str) -> object
    """The file, relative to root with / between parts, that a link's path reaches from page, or None.
    An empty path is the page itself; a path ending in / must name a folder that holds index.html."""
    if not path:
        return page
    rel = posixpath.normpath(posixpath.join("/" + posixpath.dirname(page), unquote(path))).lstrip("/")
    local = os.path.join(root, *rel.split("/")) if rel else root
    if not path.endswith("/") and os.path.isfile(local):
        return rel
    if os.path.isfile(os.path.join(local, "index.html")):
        return posixpath.join(rel, "index.html")
    return None


def check(root):
    # type: (str) -> tuple
    """(page count, link count, fault lines) of the built site under root."""
    pages = {}
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".html"):
                path = os.path.join(folder, name)
                pages[os.path.relpath(path, root).replace(os.sep, "/")] = _read(path)
    links, faults = 0, []
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".css"):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    rel = os.path.relpath(path, root).replace(os.sep, "/")
                    faults += ["%s: %s is an outside request" % (rel, url) for url in css_outside(handle.read())]
    for page in sorted(pages):
        faults += ["%s: %s is an outside request" % (page, url) for url in pages[page].outside]
        for link in pages[page].links:
            parts = urlsplit(link)
            if parts.scheme or parts.netloc:
                continue
            links += 1
            target = _reached(root, page, parts.path)
            anchor = unquote(parts.fragment)
            if target is None or (anchor and anchor not in getattr(pages.get(target), "ids", ())):
                faults.append("%s: %s is missing" % (page, link))
    return len(pages), links, faults


def main(argv):
    # type: (list) -> int
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: python3 check_links.py <built site folder>", file=sys.stderr)
        return 2
    count, links, faults = check(argv[1])
    if not count:
        print("%s holds no page" % argv[1])
        return 1
    for fault in faults:
        print(fault)
    if faults:
        return 1
    print("%d pages, %d links, all found" % (count, links))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
