/* Small Chart.js helpers. Chart data is passed via {{ data|json_script }} blocks. */
(function () {
  const palette = { green: '#2e7d32', red: '#c62828', blue: '#1565c0', amber: '#ef6c00', grey: '#78909c' };
  Chart.defaults.font.family = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  Chart.defaults.maintainAspectRatio = false;

  function data(id) {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }
  function line(canvasId, labels, datasets, yTitle) {
    const el = document.getElementById(canvasId);
    if (!el) return;
    new Chart(el, {
      type: 'line',
      data: { labels: labels, datasets: datasets.map(d => Object.assign({ tension: .25, pointRadius: 2, borderWidth: 2, fill: false }, d)) },
      options: { interaction: { mode: 'index', intersect: false },
                 scales: { y: { beginAtZero: true, title: { display: !!yTitle, text: yTitle || '' } }, x: { ticks: { maxTicksLimit: 10 } } } }
    });
  }
  function bar(canvasId, labels, values, label, color, horizontal) {
    const el = document.getElementById(canvasId);
    if (!el) return;
    new Chart(el, {
      type: 'bar',
      data: { labels: labels, datasets: [{ label: label, data: values, backgroundColor: color }] },
      options: { indexAxis: horizontal ? 'y' : 'x', plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true }, y: { beginAtZero: true } } }
    });
  }
  window.FW = { palette: palette, data: data, line: line, bar: bar };

  // Auto-compute leftover on the waste form
  const prepared = document.getElementById('id_prepared_qty');
  const consumed = document.getElementById('id_consumed_qty');
  const leftover = document.getElementById('id_leftover_qty');
  if (prepared && consumed && leftover) {
    const update = () => {
      const p = parseFloat(prepared.value), c = parseFloat(consumed.value);
      if (!isNaN(p) && !isNaN(c) && !leftover.dataset.touched) leftover.value = Math.max(p - c, 0).toFixed(2);
    };
    leftover.addEventListener('input', () => { leftover.dataset.touched = '1'; });
    prepared.addEventListener('input', update);
    consumed.addEventListener('input', update);
  }
  // Show weekday next to the date on the predict form
  const dateInput = document.getElementById('id_target_date');
  const dowEl = document.getElementById('dow-label');
  if (dateInput && dowEl) {
    const show = () => {
      if (!dateInput.value) return;
      const d = new Date(dateInput.value + 'T00:00:00');
      dowEl.textContent = d.toLocaleDateString(undefined, { weekday: 'long' });
    };
    dateInput.addEventListener('change', show); show();
  }
})();
