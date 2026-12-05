"""Optional real-browser check of the explorer (not collected by pytest, not in CI).

    python -m pip install playwright && python -m playwright install chromium
    python tests/browser/check_explorer.py                    # explorer/dist over file://
    python tests/browser/check_explorer.py --url URL          # an index.html served elsewhere
    python tests/browser/check_explorer.py --engines chromium,firefox,webkit --shots DIR

Walks the reviewer flows and checks URL state, transcript cut-off, keyboard use,
content policy, requests outside the target and phone layout. Expected figures
come from results/summary.json. It starts no server of its own.
"""
import argparse
import json
import pathlib
import sys
import urllib.parse

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
DIST = ROOT / "explorer" / "dist"
SUMMARY = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--shots", help="directory for screenshots")
parser.add_argument("--engines", default="chromium")
parser.add_argument("--url", help="test this index.html address instead of the local file")
args = parser.parse_args()


TARGET = args.url or (DIST / "index.html").as_uri()
KIND = "url" if args.url else "file"
ORIGIN = urllib.parse.urljoin(TARGET, ".")


def pct(value):
    return f"{100 * value:.1f}%"


def not_exact(who, bucket):
    cell = SUMMARY["by_depth"]["llm" if who == "llm" else "baseline_rules"][bucket]
    return cell["n"] - round(cell["jga"] * cell["n"])


fails = []
def check(label, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  -> " + str(extra)))
    if not cond: fails.append(label)

CSP = "window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+e.blockedURI))"
with sync_playwright() as p:
    for engine in args.engines.split(","):
        b = getattr(p, engine).launch()
        for kind, base in ((KIND, TARGET),):
            tag = f"[{engine} {kind}] "
            ctx = b.new_context(viewport={"width": 1440, "height": 900}); ctx.add_init_script(CSP)
            page = ctx.new_page(); errors, reqs = [], []
            page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: reqs.append(r.url))
            page.goto(base)
            try:
                page.wait_for_selector("#headline-rules", timeout=15000)
            except Exception:
                print("LOAD PROBLEM", page.url, page.evaluate("[document.readyState, typeof window.EXPLORER_DATA, typeof window.ExplorerCore, document.getElementById('main').textContent.slice(0,200)]"), errors, reqs)
                raise
            page.wait_for_timeout(800)
            check(tag + "headline figures",
                  page.inner_text("#headline-rules") == pct(SUMMARY["approaches"]["baseline_rules"]["jga"])
                  and page.inner_text("#headline-llm") == pct(SUMMARY["approaches"]["llm"]["jga"]))
            stab = page.inner_text("#stability")
            check(tag + "stability figures", all(pct(r[k]) in stab for r in SUMMARY["repeat"].values()
                                                 for k in ("any_change_fraction", "jga_mean")), stab)
            counts = page.inner_text(".counts")
            check(tag + "three counts explained", all(w in counts for w in ("399", "200", "3,199", "separate model requests",
                                                                          "not statistically independent")), counts)
            why = page.inner_text(".split")
            check(tag + "history described without causal claim",
                  "treat history differently" in why and "because they carry" not in why)
            check(tag + "styles applied", page.evaluate("getComputedStyle(document.querySelector('.stability')).backgroundColor") != "rgba(0, 0, 0, 0)")
            # the bars grow in; poll with evaluate, since wait_for_function needs eval and the page policy forbids it
            for _ in range(50):
                grown = page.evaluate("document.querySelector('.meter-fill').getBoundingClientRect().width") > 20
                if grown:
                    break
                page.wait_for_timeout(100)
            check(tag + "bar widths via CSSOM", grown)
            page.wait_for_selector(".linechart svg")
            # claim -> transcript in one click
            page.click("#cta-first"); page.wait_for_selector("#slot-table")
            check(tag + "one click to a transcript", page.inner_text("#case-key") == "SNG01884.json#6" and "case=SNG01884.json~6" in page.url, page.url)
            check(tag + "highlight row", page.get_attribute("tr.is-hl", "data-slot") == "area")
            deep = page.url
            page.click("#prev-turn")
            check(tag + "walker previous", page.inner_text("#case-key") != "SNG01884.json#6")
            prev_key = page.inner_text("#case-key")
            page.go_back(); page.wait_for_timeout(250)
            check(tag + "back restores case", page.inner_text("#case-key") == "SNG01884.json#6", page.url)
            page.go_forward(); page.wait_for_timeout(250)
            check(tag + "forward restores case", page.inner_text("#case-key") == prev_key, page.url)
            page.go_back(); page.wait_for_timeout(200); page.go_back(); page.wait_for_timeout(250)
            check(tag + "back to finding", page.get_attribute("body", "data-current-view") == "finding", page.url)
            page.goto("about:blank"); page.goto(deep); page.wait_for_selector("#slot-table")
            page.reload(); page.wait_for_selector("#slot-table")
            check(tag + "reload restores", page.inner_text("#case-key") == "SNG01884.json#6" and page.url == deep, page.url)
            page.click("nav [data-view=compare]"); page.wait_for_selector("#toggle-present")
            page.focus("#toggle-present"); page.keyboard.press("Enter")
            check(tag + "present toggle in URL", "present=1" in page.url and page.get_attribute("#toggle-present", "aria-pressed") == "true", page.url)
            check(tag + "focus kept on toggle", page.evaluate("document.activeElement.id") == "toggle-present", page.evaluate("document.activeElement.id"))
            page.reload(); page.wait_for_selector("#toggle-present")
            check(tag + "toggle survives reload", page.get_attribute("#toggle-present", "aria-pressed") == "true")
            page.click("#errors .panel[data-kind=false_fill] .pair[data-row=type] a.bar-line:nth-child(2)"); page.wait_for_selector("#match-count")
            check(tag + "chart bar opens 96 type fills", page.inner_text("#match-count") == "96 matching turns" and "slot=type" in page.url and "err=false_fill" in page.url, (page.inner_text("#match-count"), page.url))
            check(tag + "case satisfies filter", page.inner_text("tr[data-slot=type] td.c-llm .chip-label") == "false fill")
            first = page.inner_text("#case-key"); page.click("#next-match")
            check(tag + "next match", page.inner_text("#case-key") != first and page.inner_text("#match-position").startswith("Match 2 of 96"), page.inner_text("#match-position"))
            page.keyboard.press("[")
            check(tag + "[ key previous match", page.inner_text("#case-key") == first)
            page.select_option("#filter-tag", "llm_parse_failure")
            page.click("#clear-filters")
            check(tag + "clear filters", page.inner_text("#match-count") == "399 matching turns", page.inner_text("#match-count"))
            page.fill("#search", ""); page.focus("#search"); page.keyboard.type("sunday", delay=15)
            check(tag + "search keeps focus", page.evaluate("document.activeElement.id") == "search" and page.input_value("#search") == "sunday")
            check(tag + "search in URL", "q=sunday" in page.url, page.url)
            before = page.inner_text("#case-key"); page.keyboard.press("ArrowLeft"); page.keyboard.press("["); page.keyboard.press("Backspace")
            check(tag + "arrows do not hijack typing", page.inner_text("#case-key") == before or page.evaluate("document.activeElement.id") == "search")
            page.goto("about:blank"); page.goto(base + "#view=evidence&case=SNG01884.json~0"); page.wait_for_selector("#slot-table")
            page.locator("#next-turn").focus(); page.keyboard.press("Enter")
            check(tag + "enter on walker keeps focus", page.evaluate("document.activeElement.id") == "next-turn", page.evaluate("document.activeElement.id"))
            k = page.inner_text("#case-key"); page.keyboard.press("ArrowRight")
            check(tag + "arrow walks turns", page.inner_text("#case-key") != k)
            page.goto("about:blank"); page.goto(base + "#view=evidence&case=SNG0775.json~0&panel=seeds"); page.wait_for_selector("#seeds-table")
            page.click("#cond-C")
            check(tag + "condition in URL", "cond=C" in page.url and page.locator("#seeds-table thead th").count() == 3, page.url)
            page.reload(); page.wait_for_selector("#seeds-table")
            check(tag + "condition survives reload", page.get_attribute("#cond-C", "aria-pressed") == "true")
            page.goto("about:blank"); page.goto(base + "#view=compare"); page.wait_for_selector(".linechart svg a.point")
            page.focus(".linechart svg a.point"); page.keyboard.press("Enter"); page.wait_for_timeout(300)
            check(tag + "depth point opens cases", "view=evidence" in page.url and "depth=" in page.url, page.url)
            for who, bucket, ident in (("llm", "user turn 1", "1"), ("llm", "user turns 2-3", "2-3"),
                                       ("llm", "user turns 4-5", "4-5"), ("llm", "user turns 6+", "6+"),
                                       ("rules", "user turn 1", "1")):
                page.goto("about:blank"); page.goto(base + "#view=finding")
                marker = f".linechart svg a.point[data-who='{who}'][data-depth='{ident}']"
                page.locator(marker).dispatch_event("click"); page.wait_for_selector("#match-count")
                want = not_exact(who, bucket)
                check(tag + f"{who} depth marker {ident} opens {want} turns",
                      page.inner_text("#match-count") == f"{want} matching turns"
                      and page.locator(f"#outcome-{who} .stamp-bad").count() == 1,
                      (page.inner_text("#match-count"), page.url))
            page.goto("about:blank"); page.goto(base + "#view=method"); page.wait_for_selector("#license-link")
            check(tag + "licence link", page.get_attribute("#license-link", "href") == "LICENSE.multiwoz.txt")
            page.goto("about:blank"); page.goto(base); page.wait_for_selector("#headline-rules")
            if engine != "webkit":
                page.keyboard.press("Tab")
                check(tag + "first tab is skip link", page.evaluate("document.activeElement.id") == "skip", page.evaluate("document.activeElement.outerHTML.slice(0,80)"))
                page.keyboard.press("Enter")
                check(tag + "skip link focuses heading", page.evaluate("document.activeElement.id") == "page-title")
            page.goto("about:blank"); page.goto(base + "#view=evidence&case=nope~1&tag=bogus&slot=%E0%A4%A"); page.wait_for_selector("#slot-table")
            check(tag + "bad URL falls back", page.inner_text("#match-count") == "399 matching turns")
            page.click("#copy-link"); page.wait_for_timeout(200)
            toast = page.inner_text("#toast")
            print("     toast:", repr(toast))
            csp = page.evaluate("window.__csp")
            outside = [u for u in reqs if not (u.startswith(ORIGIN) or u == "about:blank")]
            check(tag + "no console errors", not errors, errors[:4])
            check(tag + "no CSP violations", not csp, csp[:4])
            check(tag + "no external requests", not outside, outside[:4])
            ctx.close()
        b.close()

    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1440, "height": 900}); page = ctx.new_page()
    if args.url:  # clipboard permission can only be granted to a served origin
        parts = urllib.parse.urlsplit(TARGET)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=f"{parts.scheme}://{parts.netloc}")
    page.goto(TARGET + "#view=evidence&case=SNG0866.json~6&hl=bookpeople"); page.wait_for_selector("#slot-table")
    if args.url:
        page.click("#copy-link"); page.wait_for_timeout(200)
        clip = page.evaluate("navigator.clipboard.readText()")
        check("copy link writes the exact state", clip == page.url, (clip, page.url))
    # No later utterance anywhere in the open case, for every one of the turns, with and without a query
    leak = r"""(q) => { const D = window.EXPLORER_DATA, C = window.ExplorerCore, ix = C.buildIndex(D), bad = []; let checked = 0;
      for (const t of D.turns) {
        history.pushState(null, '', C.link({view: 'evidence', case: t.key, q: q, panel: t.repeat ? 'seeds' : 'turn'})); dispatchEvent(new PopStateEvent('popstate'));
        if (document.getElementById('case-key').textContent !== t.key) { bad.push('not shown ' + t.key); continue; }
        const all = ix.dialogueById.get(t.dialogue).utterances, norm = s => s.replace(/\s+/g, ' ').trim();
        const seen = all.slice(0, t.upto).map(u => norm(u.text)).join(' | ');
        const root = document.getElementById('case'), html = root.textContent;
        if (root.querySelectorAll('.msg').length !== t.upto) bad.push('count ' + t.key);
        for (const u of all.slice(t.upto)) { const s = norm(u.text); if (s.length > 20 && !seen.includes(s)) { checked++; if (html.includes(s)) bad.push('case ' + t.key); } }
        for (const li of document.querySelectorAll('#results a.result')) { const o = ix.byKey.get(li.dataset.key); if (o.dialogue === t.dialogue && o.turn_id > t.turn_id && !li.querySelector('.is-hidden')) bad.push('result ' + t.key + ' ' + o.key); }
      } return {bad: bad.slice(0, 8), n: bad.length, checked}; }"""
    for q in ("", "the"):
        r = page.evaluate(leak, q)
        check(f"no later utterance rendered, all turns, query={q!r} ({r['checked']} later utterances checked)", r["n"] == 0, r)
    # every state renders without throwing
    errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
    page.evaluate("""() => { const D = window.EXPLORER_DATA, C = window.ExplorerCore;
      const go = s => { history.pushState(null, '', C.link(s)); dispatchEvent(new PopStateEvent('popstate')); };
      for (const t of D.tags) go({view: 'evidence', tag: t.id});
      for (const s of D.slots) for (const e of C.ERRS) for (const w of ['llm','rules']) go({view: 'evidence', slot: s, err: e, who: w, hl: s});
      go({view: 'evidence', q: 'zzzz-no-match'}); go({view: 'finding'}); go({view: 'compare'}); go({view: 'method'}); go({view: 'evidence', q: 'zzzz-no-match'}); }""")
    check("every filter combination renders", not errs, errs[:3])
    check("empty result message", "No turn matches" in page.inner_text("#results"))
    ctx.close()
    # phone
    ctx = b.new_context(viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True); page = ctx.new_page()
    page.goto(TARGET + "#view=evidence&tag=llm_dropped_carry"); page.wait_for_selector("#slot-table")
    check("phone: filters collapsed", not page.is_visible("#results") and page.is_visible("#side-toggle"))
    page.click("#side-toggle")
    check("phone: filters open", page.is_visible("#results"))
    page.locator("#results a.result").nth(3).click(); page.wait_for_timeout(300)
    check("phone: choosing closes list and shows case", not page.is_visible("#results") and -5 <= page.evaluate("document.getElementById('case').getBoundingClientRect().top") < 200,
          page.evaluate("document.getElementById('case').getBoundingClientRect().top"))
    for h in ("#view=finding", "#view=compare", "#view=evidence&case=SNG01884.json~6", "#view=evidence&case=SNG0933.json~0&panel=seeds", "#view=method"):
        page.goto("about:blank"); page.goto(TARGET + h); page.wait_for_timeout(600)
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)"); page.wait_for_timeout(200)
        w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        check("phone 360, all disclosures open, no horizontal scroll " + h, w[0] <= 360, w)
    ctx.close()
    ctx = b.new_context(reduced_motion="reduce"); page = ctx.new_page(); page.goto(TARGET); page.wait_for_selector(".meter-fill")
    check("reduced motion: no bar animation", page.evaluate("getComputedStyle(document.querySelector('.meter-fill')).animationName") == "none")
    # tab through without a trap
    page.goto("about:blank"); page.goto(TARGET + "#view=evidence&case=SNG01884.json~6"); page.wait_for_selector("#slot-table")
    seen = []
    for _ in range(450):
        page.keyboard.press("Tab"); seen.append(page.evaluate("(document.activeElement.closest('footer') ? 'footer' : document.activeElement.id || document.activeElement.tagName)"))
        if seen[-1] == "footer": break
    check("keyboard reaches the footer from the evidence view", "footer" in seen, (len(seen), seen[-8:]))
    ctx.close(); b.close()
    if args.shots:
        out = pathlib.Path(args.shots); out.mkdir(parents=True, exist_ok=True)
        b = p.chromium.launch()
        for label, size in (("desk", (1440, 900)), ("mob", (390, 844))):
            ctx = b.new_context(viewport={"width": size[0], "height": size[1]}); page = ctx.new_page()
            for name, h in (("finding", "#view=finding"), ("compare", "#view=compare"),
                            ("evidence", "#view=evidence&case=SNG01884.json~6&hl=area"),
                            ("seeds", "#view=evidence&case=SNG0933.json~0&panel=seeds&hl=parking")):
                page.goto("about:blank"); page.goto(TARGET + h); page.wait_for_timeout(900)
                page.screenshot(path=str(out / f"{label}-{name}.png"))
            ctx.close()
        b.close()
print("FAILURES:", len(fails), fails)
sys.exit(1 if fails else 0)
