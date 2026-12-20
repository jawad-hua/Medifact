/** Injected into every recorded page: a visible cursor, a click ripple and a highlight helper. */
export const CURSOR_SCRIPT = `
// tsx/esbuild "keepNames" wraps functions passed to page.evaluate in __name(); make it a no-op in the page.
window.__name = window.__name || ((f) => f);
(() => {
  if (window.__mfCursor) return;
  window.__mfCursor = true;
  const install = () => {
    if (!document.body || document.getElementById('__mf_cursor')) return;
    const style = document.createElement('style');
    style.textContent = \`
      #__mf_cursor{position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;pointer-events:none;
        transform:translate(-3px,-2px);transition:transform .02s linear;filter:drop-shadow(0 1px 2px rgba(0,0,0,.35))}
      .__mf_ripple{position:fixed;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:999px;z-index:2147483646;
        pointer-events:none;border:2px solid rgba(15,118,110,.85);background:rgba(15,118,110,.18);
        animation:__mfr .55s ease-out forwards}
      @keyframes __mfr{to{transform:scale(3.4);opacity:0}}
      .__mf_hl{outline:3px solid rgba(245,158,11,.95)!important;outline-offset:4px!important;border-radius:10px;
        box-shadow:0 0 0 9999px rgba(11,37,69,.10)!important;transition:outline-color .3s}
    \`;
    document.head.appendChild(style);
    const c = document.createElement('div');
    c.id = '__mf_cursor';
    c.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24"><path d="M4 2l15 11.2-6.6 1 3.9 7.6-3 1.5-3.9-7.7L4 20z" fill="#fff" stroke="#0B2545" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.body.appendChild(c);
    const pos = window.__mfPos || {x: window.innerWidth/2, y: window.innerHeight/2};
    c.style.left = pos.x + 'px'; c.style.top = pos.y + 'px';
    document.addEventListener('mousemove', (e) => {
      window.__mfPos = {x: e.clientX, y: e.clientY};
      c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
    }, true);
    document.addEventListener('mousedown', (e) => {
      const r = document.createElement('div');
      r.className = '__mf_ripple';
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
      document.body.appendChild(r);
      setTimeout(() => r.remove(), 700);
    }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install); else install();
  new MutationObserver(install).observe(document.documentElement, {childList: true, subtree: false});
})();
`;
