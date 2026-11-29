(() => {
  const canvas = document.querySelector("#retirement-chart");
  if (!(canvas instanceof HTMLCanvasElement)) return;
  const data = JSON.parse(canvas.dataset.chart || "{}");
  const context = canvas.getContext("2d");
  if (!context || !data.ages?.length) return;
  const draw = () => {
    const bounds = canvas.getBoundingClientRect();
    const scale = window.devicePixelRatio || 1;
    canvas.width = bounds.width * scale;
    canvas.height = 280 * scale;
    context.setTransform(scale, 0, 0, scale, 0, 0);
    const width = bounds.width, height = 280;
    const pad = { left: 72, right: 18, top: 18, bottom: 34 };
    const values = [...data.p5, ...data.p50, ...data.p95];
    const min = Math.min(0, ...values), max = Math.max(...values, 1);
    const x = i => pad.left + i * (width - pad.left - pad.right) / Math.max(1, data.ages.length - 1);
    const y = value => pad.top + (max - value) * (height - pad.top - pad.bottom) / (max - min || 1);
    context.clearRect(0, 0, width, height);
    context.font = "11px system-ui";
    context.strokeStyle = "#d4cfc6";
    context.fillStyle = "#6b6760";
    for (let i = 0; i < 4; i++) {
      const value = min + (max - min) * i / 3, yy = y(value);
      context.beginPath(); context.moveTo(pad.left, yy); context.lineTo(width - pad.right, yy); context.stroke();
      context.textAlign = "right"; context.fillText(`$${Math.round(value).toLocaleString()}`, pad.left - 8, yy + 4);
    }
    [[data.p5, "#9aa6b2"], [data.p95, "#9aa6b2"], [data.p50, "#245e86"]].forEach(([series, color]) => {
      context.beginPath();
      series.forEach((value, i) => i ? context.lineTo(x(i), y(value)) : context.moveTo(x(i), y(value)));
      context.strokeStyle = color; context.lineWidth = color === "#245e86" ? 3 : 1.5; context.stroke();
    });
    context.textAlign = "center";
    context.fillText(data.ages[0], x(0), height - 10);
    context.fillText(data.ages[data.ages.length - 1], x(data.ages.length - 1), height - 10);
  };
  draw();
  window.addEventListener("resize", draw);
})();
