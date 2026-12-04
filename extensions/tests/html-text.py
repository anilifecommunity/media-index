"""Offline fixture host only; Android's production implementation uses Jsoup."""

import json
import re
import sys
from html.parser import HTMLParser


class TextParser(HTMLParser):
    def __init__(self, paragraphs):
        super().__init__(convert_charrefs=True)
        self.paragraphs = paragraphs
        self.hidden = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = tag
        if not self.hidden and tag == "br":
            self.parts.append("\n" if self.paragraphs else " ")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
        elif tag in {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li", "div", "section", "article", "pre"}:
            self.parts.append("\n\n" if self.paragraphs else " ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
parser = TextParser(request["paragraphs"])
parser.feed(request["html"])
parser.close()
text = "".join(parser.parts)
if request["paragraphs"]:
    text = "\n".join(re.sub(r"[\t\v\f\r ]+", " ", line).strip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
else:
    text = re.sub(r"\s+", " ", text).strip()
sys.stdout.buffer.write(text.encode("utf-8"))
