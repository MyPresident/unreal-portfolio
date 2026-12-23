// Canvas needs real colours, and light-dark() variables only resolve through a real property, so ask a hidden element.
const probe = document.createElement('span'); probe.hidden = true; document.body.append(probe);
export const colourOf = name => { probe.style.color = `var(${name})`; return getComputedStyle(probe).color; };
const listeners = new Set(), tell = () => { for (const f of listeners) f(); };
export const onTheme = f => listeners.add(f);
const watch = new MutationObserver(tell); watch.observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', tell);
