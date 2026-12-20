import type { Page } from "@playwright/test";

export interface LayoutReport {
  scrollWidth: number;
  innerWidth: number;
  overflowing: { sel: string; right: number; text: string }[];
  smallTargets: { sel: string; w: number; h: number; text: string }[];
}

/** Horizontal overflow and touch-target audit, run inside the page. */
export async function layoutAudit(page: Page, minTarget = 40): Promise<LayoutReport> {
  return page.evaluate((minT) => {
    const vw = window.innerWidth;
    const describe = (el: Element) => {
      const id = el.id ? `#${el.id}` : "";
      const cls = (el.getAttribute("class") || "").split(/\s+/).filter(Boolean).slice(0, 3).join(".");
      return `${el.tagName.toLowerCase()}${id}${cls ? "." + cls : ""}`;
    };
    const visible = (el: Element) => {
      const r = el.getBoundingClientRect();
      const st = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0;
    };
    // an element inside a horizontal scroll container (tables) may extend beyond the viewport
    const inScroller = (el: Element) => {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX;
        if ((ox === "auto" || ox === "scroll" || ox === "hidden") && p.getBoundingClientRect().right <= vw + 1) return true;
      }
      return false;
    };
    const overflowing: LayoutReport["overflowing"] = [];
    for (const el of Array.from(document.body.querySelectorAll("*"))) {
      if (!visible(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.right > vw + 1 && !inScroller(el)) {
        // report only the outermost offender
        const parent = el.parentElement;
        if (parent && parent.getBoundingClientRect().right > vw + 1 && !inScroller(parent)) continue;
        overflowing.push({ sel: describe(el), right: Math.round(r.right), text: (el.textContent || "").trim().slice(0, 50) });
      }
    }
    const smallTargets: LayoutReport["smallTargets"] = [];
    const interactive = document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, [role=button], [role=tab]');
    for (const el of Array.from(interactive)) {
      if (!visible(el)) continue;
      const r = el.getBoundingClientRect();
      // inline text links inside a sentence are exempt (WCAG 2.5.8 inline exception)
      const inlineLink = el.tagName === "A" && getComputedStyle(el).display === "inline";
      if (inlineLink) continue;
      if (r.width < minT || r.height < minT) {
        smallTargets.push({ sel: describe(el), w: Math.round(r.width), h: Math.round(r.height),
          text: ((el as HTMLElement).innerText || el.getAttribute("aria-label") || (el as HTMLInputElement).type || "").trim().slice(0, 40) });
      }
    }
    return { scrollWidth: document.documentElement.scrollWidth, innerWidth: vw, overflowing, smallTargets };
  }, minTarget);
}
