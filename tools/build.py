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
  {{editions}}               the list of newsletter editions that have a page (see below)
  {{editions:count}}         how many there are; {{editions:since}} month and year of the first one

Newsletter editions: each file in src/editions/ becomes a page at /newsletter/<slug>/, wrapped in
src/layouts/edition.html, and a row in the list on /newsletter/. To add one, copy the latest file,
change the meta block (title, title_html, summary, date, slug, seo_title, description, image,
image_alt, caption) and the body, put the picture in site/assets/img/editions/ as <image>-1600.webp,
<image>-1200.webp, <image>-800.webp and <image>-og.jpg (1200 x 630), then run the build. {{figure}} in the body places
the picture. Spec cards stay in the email only.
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
EDITIONS_CARDS = 6  # picture cards after the latest edition; older ones sit in a plain list under "earlier editions"
WORDS_PER_MINUTE = 200


def nice_date(iso, short=False):
    year, month, day = (int(x) for x in iso.split("-"))
    name = MONTHS[month - 1]
    return f"{day} {name[:3] if short else name} {year}"


def load_editions():
    """One file per edition in src/editions/, newest first."""
    items = []
    for f in (SRC / "editions").glob("*.html"):
        e, body = parse(f.read_text())
        e["body"] = body
        e["url"] = f"/newsletter/{e['slug']}/"
        words = len(re.sub(r"<[^>]+>|\{\{[^}]+\}\}", " ", body).split())
        e["minutes"] = str(max(1, round(words / WORDS_PER_MINUTE)))
        items.append(e)
    return sorted(items, key=lambda e: e["date"], reverse=True)


def edition_item(e):
    img = f'/assets/img/editions/{e["image"]}-800.webp'
    return (f'      <li>\n'
            f'        <div class="ed-thumb"><img src="{img}" width="1600" height="893" alt="" loading="lazy" decoding="async"></div>\n'
            f'        <time datetime="{e["date"]}">{nice_date(e["date"], short=True)}</time>\n'
            f'        <div><h3><a href="{e["url"]}">{escape(e["title"], quote=False)}</a></h3>'
            f'<p>{escape(e["summary"], quote=False)}</p></div>\n'
            f'      </li>')


def edition_card(e, lead=False, delay=""):
    """A picture card for the index. The picture is decorative here (the title is the link), so its alt is empty."""
    img = f'/assets/img/editions/{e["image"]}'
    if lead:
        srcset = f'{img}-800.webp 800w, {img}-1200.webp 1200w, {img}-1600.webp 1600w'
        sizes = "(max-width: 860px) 100vw, 660px"
    else:
        srcset = f'{img}-800.webp 800w, {img}-1200.webp 1200w'
        sizes = "(max-width: 560px) 76vw, (max-width: 860px) 46vw, 370px"
    cls = "ed-card ed-lead reveal" if lead else f"ed-card reveal{delay}"
    flag = '<span class="ed-flag">Latest</span>' if lead else ""
    go = f'\n        <p class="ed-go" aria-hidden="true">{"Read the edition" if lead else "Read"} <span>&rarr;</span></p>'
    return (f'    <article class="{cls}">\n'
            f'      <div class="ed-pic"><img src="{img}-800.webp" srcset="{srcset}" sizes="{sizes}" '
            f'width="1600" height="893" alt="" loading="lazy" decoding="async">{flag}</div>\n'
            f'      <div class="ed-body">\n'
            f'        <p class="ed-meta"><time datetime="{e["date"]}">{nice_date(e["date"], short=True)}</time>'
            f' · {e["minutes"]} min read</p>\n'
            f'        <h3><a href="{e["url"]}">{escape(e["title"], quote=False)}</a></h3>\n'
            f'        <p class="ed-sum">{escape(e["summary"], quote=False)}</p>{go}\n'
            f'      </div>\n'
            f'    </article>')


def editions_html(items):
    """Real HTML in the page (not filled in by a script), so search engines read every title.
    Newest first: one large card, up to EDITIONS_CARDS picture cards, and anything older as a plain list."""
    lead, cards, earlier = items[0], items[1:1 + EDITIONS_CARDS], items[1 + EDITIONS_CARDS:]
    delays = ["", " d1", " d2"]
    out = [edition_card(lead, lead=True)]
    if cards:
        out += ['    <div class="ed-grid swipe-m" data-swipe>',
                *(edition_card(e, delay=delays[i % 3]) for i, e in enumerate(cards)),
                '    </div>']
    if earlier:
        label = "1 earlier edition" if len(earlier) == 1 else f"{len(earlier)} earlier editions"
        out += ['    <details class="editions-more">',
                f'      <summary>{label}</summary>',
                '      <ul class="editions">', *map(edition_item, earlier), '      </ul>',
                '    </details>']
    return "\n".join(out).lstrip()


def edition_figure(e):
    img = f'/assets/img/editions/{e["image"]}'
    return (f'<figure class="edition-figure">\n'
            f'  <img src="{img}-800.webp" srcset="{img}-800.webp 800w, {img}-1200.webp 1200w, {img}-1600.webp 1600w" '
            f'sizes="(max-width: 760px) 100vw, 680px" width="1600" height="893" '
            f'alt="{escape(e["image_alt"])}" loading="lazy" decoding="async">\n'
            f'  <figcaption>{escape(e["caption"], quote=False)}</figcaption>\n'
            f'</figure>')


def edition_nav(newer, older):
    """Next (newer) and earlier (older) edition, so a reader can keep going."""
    cells = []
    if newer:
        cells.append(f'<a class="edition-nav-next" href="{newer["url"]}"><span>Next edition</span>'
                     f'<b>{escape(newer["title"], quote=False)}</b></a>')
    if older:
        cells.append(f'<a class="edition-nav-prev" href="{older["url"]}"><span>Earlier edition</span>'
                     f'<b>{escape(older["title"], quote=False)}</b></a>')
    return "\n      ".join(cells)


def edition_schema(e):
    """Article data for search engines, built from the same meta block as the page."""
    data = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": e["title"],
        "description": e["description"],
        "datePublished": e["date"],
        "image": f'{SITE_URL}/assets/img/editions/{e["image"]}-og.jpg',
        "mainEntityOfPage": SITE_URL + e["url"],
        "author": {"@type": "Person", "name": "Lucas", "url": SITE_URL + "/about/"},
        "publisher": {"@type": "Organization", "name": "Off the Binder", "url": SITE_URL + "/"},
    }
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False) + '</script>'


def edition_page(e, newer, older):
    """Returns (meta, body) for one edition, in the same shape as a file from src/pages/."""
    body = (SRC / "layouts" / "edition.html").read_text()
    values = {
        "title_html": e.get("title_html") or escape(e["title"], quote=False),
        "summary": escape(e["summary"], quote=False),
        "date": e["date"],
        "date_short": nice_date(e["date"], short=True),
        "minutes": e["minutes"],
        "nav": edition_nav(newer, older),
        "body": e["body"].replace("{{figure}}", edition_figure(e)),
    }
    for key, val in values.items():
        body = body.replace("{{e:" + key + "}}", val)
    seo = e.get("seo_title") or e["title"]
    meta = {
        "full_title": seo + " · Off the Binder" if len(seo) + 17 <= 62 else seo,
        "description": escape(e["description"]),
        "path": e["url"],
        "nav": "newsletter",
        "og_type": "article",
        "og_image": f'{SITE_URL}/assets/img/editions/{e["image"]}-og.jpg',
        "head_extra": "\n" + edition_schema(e),
    }
    return meta, body


def render(text, cfg, flags):
    text = re.sub(r"\{\{>\s*([\w-]+)\s*\}\}",
                  lambda m: render((SRC / "partials" / f"{m.group(1)}.html").read_text().strip("\n"), cfg, flags),
                  text)

    if "{{editions" in text:
        items = load_editions()
        text = (text.replace("{{editions}}", editions_html(items))
                .replace("{{editions:count}}", str(len(items)))
                .replace("{{editions:since}}", nice_date(items[-1]["date"]).split(" ", 1)[1]))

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
    sources = []
    for page in sorted((SRC / "pages").glob("*.html")):
        meta, body = parse(page.read_text())
        if meta.get("requires") and not flags.get(meta["requires"], False):
            print("skipped", page.name, "(" + meta["requires"] + " is off)")
            continue
        sources.append((meta, body))
    editions = load_editions()  # newest first
    for i, e in enumerate(editions):
        newer = editions[i - 1] if i > 0 else None
        older = editions[i + 1] if i + 1 < len(editions) else None
        sources.append(edition_page(e, newer, older))
    for meta, body in sources:
        path = meta.get("path", "/")
        nav = meta.get("nav", "")
        h = header
        if nav:
            h = h.replace(f'data-nav="{nav}"', f'data-nav="{nav}" aria-current="page"')
        title = meta.get("title", "Off the Binder")
        full_title = meta.get("full_title") or (
            title if title.startswith("Off the Binder") else f"{title} · Off the Binder")
        html = (
            head.replace("{{title}}", escape(full_title, quote=False) if meta.get("full_title") else full_title)
            .replace("{{description}}", meta.get("description", ""))
            .replace("{{url}}", SITE_URL + path)
            .replace("{{robots}}", meta.get("robots", "index, follow"))
            .replace("{{og_type}}", meta.get("og_type", "website"))
            .replace("{{og_image}}", meta.get("og_image", SITE_URL + "/assets/img/og-default.jpg"))
            .replace("{{head_extra}}", meta.get("head_extra", ""))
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
