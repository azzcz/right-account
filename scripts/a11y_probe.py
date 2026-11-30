"""Demo-readiness + a11y probe for Right Account (demo-a11y-advisor).
Usage: python scripts/a11y_probe.py <app_url> <outdir>
Needs: playwright, system Chrome at /usr/bin/google-chrome, and axe-core: (mkdir -p /tmp/da && cd /tmp/da && npm i axe-core@4).
Writes screenshots + probe_report.json (axe violations, contrast, fold positions, keyboard tab sequence)."""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
AXE = Path("/tmp/da/node_modules/axe-core/axe.min.js").read_text()
report = {}


def wait_ready(page, extra=1.0):
    page.wait_for_selector("[data-testid='stApp']", timeout=30000)
    for _ in range(60):
        if page.locator("[data-testid='stStatusWidget']").count() == 0:
            break
        time.sleep(0.25)
    time.sleep(extra)


def axe(page, name):
    page.add_script_tag(content=AXE)
    res = page.evaluate("""async () => { const r = await axe.run(document,
        {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}});
        return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, n: v.nodes.length,
          nodes: v.nodes.slice(0,6).map(n => ({t: n.target.join(' '), s: n.failureSummary.slice(0,300), h: n.html.slice(0,160)}))})); }""")
    report[f"axe_{name}"] = res
    return res


def headline_box(page):
    loc = page.locator("[data-testid='cc-ov-comm']")
    if loc.count() == 0:
        return None
    b = loc.first.bounding_box()
    ba = page.locator("[data-testid='cc-before-after']")
    bb = ba.first.bounding_box() if ba.count() else None
    fs = loc.first.evaluate("e => getComputedStyle(e).fontSize")
    return {"headline": b, "before_after": bb, "headline_font": fs, "text": loc.first.inner_text()}


CONTRAST_JS = """() => {
 function lum(c){const m=c.match(/[\\d.]+/g).map(Number);const a=m.slice(0,3).map(v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)});return 0.2126*a[0]+0.7152*a[1]+0.0722*a[2];}
 function bg(e){while(e){const c=getComputedStyle(e).backgroundColor; if(c && !c.includes('rgba(0, 0, 0, 0)') && c!=='transparent') return c; e=e.parentElement;} return 'rgb(255,255,255)';}
 const sels=['.cc-brand','.cc-tag','.cc-headline','.cc-break','.cc-meta','.cc-ba','.cc-ba .big','.cc-ba .old','.cc-note','.cc-footer',
   '[data-testid=stCaptionContainer]','[data-testid=stMarkdownContainer] p','button[kind=primary] p','button[kind=secondary] p',
   '[data-testid=stTab] p','[data-testid=stMetricLabel] p','[data-testid=stMetricValue]','[data-testid=stWidgetLabel] p',
   '[data-testid=stFileUploaderDropzoneInstructions] div','[data-testid=stAlertContentInfo] p','[data-testid=stAlertContentWarning] p'];
 const out=[]; for(const s of sels){const e=document.querySelector(s); if(!e) continue; const cs=getComputedStyle(e);
   const f=cs.color, b=bg(e); const L1=lum(f), L2=lum(b); const r=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   out.push({sel:s, fg:f, bg:b, ratio: Math.round(r*100)/100, size: cs.fontSize, weight: cs.fontWeight});}
 return out; }"""


with sync_playwright() as p:
    br = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for (w, h) in [(1280, 720), (1920, 1080)]:
        tag = f"{w}x{h}"
        ctx = br.new_context(viewport={"width": w, "height": h})
        page = ctx.new_page()
        t0 = time.time()
        page.goto(URL)
        wait_ready(page)
        report[f"load_{tag}_s"] = round(time.time() - t0, 2)
        page.screenshot(path=str(OUT / f"da_{tag}_01_landing.png"))
        if w == 1280:
            axe(page, "landing")
            report["contrast_landing"] = page.evaluate(CONTRAST_JS)
        # find the demo button
        btn = page.get_by_role("button", name="run the full demo", exact=False)
        if btn.count() == 0:
            btn = page.locator("button", has_text="demonstração completa")
        t1 = time.time()
        btn.first.click()
        page.wait_for_selector("[data-testid='cc-ov-comm']", timeout=30000)
        wait_ready(page, 1.5)
        report[f"demo_click_to_headline_{tag}_s"] = round(time.time() - t1, 2)
        report[f"fold_{tag}"] = headline_box(page)
        page.screenshot(path=str(OUT / f"da_{tag}_02_after_demo.png"))
        if w == 1280:
            axe(page, "results")
            report["contrast_results"] = page.evaluate(CONTRAST_JS)
            for name, label in [("commissions", "Commissions"), ("crosssell", "Cross-sell"), ("retention", "Retention")]:
                page.locator(".st-key-nav label", has_text=label).first.click()
                wait_ready(page, 1.2)
                axe(page, name)
                page.screenshot(path=str(OUT / f"da_{tag}_02_{name}.png"))
            page.get_by_role("button", name="Connections").first.click()
            wait_ready(page, 1.2)
            axe(page, "connections")
            page.locator(".st-key-nav label", has_text="Overview").first.click()
            wait_ready(page, 1.0)
        # EN
        en = page.get_by_text("EN", exact=True)
        if en.count():
            en.first.click()
            wait_ready(page, 1.2)
            page.screenshot(path=str(OUT / f"da_{tag}_03_after_demo_EN.png"))
            report[f"fold_{tag}_EN"] = headline_box(page)
        ctx.close()

    # guide step 2
    ctx = br.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    page.goto(URL)
    wait_ready(page)
    page.get_by_role("button", name="Use demo connections").first.click()
    wait_ready(page, 1.0)
    axe(page, "guide_step2")
    page.screenshot(path=str(OUT / "da_1280x720_guide_step2.png"))
    ctx.close()

    # ?demo=1 deep link at projector res
    ctx = br.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    t0 = time.time()
    page.goto(URL + "/?demo=1")
    page.wait_for_selector("[data-testid='cc-ov-comm']", timeout=30000)
    wait_ready(page, 1.0)
    report["deeplink_demo_s"] = round(time.time() - t0, 2)
    page.screenshot(path=str(OUT / "da_1280x720_04_deeplink.png"))
    # tall capture of the result for reference
    page.set_viewport_size({"width": 1280, "height": 3600})
    time.sleep(1.2)
    page.screenshot(path=str(OUT / "da_1280_tall_results.png"))
    ctx.close()

    # projector simulation: 1280x720 at 125% zoom (device scale) -> effective 1024x576 CSS px
    ctx = br.new_context(viewport={"width": 1024, "height": 576}, device_scale_factor=1.25)
    page = ctx.new_page()
    page.goto(URL + "/?demo=1")
    page.wait_for_selector("[data-testid='cc-ov-comm']", timeout=30000)
    wait_ready(page, 1.0)
    report["fold_zoom125"] = headline_box(page)
    page.screenshot(path=str(OUT / "da_zoom125_after_demo.png"))
    ctx.close()

    # keyboard-only: from a fresh load, Tab until the demo button has focus, then Enter
    ctx = br.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    page.goto(URL)
    wait_ready(page)
    seq = []
    reached = None
    for i in range(40):
        page.keyboard.press("Tab")
        time.sleep(0.12)
        info = page.evaluate("""() => { const e = document.activeElement; if (!e) return null;
            const cs = getComputedStyle(e); const r = e.getBoundingClientRect();
            return {tag: e.tagName, role: e.getAttribute('role'), name: (e.getAttribute('aria-label') || e.innerText || e.value || '').slice(0,60),
                    outline: cs.outlineStyle + ' ' + cs.outlineWidth + ' ' + cs.outlineColor, shadow: cs.boxShadow.slice(0,80),
                    visible: r.width > 0 && r.height > 0, inIframe: false}; }""")
        seq.append(info)
        if info and "full demo" in (info.get("name") or "").lower():
            reached = i + 1
            page.screenshot(path=str(OUT / "da_kbd_focus_demo.png"))
            break
    report["kbd_tabs_to_demo"] = reached
    report["kbd_sequence"] = seq
    if reached:
        page.keyboard.press("Enter")
        try:
            page.wait_for_selector("[data-testid='cc-ov-comm']", timeout=20000)
            wait_ready(page, 1.2)
            report["kbd_enter_runs_demo"] = True
            # continue tabbing through results: count stops until the first insurer tab / email
            seq2 = []
            for i in range(60):
                page.keyboard.press("Tab")
                time.sleep(0.08)
                info = page.evaluate("""() => { const e = document.activeElement; const cs = getComputedStyle(e);
                    return {tag: e.tagName, role: e.getAttribute('role'), name: (e.getAttribute('aria-label') || e.innerText || '').slice(0,50),
                    outline: cs.outlineStyle + ' ' + cs.outlineWidth, shadow: cs.boxShadow.slice(0,60)}; }""")
                seq2.append(info)
            report["kbd_results_sequence"] = seq2
            page.screenshot(path=str(OUT / "da_kbd_results_focus.png"))
        except Exception as e:
            report["kbd_enter_runs_demo"] = f"FAILED {e}"
    ctx.close()
    br.close()

(OUT / "probe_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
print(json.dumps({k: v for k, v in report.items() if not k.startswith(("axe_", "kbd_seq", "kbd_results", "contrast"))}, indent=1, ensure_ascii=False))
for k in [k for k in report if k.startswith("axe_")]:
    print(k, [(v["id"], v["impact"], v["n"]) for v in report[k]])
