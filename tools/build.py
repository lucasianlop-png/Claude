#!/usr/bin/env python3
"""Builds the static site: wraps each page in src/pages with the shared
head, header and footer from src/partials and writes it to site/.

No dependencies (Python 3.8+). Run from the repo root:  python3 tools/build.py
The output in site/ is committed, so Cloudflare Pages needs no build command.

Each page starts with a meta block:
<!--
title: Page title
description: One sentence for search and social cards.
path: /newsletter/
nav: newsletter
-->

Links to other sites get target="_blank" automatically; links inside the site do not.

Template features (pages and partials):
  {{> name}}                 include src/partials/name.html
  {{v:NAME}}                 value from src/config.json; empty -> visible [NAME] placeholder
  {{#if flag}}A{{else}}B{{/if}}   flags: waitlist, on_sale, any config key that is non-empty,
                             or a name listed in the page's own "flags:" meta line
  "requires: FLAG" meta line  the page is only built while that flag is on
  {{editions}}               the list of past newsletter editions from src/editions.json
  {{editions:count}}         how many there are; {{editions:since}} month and year of the first one
"""
import json
import pathlib
import re
from html import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "site"
SITE_URL = "https://www.offthebinder.com"

META_RE = re.compile(r"^\s*<!--(.*?)-->", re.S)
IF_RE = re.compile(r"\{\{#if ([\w-]+)\}\}((?:(?!\{\{#if ).)*?)\{\{/if\}\}", re.S)
missing = set()


def load_config():
    cfg = json.loads((SRC / "config.json").read_text())
    cfg.pop("_help", None)
    flags = {k: bool(str(v).strip()) for k, v in cfg.items()}
    flags["waitlist"] = cfg.get("STATE") == "waitlist"
    flags["on_sale"] = cfg.get("STATE") == "on_sale"
    return cfg, flags


MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]
EDITIONS_SHOWN = 3  # the rest sit under "earlier editions", so the section fits one phone screen


def load_editions():
    items = json.loads((SRC / "editions.json").read_text())["editions"]
    return sorted(items, key=lambda e: e["date"], reverse=True)


def edition_item(e):
    year, month, day = (int(x) for x in e["date"].split("-"))
    title = escape(e["title"], quote=False)
    if e.get("url", "").strip():  # only posts with a public page get a link
        title = f'<a href="{escape(e["url"].strip())}">{title}</a>'
    return (f'      <li>\n'
            f'        <time datetime="{e["date"]}">{day} {MONTHS[month - 1][:3]} {year}</time>\n'
            f'        <div><h3>{title}</h3><p>{escape(e["summary"], quote=False)}</p></div>\n'
            f'      </li>')


def editions_html(items):
    """Real HTML in the page (not filled in by a script), so search engines read every title."""
    shown, earlier = items[:EDITIONS_SHOWN], items[EDITIONS_SHOWN:]
    out = ['<ul class="editions">', *map(edition_item, shown), '    </ul>']
    if earlier:
        label = "1 earlier edition" if len(earlier) == 1 else f"{len(earlier)} earlier editions"
        out += ['    <details class="editions-more">',
                f'      <summary>{label}</summary>',
                '      <ul class="editions">', *map(edition_item, earlier), '      </ul>',
                '    </details>']
    return "\n".join(out)


def render(text, cfg, flags):
    text = re.sub(r"\{\{>\s*([\w-]+)\s*\}\}",
                  lambda m: render((SRC / "partials" / f"{m.group(1)}.html").read_text().strip("\n"), cfg, flags),
                  text)

    if "{{editions" in text:
        items = load_editions()
        year, month, _ = (int(x) for x in items[-1]["date"].split("-"))
        text = (text.replace("{{editions}}", editions_html(items))
                .replace("{{editions:count}}", str(len(items)))
                .replace("{{editions:since}}", f"{MONTHS[month - 1]} {year}"))

    def cond(m):
        body = m.group(2)
        yes, _, no = body.partition("{{else}}")
        return yes if flags.get(m.group(1), False) else no

    prev = None
    while prev != text:  # resolve innermost blocks first, allows nesting
        prev = text
        text = IF_RE.sub(cond, text)

    def var(m):
        name = m.group(1)
        val = str(cfg.get(name, "")).strip()
        if not val:
            missing.add(name)
            return f'<mark class="ph">[{name}]</mark>'
        return val

    text = re.sub(r"\{\{v:([\w-]+)\}\}", var, text)
    return no_widows(text)


WIDOW_RE = re.compile(
    r"(?<=[^\s<>]) ([^\s<>]{1,14}(?:</(?:a|b|em|strong|span|i)>)*)(</(?:p|li|h1|h2|h3|figcaption|summary|dd)>)")


def no_widows(html):
    """Join the last two words of a paragraph, list item or heading so one word never sits alone."""
    return WIDOW_RE.sub(lambda m: "\u00a0" + m.group(1) + m.group(2), html)


EXT_LINK_RE = re.compile(r'<a\b([^>]*?href="https?://([^"/]+)[^"]*"[^>]*)>(.*?)</a>', re.S)
OWN_HOSTS = {"offthebinder.com", "www.offthebinder.com"}
NEW_TAB_NOTE = '<span class="sr-only"> (opens in a new tab)</span>'


def external_links(html):
    """Links that leave the site open in a new tab; links inside the site stay in the same tab."""
    def fix(m):
        attrs, host, inner = m.group(1), m.group(2).lower(), m.group(3)
        if host in OWN_HOSTS:
            return m.group(0)
        if "target=" not in attrs:
            attrs += ' target="_blank"'
        rel = re.search(r'rel="([^"]*)"', attrs)
        if rel:
            vals = rel.group(1).split()
            if "noopener" not in vals:
                vals.append("noopener")
            attrs = attrs.replace(rel.group(0), 'rel="' + " ".join(vals) + '"')
        else:
            attrs += ' rel="noopener"'
        if NEW_TAB_NOTE not in inner:
            inner += NEW_TAB_NOTE
        return "<a" + attrs + ">" + inner + "</a>"
    return EXT_LINK_RE.sub(fix, html)


def parse(text):
    m = META_RE.match(text)
    meta = {}
    if m:
        for line in m.group(1).strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[m.end():]
    return meta, text.strip("\n")


def main():
    cfg, flags = load_config()
    head = (SRC / "partials/head.html").read_text()
    header = (SRC / "partials/header.html").read_text()
    footer = (SRC / "partials/footer.html").read_text()
    urls = []
    for page in sorted((SRC / "pages").glob("*.html")):
        meta, body = parse(page.read_text())
        if meta.get("requires") and not flags.get(meta["requires"], False):
            print("skipped", page.name, "(" + meta["requires"] + " is off)")
            continue
        path = meta.get("path", "/")
        nav = meta.get("nav", "")
        h = header
        if nav:
            h = h.replace(f'data-nav="{nav}"', f'data-nav="{nav}" aria-current="page"')
        title = meta.get("title", "Off the Binder")
        full_title = title if title.startswith("Off the Binder") else f"{title} · Off the Binder"
        html = (
            head.replace("{{title}}", full_title)
            .replace("{{description}}", meta.get("description", ""))
            .replace("{{url}}", SITE_URL + path)
            .replace("{{robots}}", meta.get("robots", "index, follow"))
            + h + "\n<main id=\"main\">\n" + body + "\n</main>\n" + footer
        )
        page_flags = dict(flags)
        for name in meta.get("flags", "").split():
            page_flags[name] = True
        html = external_links(render(html, cfg, page_flags))
        if path == "/404":
            target = OUT / "404.html"
        else:
            target = OUT / path.strip("/") / "index.html"
            if not meta.get("robots", "").startswith("noindex"):
                urls.append(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html)
        print("built", target.relative_to(ROOT))

    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        sitemap.append(f"  <url><loc>{SITE_URL}{u}</loc></url>")
    sitemap.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(sitemap) + "\n")
    print("built site/sitemap.xml")
    if missing:
        print("\nPLACEHOLDERS SHOWING (fill in src/config.json before publishing):", ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
