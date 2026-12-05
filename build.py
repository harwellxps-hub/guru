#!/usr/bin/env python3
"""Static reference pages for HarwellXPS Guru, generated from the Guru Airtable base.

The Softr app at www.harwellxps.guru stays the interactive site. These pages carry
the same published content as plain HTML so that crawlers which do not run
JavaScript can read it. Every page links back to the interactive view.

Usage
  AIRTABLE_TOKEN=...  python build.py --out site          # live build
  python build.py --from-dir fixtures --out site           # offline build from saved JSON
  python build.py --dump-dir fixtures --out site           # live build, also save the JSON

Standard library only. The token is read from the environment and never printed.
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

BASE_ID = "appRutUQBsYdyRx05"
TABLES = [
    "Elements", "Element Lines", "Line Doublets", "Line Overlaps", "Element Sections",
    "Chemical States", "BE Measurements", "References", "Figures",
    "KB Articles", "Article Sections",
]
SOFTR = "https://www.harwellxps.guru"
PORTAL = "https://www.harwellxps.uk"
ORG_ID = PORTAL + "/#organization"
ORG_SENTENCE = (
    "HarwellXPS is the EPSRC National Research Facility for X-ray photoelectron "
    "spectroscopy (XPS), giving UK academia and industry access to XPS and related "
    "surface-analysis techniques with expert support."
)
ALIGNED_MIN_N = 3  # same rule as the Softr element block


# ----------------------------------------------------------------- data access
def fetch_table(name, token):
    records, offset = [], None
    while True:
        query = {"pageSize": "100"}
        if offset:
            query["offset"] = offset
        url = "https://api.airtable.com/v0/%s/%s?%s" % (
            BASE_ID, urllib.parse.quote(name), urllib.parse.urlencode(query))
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        records += data.get("records", [])
        offset = data.get("offset")
        if not offset:
            return records
        time.sleep(0.25)  # Airtable allows 5 requests a second per base


def load_data(args):
    data = {}
    if args.from_dir:
        for name in TABLES:
            path = Path(args.from_dir) / (name + ".json")
            data[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        return data
    token = os.environ.get("AIRTABLE_TOKEN", "").strip()
    if not token:
        sys.exit("AIRTABLE_TOKEN is not set. Use --from-dir for an offline build.")
    for name in TABLES:
        data[name] = fetch_table(name, token)
        print("fetched %-18s %5d records" % (name, len(data[name])))
    if args.dump_dir:
        Path(args.dump_dir).mkdir(parents=True, exist_ok=True)
        for name, recs in data.items():
            (Path(args.dump_dir) / (name + ".json")).write_text(
                json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def f(rec, name, default=None):
    value = rec.get("fields", {}).get(name)
    if isinstance(value, dict) and ("error" in value or "specialValue" in value):
        return default  # Airtable formula or rollup error such as #ERROR! or NaN
    return default if value in (None, "", []) else value


def published(rec):
    return f(rec, "Publish Check") == "Published"


_LINK_INDEX = {}


def linked_to(records, link_field, rec_id):
    key = (id(records), link_field)
    if key not in _LINK_INDEX:
        index = {}
        for r in records:
            for target in (f(r, link_field) or []):
                index.setdefault(target, []).append(r)
        _LINK_INDEX[key] = index
    return _LINK_INDEX[key].get(rec_id, [])


def by_order(records):
    return sorted(records, key=lambda r: (f(r, "Order", 1e9), f(r, "Line", "") or ""))


# -------------------------------------------------------------------- helpers
def esc(text):
    return html.escape(str(text), quote=True)


def num(value, places=None):
    if value is None:
        return ""
    if places is not None:
        return "%.*f" % (places, value)
    return str(int(value)) if float(value).is_integer() else ("%g" % value)


def nice_date(iso):
    try:
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return "%d %s %d" % (d.day, d.strftime("%B"), d.year)
    except ValueError:
        return ""


def as_text(value):
    if isinstance(value, list):
        return ", ".join(sorted({str(v) for v in value if v}))
    return "" if value is None else str(value)


class Sanitiser(HTMLParser):
    """Allow-list HTML cleaner. Drops styles, scripts, images and unknown tags."""
    ALLOWED = {"p", "a", "sub", "sup", "strong", "em", "b", "i", "u", "ul", "ol", "li", "br",
               "h3", "h4", "h5", "table", "thead", "tbody", "tr", "th", "td",
               "blockquote", "code", "pre", "hr"}
    VOID = {"br", "hr"}
    SKIP = {"script", "style", "iframe", "object", "embed", "form", "noscript", "svg", "figure"}
    RENAME = {"h1": "h3", "h2": "h3", "h6": "h5"}

    def __init__(self, link_fn, allowed=None):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.link_fn = [], 0, link_fn
        self.allowed = allowed or self.ALLOWED

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        tag = self.RENAME.get(tag, tag)
        if self.skip or tag not in self.allowed:
            return
        if tag == "a":
            href = self.link_fn(dict(attrs).get("href") or "")
            self.out.append('<a href="%s">' % esc(href) if href else "<a>")
        elif tag in ("td", "th"):
            a = dict(attrs)
            span = "".join(' %s="%d"' % (k, int(a[k])) for k in ("colspan", "rowspan")
                           if str(a.get(k, "")).isdigit())
            self.out.append("<%s%s>" % (tag, span))
        else:
            self.out.append("<%s>" % tag)

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        tag = self.RENAME.get(tag, tag)
        if not self.skip and tag in self.allowed and tag not in self.VOID:
            self.out.append("</%s>" % tag)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(esc(data.replace("\xa0", " ")))


def clean_html(raw, link_fn, allowed=None):
    if not raw:
        return ""
    parser = Sanitiser(link_fn, allowed)
    parser.feed(str(raw))
    parser.close()
    text = "".join(parser.out)
    return re.sub(r"<p>\s*</p>", "", text).strip()


# ----------------------------------------------------------------------- site
CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#000;background:#fff}
a{color:#175FFF}a:hover{color:#000}
.top{background:#000;color:#fff;border-bottom:4px solid #23F9FF}
.top .in{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
.in{max-width:920px;margin:0 auto;padding:14px 20px}
.brand{color:#fff;text-decoration:none;font-weight:700;font-size:18px;letter-spacing:.2px}
.brand span{color:#23F9FF}.top nav a{color:#fff;margin-left:16px;font-size:14px}
main.in{padding-top:22px;padding-bottom:40px}
.crumb{font-size:14px;color:#444;margin:0 0 8px}
h1{font-size:32px;line-height:1.2;margin:0 0 4px}.kicker{margin:0 0 16px;color:#444}
h2{font-size:22px;margin:34px 0 10px;padding-bottom:6px;border-bottom:2px solid #23F9FF}
h3{font-size:17px;margin:22px 0 6px}
.cta{border:2px solid #175FFF;border-radius:10px;padding:14px 16px;margin:18px 0 8px;display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}
.cta p{margin:0;max-width:560px}
.btn{display:inline-block;background:#175FFF;color:#fff;text-decoration:none;font-weight:600;padding:10px 16px;border-radius:8px;white-space:nowrap}
.btn:hover{background:#000;color:#23F9FF}
table{border-collapse:collapse;width:100%;margin:10px 0 6px;font-size:15px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid #d9d9d9;vertical-align:top}
th{background:#f3f6ff;font-weight:600}.note{font-size:14px;color:#444}
ul.plain{list-style:none;padding:0;margin:6px 0}ul.plain li{padding:3px 0}
figure{margin:16px 0}figure img{max-width:100%;height:auto;border:1px solid #d9d9d9}
figcaption{font-size:14px;color:#444}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:6px 16px;list-style:none;padding:0}
footer{border-top:4px solid #000;background:#f3f6ff;font-size:14px}footer p{margin:6px 0}
"""


class Site:
    def __init__(self, data, args):
        self.d, self.args = data, args
        self.out = Path(args.out)
        self.site_url = args.site_url.rstrip("/")
        host = urllib.parse.urlparse(self.site_url).hostname or ""
        self.preview = args.noindex or host.endswith("github.io")
        self.now = dt.datetime.now(dt.timezone.utc)
        self.pages = []  # (path, lastmod)
        self.elements = sorted(
            [e for e in data["Elements"] if f(e, "Slug") and f(e, "Name")],
            key=lambda e: f(e, "Atomic Number", 999))
        self.articles = sorted(
            [a for a in data["KB Articles"] if f(a, "Slug") and f(a, "Title")],
            key=lambda a: f(a, "Title"))
        self.el_slugs = {f(e, "Slug") for e in self.elements}
        self.ar_slugs = {f(a, "Slug") for a in self.articles}
        self.refs_by_id = {r["id"]: r for r in data["References"]}
        self.images = {}

    # -- links
    def link_fn(self, depth):
        def fn(href):
            href = href.strip()
            m = re.match(r"^https?://(?:www\.)?harwellxps\.guru/xpskb/([a-z0-9-]+)/?(#.*)?$", href, re.I)
            if m:
                slug, frag = m.group(1).lower(), m.group(2) or ""
                if slug in self.el_slugs:
                    return "../" * depth + "xpskb/" + slug + "/" + frag
                if slug in self.ar_slugs:
                    return "../" * depth + "knowledge-base/" + slug + "/" + frag
                return href
            if re.match(r"^(https?://|mailto:|#)", href, re.I):
                return href
            return ""
        return fn

    # -- images
    def figure_html(self, fig, depth):
        atts = f(fig, "Image") or []
        if not atts or self.args.no_images:
            return ""
        att = atts[0]
        ext = os.path.splitext(att.get("filename", ""))[1].lower()
        if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
            ext = ".png"
        name = fig["id"] + ext
        if name not in self.images:
            target = self.out / "img" / name
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(att["url"], timeout=60) as resp:
                    target.write_bytes(resp.read())
                self.images[name] = True
            except Exception as exc:  # a missing picture must not stop the build
                print("  image skipped (%s): %s" % (fig["id"], exc.__class__.__name__))
                self.images[name] = False
        if not self.images[name]:
            return ""
        caption = f(fig, "Caption", "")
        alt = f(fig, "Alt Text") or caption or f(fig, "Name", "")
        return '<figure><img src="%simg/%s" alt="%s" loading="lazy">%s</figure>' % (
            "../" * depth, name, esc(alt),
            "<figcaption>%s</figcaption>" % esc(caption) if caption else "")

    # -- page shell
    def page(self, rel_path, depth, title, description, body, lastmod=None, jsonld=None, listed=True):
        """Write one page. depth < 0 means "use absolute links" (the 404 page, which is served
        at any depth). listed=False keeps the page out of the sitemap and marks it noindex."""
        url = self.site_url + "/" + rel_path.replace("index.html", "")
        root = "../" * depth if depth >= 0 else self.site_url + "/"
        ld = ('<script type="application/ld+json">%s</script>' % json.dumps(jsonld, ensure_ascii=False)
              ) if jsonld else ""
        doc = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="%(desc)s">
<link rel="canonical" href="%(url)s">%(robots)s
<meta property="og:title" content="%(title)s"><meta property="og:description" content="%(desc)s">
<meta property="og:url" content="%(url)s"><meta property="og:type" content="article">
<style>%(css)s</style>%(ld)s
</head><body>
<header class="top"><div class="in"><a class="brand" href="%(home)s">HarwellXPS <span>Guru</span></a>
<nav><a href="%(root)sxpskb/">Elements</a><a href="%(root)sknowledge-base/">Knowledge base</a><a href="%(softr)s/">Interactive site</a></nav></div></header>
<main class="in">
%(body)s
</main>
<footer><div class="in">
<p><strong>HarwellXPS Guru</strong>, plain reference pages. The interactive version is at <a href="%(softr)s/">www.harwellxps.guru</a>.</p>
<p>%(org)s <a href="%(portal)s/">www.harwellxps.uk</a></p>
<p>Page generated %(gen)s from the HarwellXPS reference database.</p>
</div></footer>
</body></html>
""" % {"title": esc(title), "desc": esc(description), "url": esc(url), "css": CSS, "ld": ld,
       "root": root, "home": root or "./", "softr": SOFTR,
       "robots": '\n<meta name="robots" content="noindex">' if (self.preview or not listed) else "", "portal": PORTAL, "org": esc(ORG_SENTENCE),
       "body": body, "gen": nice_date(self.now.isoformat())}
        target = self.out / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc, encoding="utf-8")
        if listed:
            self.pages.append((url, (lastmod or self.now.isoformat())[:10]))

    # -- element pages
    def line_text(self, row, with_scale=False):
        if f(row, "Row type") == "Statement":
            return esc(f(row, "Note") or f(row, "Source text") or f(row, "Line", ""))
        sign = "≈" if f(row, "Approximate") else "="
        text = "%s %s %s eV" % (esc(f(row, "Line", "")), sign, num(f(row, "Energy / eV")))
        if f(row, "Note"):
            text += " " + esc(f(row, "Note"))
        return text

    def state_headline(self, st):
        aligned_n = f(st, "Aligned N", 0) or 0
        n = f(st, "N", 0) or 0
        if aligned_n >= ALIGNED_MIN_N and f(st, "Aligned BE Display"):
            return esc(f(st, "Aligned BE Display")), "calibrated reports, common energy scale"
        label = "single report" if n == 1 else "all reports, mixed energy scales"
        return esc(f(st, "BE Display", "")), label

    def element_page(self, el):
        d, eid, depth = self.d, el["id"], 2
        name, sym, slug = f(el, "Name"), f(el, "Symbol", ""), f(el, "Slug")
        link = self.link_fn(depth)
        inline = lambda raw: clean_html(raw, link, {"sub", "sup"})
        lines = [r for r in by_order(linked_to(d["Element Lines"], "Element", eid)) if published(r)]
        core = [r for r in lines if f(r, "Kind") != "Auger"]
        auger = [r for r in lines if f(r, "Kind") == "Auger"]
        doublets = [r for r in by_order(linked_to(d["Line Doublets"], "Element", eid)) if published(r)]
        overlaps = [r for r in by_order(linked_to(d["Line Overlaps"], "Element", eid)) if published(r)]
        sections = [r for r in by_order(linked_to(d["Element Sections"], "Element", eid)) if published(r)]
        states = [s for s in linked_to(d["Chemical States"], "Element", eid) if f(s, "Show on website")]
        states.sort(key=lambda s: (f(s, "Core Level", ""), f(s, "Name", "")))
        figures = linked_to(d["Figures"], "Element", eid)
        refs = sorted(linked_to(d["References"], "Element", eid),
                      key=lambda r: (int(f(r, "Ref Number", "0")) if str(f(r, "Ref Number", "0")).isdigit() else 999))
        ref_nums = {str(f(r, "Ref Number")) for r in refs}

        def figs(section_name):
            return "".join(self.figure_html(g, depth) for g in figures
                           if (f(g, "Section", "") or "").lower() == section_name.lower())

        primary = next((r for r in core if f(r, "Primary line") and f(r, "Row type") != "Statement"), None)
        group = as_text(f(el, "Group"))
        b = ['<p class="crumb"><a href="../">XPS element library</a> / %s</p>' % esc(name)]
        b.append("<h1>%s (%s) XPS reference</h1>" % (esc(name), esc(sym)))
        b.append('<p class="kicker">Element %s%s</p>' % (
            num(f(el, "Atomic Number")), " · " + esc(group) if group else ""))
        b.append('<div class="cta"><p>This is the plain-text reference page for %s. The interactive '
                 'library has the same data with filtering, plots and per-measurement detail.</p>'
                 '<a class="btn" href="%s/xpskb?el=%s">Open %s in the interactive library</a></div>'
                 % (esc(name.lower()), SOFTR, esc(slug), esc(name)))
        if primary:
            b.append("<p>The primary XPS region for %s is %s, at %s %s eV binding energy.</p>" % (
                esc(name.lower()), esc(f(primary, "Line")),
                "approximately" if f(primary, "Approximate") else "", num(f(primary, "Energy / eV"))))

        if core or auger or doublets or overlaps:
            b.append('<h2 id="quick-reference">Quick reference</h2>')
        if core:
            b.append("<h3>Orbitals and energies (binding energy)</h3><ul class=\"plain\">%s</ul>%s" % (
                "".join("<li>%s</li>" % self.line_text(r) for r in core), figs("Orbitals and Energies")))
        if doublets:
            items = []
            for r in doublets:
                if f(r, "Row type") == "Statement":
                    items.append(esc(f(r, "Note") or f(r, "Source text") or ""))
                    continue
                sep = num(f(r, "Separation / eV"), 1)
                if f(r, "Separation max / eV") is not None:
                    sep += "–" + num(f(r, "Separation max / eV"), 1)
                ctx = " (%s)" % esc(f(r, "Context")) if f(r, "Context") else ""
                items.append("%s%s %s %s eV%s" % (
                    esc(f(r, "Line", "")), ctx, "≈" if f(r, "Approximate") else "=", sep,
                    " " + esc(f(r, "Note")) if f(r, "Note") else ""))
            b.append("<h3>Doublet separations</h3><ul class=\"plain\">%s</ul>%s" % (
                "".join("<li>%s</li>" % i for i in items), figs("Doublet Separations")))
        if auger:
            b.append("<h3>Auger energies (kinetic energy)</h3><ul class=\"plain\">%s</ul>%s" % (
                "".join("<li>%s</li>" % self.line_text(r) for r in auger), figs("Auger Energies")))
        if overlaps:
            groups = {}
            for r in overlaps:
                region = f(r, "Region") or (f(primary, "Line") if primary else "Main line")
                if f(r, "Row type") == "Statement":
                    text = esc(f(r, "Note") or f(r, "Source text") or "")
                else:
                    text = esc(f(r, "Overlapping line", ""))
                    if f(r, "Condition"):
                        text += " (%s)" % esc(f(r, "Condition"))
                groups.setdefault(region, []).append(text)
            b.append("<h3>Common overlaps</h3><ul class=\"plain\">%s</ul>%s" % (
                "".join("<li>%s region: %s</li>" % (esc(k), ", ".join(v)) for k, v in groups.items()),
                figs("Common Overlaps")))

        if states:
            b.append('<h2 id="chemical-states">Chemical states and binding energies</h2>')
            b.append('<p class="note">Headline values are means of calibrated reports on a common energy '
                     'scale. Where fewer than %d calibrated reports exist, the mean of all reports is shown '
                     'and labelled.</p>' % ALIGNED_MIN_N)
            rows = []
            for st in states:
                species = inline(f(st, "Species HTML")) or esc(
                    f(st, "Species") or str(f(st, "Name", "")).split(" — ")[-1])
                value, basis = self.state_headline(st)
                rows.append("<tr><td>%s</td><td>%s %s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    species, esc(sym), esc(f(st, "Core Level", "")), esc(f(st, "Oxidation State", "")),
                    value, num(f(st, "N", 0)), esc(basis)))
            b.append("<table><thead><tr><th>State</th><th>Line</th><th>Oxidation state</th>"
                     "<th>Binding energy</th><th>Reports</th><th>Basis</th></tr></thead><tbody>%s</tbody></table>"
                     % "".join(rows))
            meas_rows = []
            for st in states:
                species = inline(f(st, "Species HTML")) or esc(str(f(st, "Name", "")).split(" — ")[-1])
                for m in sorted(linked_to(d["BE Measurements"], "Chemical State", st["id"]),
                                key=lambda m: f(m, "BE Numeric / eV", 0)):
                    cal = f(m, "Charge Reference") or " ".join(
                        x for x in [f(m, "Calibration Line", ""),
                                    "(%s eV)" % num(f(m, "Calibration Value / eV"))
                                    if f(m, "Calibration Value / eV") is not None else ""] if x)
                    src = esc(f(m, "Source", ""))
                    refn = str(f(m, "Ref Number", ""))
                    if refn in ref_nums:
                        src += ' <a href="#ref-%s">[%s]</a>' % (esc(refn), esc(refn))
                    elif f(m, "Reference URL"):
                        src += ' <a href="%s">source</a>' % esc(f(m, "Reference URL"))
                    meas_rows.append("<tr><td>%s</td><td>%s eV</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                        species, esc(f(m, "Binding Energy / eV") or num(f(m, "BE Numeric / eV"))),
                        esc(cal), esc(f(m, "X-ray Source", "")), src.strip()))
            if meas_rows:
                b.append("<h3>Reported values behind these numbers</h3><table><thead><tr><th>State</th>"
                         "<th>Reported value</th><th>Energy-scale reference</th><th>X-ray source</th>"
                         "<th>Source</th></tr></thead><tbody>%s</tbody></table>" % "".join(meas_rows))

        for sec in sections:
            title = f(sec, "Title", "")
            body = clean_html(f(sec, "Body HTML"), link)
            pics = figs(f(sec, "Section type", "") or title)
            if body or pics:
                anchor = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
                b.append('<h2 id="%s">%s</h2>%s%s' % (esc(anchor), esc(title), body, pics))

        if refs:
            items = []
            for r in refs:
                n = esc(f(r, "Ref Number", ""))
                cite = esc(f(r, "Full Citation") or f(r, "Citation", ""))
                if f(r, "URL"):
                    cite += ' <a href="%s">Link</a>' % esc(f(r, "URL"))
                items.append('<li id="ref-%s" value="%s">%s</li>' % (n, n if n.isdigit() else "", cite))
            b.append('<h2 id="references">References</h2><ol>%s</ol>' % "".join(items))

        revised = f(el, "Last Modified")
        url = "%s/xpskb/%s/" % (self.site_url, slug)
        b.append('<h2 id="cite">About this page</h2><p>%sTo cite: HarwellXPS Guru, "%s (%s) XPS reference", '
                 '<a href="%s">%s</a>.</p>' % (
                     "Content last revised %s. " % nice_date(revised) if revised else "",
                     esc(name), esc(sym), esc(url), esc(url)))

        desc = "XPS reference data for %s (%s): binding energies, doublet separations, common overlaps, " \
               "Auger energies and analysis guidance from HarwellXPS, the UK national XPS facility." % (name, sym)
        ld = {"@context": "https://schema.org", "@type": "TechArticle",
              "headline": "%s (%s) XPS reference" % (name, sym), "description": desc,
              "about": {"@type": "Thing", "name": name}, "inLanguage": "en-GB",
              "mainEntityOfPage": url, "publisher": {"@id": ORG_ID},
              "isPartOf": {"@id": SOFTR + "/#website"}}
        if revised:
            ld["dateModified"] = str(revised)[:10]
        self.page("xpskb/%s/index.html" % slug, depth, "%s (%s) XPS Reference | HarwellXPS Guru" % (name, sym),
                  desc, "\n".join(b), revised, ld)
        return primary

    # -- articles
    def article_page(self, ar):
        d, aid, depth = self.d, ar["id"], 2
        title, slug = f(ar, "Title"), f(ar, "Slug")
        link = self.link_fn(depth)
        sections = [s for s in by_order(linked_to(d["Article Sections"], "Article", aid)) if published(s)]
        figures = linked_to(d["Figures"], "Article", aid)
        refs = linked_to(d["References"], "Article", aid)
        b = ['<p class="crumb"><a href="../">XPS knowledge base</a> / %s</p>' % esc(title),
             "<h1>%s</h1>" % esc(title),
             '<div class="cta"><p>This is the plain-text version of this article.</p>'
             '<a class="btn" href="%s/knowledge-base">Open the interactive knowledge base</a></div>' % SOFTR]
        used = set()
        for sec in sections:
            if f(sec, "Section type") == "References" and refs:
                continue
            body = clean_html(f(sec, "Body HTML"), link)
            pics = ""
            for g in figures:
                if sec["id"] in (f(g, "Article Sections") or []) and g["id"] not in used:
                    used.add(g["id"])
                    pics += self.figure_html(g, depth)
            anchor = f(sec, "Anchor") or re.sub(r"[^a-z0-9]+", "-", f(sec, "Title", "").lower()).strip("-")
            b.append('<h2 id="%s">%s</h2>%s%s' % (esc(anchor), esc(f(sec, "Title", "")), body, pics))
        if not sections and f(ar, "Content"):
            b.append(clean_html(f(ar, "Content"), link))
        if refs:
            b.append('<h2 id="references">References</h2><ol>%s</ol>' % "".join(
                "<li>%s%s</li>" % (esc(f(r, "Full Citation") or f(r, "Citation", "")),
                                    ' <a href="%s">Link</a>' % esc(f(r, "URL")) if f(r, "URL") else "")
                for r in sorted(refs, key=lambda r: str(f(r, "Ref Number", "")).zfill(4))))
        url = "%s/knowledge-base/%s/" % (self.site_url, slug)
        revised = f(ar, "Last Modified")
        b.append('<h2 id="cite">About this page</h2><p>%sTo cite: HarwellXPS Guru, "%s", <a href="%s">%s</a>.</p>'
                 % ("Content last revised %s. " % nice_date(revised) if revised else "", esc(title), esc(url), esc(url)))
        desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", f(ar, "Excerpt", "") or "")).strip()[:300] \
            or "%s: an article from the HarwellXPS Guru XPS knowledge base." % title
        ld = {"@context": "https://schema.org", "@type": "TechArticle", "headline": title,
              "inLanguage": "en-GB", "mainEntityOfPage": url, "publisher": {"@id": ORG_ID},
              "isPartOf": {"@id": SOFTR + "/#website"}}
        if revised:
            ld["dateModified"] = str(revised)[:10]
        self.page("knowledge-base/%s/index.html" % slug, depth, "%s | HarwellXPS Guru" % title, desc,
                  "\n".join(b), revised, ld)

    # -- 404 page and old addresses
    def not_found_page(self):
        """GitHub Pages serves 404.html for every unknown path. The old WordPress site kept
        elements and articles together under /xpskb/<slug>/, so an old article address moved
        to this host lands here: the script sends it to /knowledge-base/<slug>/. Anything
        else gets a plain page with the two indexes."""
        base = urllib.parse.urlparse(self.site_url).path.rstrip("/")
        script = (
            "<script>(function(){var A=%s,E=%s,b=%s,p=location.pathname.replace(/\\/+$/,'').split('/'),"
            "s=(p.pop()||'').toLowerCase();if(s==='index.html')s=(p.pop()||'').toLowerCase();"
            "var t=A.indexOf(s)>=0?'/knowledge-base/'+s+'/':E.indexOf(s)>=0?'/xpskb/'+s+'/':'';"
            "if(t&&location.pathname!==b+t)location.replace(b+t+location.hash);})();</script>"
            % (json.dumps(sorted(self.ar_slugs)), json.dumps(sorted(self.el_slugs)), json.dumps(base)))
        self.page("404.html", -1, "Page not found | HarwellXPS Guru",
                  "This address is not part of the HarwellXPS Guru reference pages.",
                  '<h1>Page not found</h1><p>This address is not part of the HarwellXPS Guru reference pages. '
                  'Old links to knowledge-base articles are redirected automatically; if you were not redirected, '
                  'the page may have been renamed.</p><ul class="plain"><li><a href="%s/xpskb/">XPS element '
                  'reference library</a></li><li><a href="%s/knowledge-base/">XPS knowledge base</a></li>'
                  '<li><a href="%s/">Interactive site: periodic table and search</a></li></ul>%s'
                  % (self.site_url, self.site_url, SOFTR, script), listed=False)

    # -- index pages and housekeeping
    def build(self):
        primaries = {e["id"]: self.element_page(e) for e in self.elements}
        for a in self.articles:
            self.article_page(a)
        items = "".join('<li><a href="%s/">%s %s</a>%s</li>' % (
            esc(f(e, "Slug")), esc(f(e, "Symbol", "")), esc(f(e, "Name")),
            " <span class=\"note\">%s</span>" % esc(f(primaries[e["id"]], "Line")) if primaries[e["id"]] else "")
            for e in self.elements)
        self.page("xpskb/index.html", 1, "XPS Element Reference Library | HarwellXPS Guru",
                  "XPS reference pages by element from HarwellXPS: binding energies by chemical state, "
                  "doublet separations, overlaps, Auger energies and analysis advice.",
                  '<h1>XPS element reference library</h1><p class="kicker">%d elements, in order of atomic number, '
                  'each with its primary XPS line.</p><div class="cta"><p>These are plain-text reference pages.</p>'
                  '<a class="btn" href="%s/xpskb">Open the interactive periodic table</a></div>'
                  '<ul class="grid">%s</ul>' % (len(self.elements), SOFTR, items))
        self.page("knowledge-base/index.html", 1, "XPS Knowledge Base | HarwellXPS Guru",
                  "Articles on XPS fundamentals, data acquisition, instrumentation and spectral interpretation "
                  "from the HarwellXPS team.",
                  '<h1>XPS knowledge base</h1><div class="cta"><p>These are plain-text versions of the articles.</p>'
                  '<a class="btn" href="%s/knowledge-base">Open the interactive knowledge base</a></div>'
                  '<ul class="plain">%s</ul>' % (SOFTR, "".join(
                      '<li><a href="%s/">%s</a></li>' % (esc(f(a, "Slug")), esc(f(a, "Title")))
                      for a in self.articles) or "<li>No articles in this build.</li>"))
        self.page("index.html", 0, "HarwellXPS Guru Reference Pages",
                  "Plain-text XPS reference pages from HarwellXPS Guru: element reference data and knowledge-base "
                  "articles from the UK national XPS facility.",
                  '<h1>HarwellXPS Guru reference pages</h1><p>%s</p><p>These pages hold the HarwellXPS Guru '
                  'reference content as plain text. For the periodic table, plots and search, use the '
                  '<a href="%s/">interactive site</a>.</p><ul class="plain"><li><a href="xpskb/">XPS '
                  'element reference library</a> (%d elements)</li><li><a href="knowledge-base/">XPS '
                  'knowledge base</a> (%d articles)</li></ul>' % (
                      esc(ORG_SENTENCE), SOFTR, len(self.elements), len(self.articles)))
        self.not_found_page()
        urls = "".join("<url><loc>%s</loc><lastmod>%s</lastmod></url>\n" % (esc(u), m) for u, m in sorted(self.pages))
        (self.out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + urls + "</urlset>\n", encoding="utf-8")
        (self.out / "robots.txt").write_text(
            ("User-agent: *\nDisallow: /\n" if self.preview else
             "User-agent: *\nDisallow:\n\nSitemap: %s/sitemap.xml\n" % self.site_url), encoding="utf-8")
        (self.out / ".nojekyll").write_text("", encoding="utf-8")
        host = urllib.parse.urlparse(self.site_url).hostname or ""
        if host and not host.endswith("github.io"):
            (self.out / "CNAME").write_text(host + "\n", encoding="utf-8")
        return len(self.elements), len(self.articles)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="site")
    ap.add_argument("--from-dir", help="read <Table>.json files instead of calling Airtable")
    ap.add_argument("--dump-dir", help="after a live fetch, save each table as JSON here")
    ap.add_argument("--site-url", default=os.environ.get("SITE_URL", "https://ref.harwellxps.guru"))
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--noindex", action="store_true",
                    help="mark every page noindex (automatic on a github.io preview address)")
    ap.add_argument("--min-elements", type=int, default=50,
                    help="fail the build if fewer element pages than this were produced")
    args = ap.parse_args()
    site = Site(load_data(args), args)
    n_el, n_ar = site.build()
    print("built %d element pages, %d article pages, %d URLs in sitemap" % (n_el, n_ar, len(site.pages)))
    if n_el < args.min_elements:
        sys.exit("Only %d element pages built (minimum %d). Refusing to publish a thin site."
                 % (n_el, args.min_elements))


if __name__ == "__main__":
    main()
