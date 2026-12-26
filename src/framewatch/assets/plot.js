// Data and event boundaries come from Python. Drawing never reclassifies samples.
class Plot {
  constructor(seek) {
    this.canvas = $("signal");
    this.input = $("scrub");
    this.input.max = analysis.duration_s;
    this.input.oninput = () => seek(Number(this.input.value));
    this.input.onkeydown = (e) => {
      if (["ArrowRight", "ArrowLeft"].includes(e.key)) {
        e.preventDefault();
        const step = (e.key === "ArrowRight" ? 1 : -1) / analysis.sample_rate_hz;
        seek(Number(this.input.value) + step);
      }
    };
    this.input.onpointermove = (e) => this.hover(e);
    this.input.onpointerleave = this.input.onpointerdown = () => {
      $("probe").hidden = true;
    };
    this.controls = document.querySelectorAll("[data-metric]");
    for (const b of this.controls) b.onclick = () => this.select(Number(b.dataset.metric));
    this.metric = 1;
    this.position = 0;
    this.observer = new ResizeObserver(() => this.paint());
    this.observer.observe(this.canvas);
    const count = analysis.samples.toLocaleString("ru-RU");
    $("samples").textContent = `Измерений: ${count} · до ${analysis.sample_rate_hz} Гц`;
  }

  select(metric) {
    this.metric = metric;
    for (const b of this.controls)
      b.setAttribute("aria-pressed", Number(b.dataset.metric) === metric);
    this.paint();
    this.update(this.position);
  }

  // Keep the latest observation at or before the cursor (variable frame rate).
  value(time) {
    let lo = 0,
      hi = points.length;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (points[mid][0] <= time + 0.0000005) lo = mid;
      else hi = mid;
    }
    const v = points[lo]?.[this.metric];
    if (v == null) return "—";
    return ["", number(v, 1), number(v, 2) + "%", number(v, 1) + "/255"][this.metric];
  }

  update(time) {
    this.position = time;
    this.input.value = time;
    this.input.setAttribute("aria-valuetext", stamp(time));
    $("elapsed").textContent = stamp(time);
    $("needle").style.left = `${(100 * time) / analysis.duration_s}%`;
    $("value").textContent = this.value(time);
  }

  hover(e) {
    if (e.pointerType !== "mouse" || e.buttons) return;
    const box = this.input.getBoundingClientRect();
    const x = Math.max(0, Math.min(box.width, e.clientX - box.left));
    const time = (x / box.width) * analysis.duration_s;
    const tip = $("probe");
    tip.hidden = false;
    tip.textContent = `${stamp(time)} · ${this.value(time)}`;
    tip.style.left = `${Math.max(0, Math.min(x + 8, box.width - tip.offsetWidth))}px`;
  }

  paint() {
    const w = this.canvas.clientWidth,
      h = this.canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    this.canvas.width = Math.ceil(w * dpr);
    this.canvas.height = Math.ceil(h * dpr);
    const ctx = this.canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    const total = analysis.duration_s;
    const x = (time) => (w * time) / total;
    const metric = this.metric;
    const cfg = analysis.settings;
    const limits = [[], [cfg.sharpness], [cfg.change], [cfg.bright, cfg.dark]][metric];
    const transform = (v) => (metric === 2 ? Math.log1p(v) : v);
    const maximum =
      metric === 3 ? 255 : Math.max(1, ...limits, ...points.map((p) => p[metric] ?? 0));
    const y = (v) => h - 9 - (transform(v) / transform(maximum)) * (h - 17);
    const ruler = $("ruler");
    ruler.replaceChildren();
    const divisions = w > 760 ? 8 : w > 410 || total < 3600 ? 4 : 2;
    for (let i = 0; i <= divisions; i++) {
      const ratio = i / divisions;
      const label = document.createElement("span");
      label.textContent = stamp(total * ratio, total < 10);
      label.style.left = `${100 * ratio}%`;
      label.style.transform = `translateX(-${i === 0 ? 0 : i === divisions ? 100 : 50}%)`;
      ruler.append(label);
      ctx.fillStyle = "#343a40";
      ctx.fillRect(w * ratio, 0, 1, h);
    }
    events.forEach((event, i) => {
      const left = x(event.start_s),
        width = Math.max(1, x(event.end_s) - left);
      const color = colors[event.kind];
      ctx.fillStyle = color + (i === current ? "34" : "15");
      ctx.fillRect(left, 0, width, h);
      ctx.fillStyle = color;
      ctx.fillRect(left, h - 5, width, 4);
    });
    ctx.strokeStyle = "#a1a9b2";
    ctx.setLineDash([3, 4]);
    for (const v of limits) {
      ctx.beginPath();
      ctx.moveTo(0, y(v));
      ctx.lineTo(w, y(v));
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.lineWidth = 1.65;
    ctx.strokeStyle = "#64e8c6";
    ctx.beginPath();
    let previous = null;
    for (const p of points) {
      if (p[metric] == null) continue;
      const left = x(p[0]);
      if (previous == null) ctx.moveTo(left, y(p[metric]));
      else ctx.lineTo(left, y(previous));
      ctx.lineTo(left, y(p[metric]));
      previous = p[metric];
    }
    if (previous != null) ctx.lineTo(w, y(previous));
    ctx.stroke();
  }
}
