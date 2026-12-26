/* Crisp SVG & CSS chart renderers (zero external CDN dependency) */
const Charts = {
  donut(containerId, items, colors) {
    const entries = Object.entries(items || {});
    const total = entries.reduce((sum, [, v]) => sum + v, 0);
    if (!total) {
      return `<div class="empty-state" style="padding:24px;">No data yet</div>`;
    }
    const r = 56, cx = 74, cy = 74, circ = 2 * Math.PI * r;
    let offset = 0;
    const circles = entries.map(([label, val], idx) => {
      const frac = val / total;
      const dash = frac * circ;
      const color = colors[label] || colors[idx] || "#6366f1";
      const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${color}" stroke-width="20" stroke-dasharray="${dash} ${circ - dash}" stroke-dashoffset="${-offset}" />`;
      offset += dash;
      return seg;
    }).join("");

    const legend = entries.map(([label, val], idx) => {
      const pct = Math.round((val / total) * 100);
      const color = colors[label] || colors[idx] || "#6366f1";
      return `
        <div class="flex-between" style="font-size:12.5px;margin-bottom:7px;">
          <span style="display:flex;align-items:center;gap:8px;">
            <span style="width:10px;height:10px;border-radius:3px;background:${color};display:inline-block;"></span>
            <span>${label}</span>
          </span>
          <strong>${val} <span class="muted">(${pct}%)</span></strong>
        </div>`;
    }).join("");

    return `
      <div style="display:flex;align-items:center;gap:22px;flex-wrap:wrap;">
        <svg width="148" height="148" viewBox="0 0 148 148" style="transform:rotate(-90deg);flex-shrink:0;">
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--bg-subtle)" stroke-width="20" />
          ${circles}
          <text x="${cx}" y="${cy}" text-anchor="middle" dominant-baseline="central" transform="rotate(90 ${cx} ${cy})" fill="var(--text)" font-size="22" font-weight="800">${total}</text>
        </svg>
        <div style="flex:1;min-width:150px;">${legend}</div>
      </div>`;
  },

  bars(items, colorMap = {}, maxOverride = null) {
    const entries = Object.entries(items || {});
    if (!entries.length) return `<div class="empty-state" style="padding:20px;">No data yet</div>`;
    const max = maxOverride || Math.max(1, ...entries.map(([, v]) => v));
    return entries.map(([label, val], i) => {
      const pct = Math.max(val > 0 ? 4 : 0, Math.round((val / max) * 100));
      const color = colorMap[label] || ["#4f46e5", "#06b6d4", "#059669", "#d97706", "#ec4899"][i % 5];
      return `
        <div class="bar-row">
          <div class="bar-label"><span>${label}</span><span>${val}${maxOverride === 5 ? " / 5.0" : ""}</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${color};"></div></div>
        </div>`;
    }).join("");
  },
};
