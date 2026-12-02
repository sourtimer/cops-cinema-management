(() => {
  "use strict";

  // Mobile navigation
  const toggle = document.querySelector("[data-nav-toggle]");
  const nav = document.querySelector("[data-nav]");
  if (toggle && nav) {
    toggle.addEventListener("click", () => nav.classList.toggle("open"));
  }

  // Seat picker -----------------------------------------------------------
  const seatForm = document.querySelector("[data-seat-form]");
  if (seatForm) {
    const max = parseInt(seatForm.dataset.maxSeats || "8", 10);
    const boxes = Array.from(seatForm.querySelectorAll('input[name="seat_ids"]'));
    const countEl = document.querySelector("[data-seat-count]");
    const totalEl = document.querySelector("[data-seat-total]");
    const submit = seatForm.querySelector('button[type="submit"]');
    const price = parseFloat(seatForm.dataset.price || "0");

    const refresh = () => {
      const checked = boxes.filter((b) => b.checked);
      boxes.forEach((box) => {
        const label = box.closest(".seat");
        if (label) label.classList.toggle("selected", box.checked);
        if (!box.checked && !box.disabled) box.disabled = false;
      });
      if (checked.length >= max) {
        boxes.forEach((box) => {
          if (!box.checked) box.disabled = true;
        });
      }
      if (countEl) countEl.textContent = String(checked.length);
      if (totalEl) totalEl.textContent = (checked.length * price).toFixed(2);
      if (submit) submit.disabled = checked.length === 0;
    };

    boxes.forEach((box) => box.addEventListener("change", refresh));
    refresh();
  }

  // Confirmation prompts
  document.querySelectorAll("[data-confirm]").forEach((el) => {
    el.addEventListener("click", (event) => {
      if (!window.confirm(el.dataset.confirm)) event.preventDefault();
    });
  });

  // Minimal canvas line chart --------------------------------------------
  function drawLineChart(canvas, series) {
    if (!canvas || !series || !series.length) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(rect.width, 280);
    const height = Math.max(rect.height, 180);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);

    const pad = { top: 18, right: 14, bottom: 34, left: 54 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const maxValue = Math.max(...series.map((d) => d.revenue), 1);
    const step = Math.pow(10, Math.floor(Math.log10(maxValue)));
    const top = Math.ceil(maxValue / step) * step || 1;

    ctx.strokeStyle = "rgba(142,153,173,.16)";
    ctx.fillStyle = "#8e99ad";
    ctx.font = "10px Segoe UI, sans-serif";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i += 1) {
      const y = pad.top + (plotH * i) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(width - pad.right, y);
      ctx.stroke();
      const value = top - (top * i) / 4;
      ctx.textAlign = "right";
      ctx.fillText(value >= 1000 ? `${Math.round(value / 1000)}k` : String(Math.round(value)), pad.left - 8, y + 3);
    }

    const points = series.map((d, i) => ({
      x: pad.left + (series.length === 1 ? plotW / 2 : (plotW * i) / (series.length - 1)),
      y: pad.top + plotH - (d.revenue / top) * plotH,
      data: d,
    }));

    const gradient = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    gradient.addColorStop(0, "rgba(242,184,75,.28)");
    gradient.addColorStop(1, "rgba(242,184,75,0)");
    ctx.beginPath();
    ctx.moveTo(points[0].x, pad.top + plotH);
    points.forEach((p) => ctx.lineTo(p.x, p.y));
    ctx.lineTo(points[points.length - 1].x, pad.top + plotH);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();

    ctx.beginPath();
    points.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
    ctx.strokeStyle = "#f2b84b";
    ctx.lineWidth = 2;
    ctx.stroke();

    const labelEvery = Math.ceil(series.length / 7);
    points.forEach((p, i) => {
      ctx.beginPath();
      ctx.arc(p.x, p.y, 2.5, 0, Math.PI * 2);
      ctx.fillStyle = "#f2b84b";
      ctx.fill();
      if (i % labelEvery === 0 || i === series.length - 1) {
        ctx.fillStyle = "#8e99ad";
        ctx.textAlign = "center";
        ctx.fillText(p.data.date.slice(5), p.x, height - 12);
      }
    });
  }

  const chartCanvas = document.getElementById("sales-chart");
  if (chartCanvas && window.__salesSeries) {
    const render = () => drawLineChart(chartCanvas, window.__salesSeries);
    render();
    let timer = null;
    window.addEventListener("resize", () => {
      clearTimeout(timer);
      timer = setTimeout(render, 120);
    });
  }
})();

