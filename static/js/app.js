/* RetailVision AI — app JS (sidebar toggle, chat, heatmap render helpers) */

(function () {
  // Sidebar toggle on mobile
  const toggle = document.getElementById('sidebarToggle');
  const sidebar = document.getElementById('sidebar');
  if (toggle && sidebar) {
    toggle.addEventListener('click', () => sidebar.classList.toggle('open'));
  }

  // Chart.js global defaults — dark theme
  if (window.Chart) {
    Chart.defaults.color = '#97a3bd';
    Chart.defaults.borderColor = 'rgba(255,255,255,0.06)';
    Chart.defaults.font.family = 'Inter, sans-serif';
    Chart.defaults.font.size = 11;
  }
})();

// Helper to expose gradient creator for charts
window.rvGradient = function (ctx, color1, color2) {
  const g = ctx.createLinearGradient(0, 0, 0, 280);
  g.addColorStop(0, color1);
  g.addColorStop(1, color2);
  return g;
};

// Heatmap color scale (blue -> cyan -> yellow -> red)
window.rvHeatColor = function (v) {
  v = Math.max(0, Math.min(1, v));
  // simple multi-stop
  const stops = [
    [0.00, [11, 14, 26]],     // bg
    [0.20, [30, 64, 120]],
    [0.45, [56, 189, 248]],
    [0.65, [34, 211, 238]],
    [0.85, [251, 191, 36]],
    [1.00, [248, 113, 113]],
  ];
  for (let i = 0; i < stops.length - 1; i++) {
    const [s1, c1] = stops[i];
    const [s2, c2] = stops[i + 1];
    if (v <= s2) {
      const t = (v - s1) / (s2 - s1);
      const r = Math.round(c1[0] + (c2[0] - c1[0]) * t);
      const g = Math.round(c1[1] + (c2[1] - c1[1]) * t);
      const b = Math.round(c1[2] + (c2[2] - c1[2]) * t);
      return `rgb(${r},${g},${b})`;
    }
  }
  return 'rgb(248,113,113)';
};
