const $ = (id) => document.getElementById(id);
const demo = document.documentElement.dataset.demo === "true";
const data = JSON.parse($("data").textContent);
const { analysis, points, colors, labels, details } = data;
const { events, settings } = analysis;
const verdictNames = { confirmed: "Сбой", dismissed: "В норме", pending: "Не проверено" };
let verdicts = events.map(() => null);
let current = -1;
let timeout;

const formatters = new Map();
function number(value, digits = 2) {
  if (!formatters.has(digits)) {
    formatters.set(digits, new Intl.NumberFormat("ru-RU", { maximumFractionDigits: digits }));
  }
  return formatters.get(digits).format(value);
}
const pad = (n) => String(n).padStart(2, "0");
function stamp(time, fractions = true) {
  const cs = Math.round(time * 100);
  const sec = Math.floor(cs / 100),
    min = Math.floor(sec / 60);
  const hours = min >= 60 ? `${pad(Math.floor(min / 60))}:` : "";
  return hours + `${pad(min % 60)}:${pad(sec % 60)}` + (fractions ? `.${pad(cs % 100)}` : "");
}

function notify(message) {
  clearTimeout(timeout);
  $("notice").textContent = message;
  $("notice").hidden = false;
  timeout = setTimeout(() => {
    $("notice").hidden = true;
  }, 5000);
}

function elem(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function rowFor(event, i) {
  const button = elem("button", null, "item");
  button.style.setProperty("--tone", colors[event.kind]);
  button.onclick = () => choose(i);
  if (demo) {
    const image = elem("img");
    image.alt = "";
    image.src = `${i + 1}-during.webp`;
    button.append(image);
  } else button.append(elem("span", pad(i + 1), "number"));
  const summary = elem("span", null, "summary");
  summary.append(
    elem("span", labels[event.kind], "name"),
    elem("span", `${stamp(event.start_s)} · ${number(event.duration_s)} с`, "timing"),
  );
  const mark = elem("span", null, "mark");
  mark.innerHTML = '<svg aria-hidden="true"><use href="#i-arrow"/></svg>';
  button.append(summary, mark, elem("span", null, "verdict-text"));
  return button;
}

const rows = events.map(rowFor);
const list = $("events");
for (const row of rows) list.append(row);
list.hidden = $("inspector").hidden = !events.length;
$("empty").hidden = Boolean(events.length);
const plot = new Plot((time) => player.seek(time));
const player = new Player(plot);

function describe(index) {
  const event = events[index],
    s = details[index].sample;
  document.documentElement.style.setProperty("--kind", colors[event.kind]);
  const explanation = $("evidence");
  const bold = (value) => elem("b", value);
  $("observed").textContent = stamp(s.time);
  $("reason").textContent = `Событие ${pad(index + 1)} · ${labels[event.kind]}`;
  if (event.kind === "freeze") {
    explanation.replaceChildren(
      "Изменилось ",
      bold(`${number(s.change, 4)}% пикселей`),
      ` при пороге ${number(settings.change, 6)}%. Средняя разница: ${number(s.motion, 3)} при пороге 0,65.`,
    );
    plot.select(2);
  } else if (event.kind === "blur") {
    explanation.replaceChildren(
      "Резкость ",
      bold(number(s.sharpness, 2)),
      ` ниже порога ${number(settings.sharpness, 6)}. ${details[index].before ? "Сравните контуры объектов на двух кадрах." : "Проверьте контуры объектов в начале записи."}`,
    );
    plot.select(1);
  } else {
    const dark = event.kind === "dark";
    explanation.replaceChildren(
      "Яркость ",
      bold(`${number(s.light, 1)} из 255`),
      `. Детектор отмечает кадры с яркостью ${dark ? `до ${settings.dark}` : `от ${settings.bright}`} включительно.`,
    );
    plot.select(3);
  }
}

function selectEvent(i) {
  if (i < 0 || i >= events.length) return;
  if (current !== -1) rows[current].removeAttribute("aria-current");
  current = i;
  const row = rows[i];
  row.setAttribute("aria-current", "true");
  const top = row.getBoundingClientRect().top - list.getBoundingClientRect().top;
  if (top < 0) list.scrollTop += top;
  else if (top + row.offsetHeight > list.clientHeight)
    list.scrollTop += top + row.offsetHeight - list.clientHeight;
  describe(i);
  showVerdict();
  player.controls();
  if (demo && location.protocol.startsWith("http")) {
    const target = `#event-${i + 1}`;
    if (location.hash !== target && (location.hash || i !== 0))
      history.replaceState(null, "", target);
  }
}

function choose(i) {
  if (i < 0 || i >= events.length) return;
  selectEvent(i);
  player.show();
}

// Track the interval under the playhead without interrupting playback. A loop
// keeps the inspected event selected even when its context touches a neighbour.
function follow(time) {
  let lo = 0,
    hi = events.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (events[mid].end_s <= time) lo = mid + 1;
    else hi = mid;
  }
  if (lo !== current && lo < events.length && events[lo].start_s <= time) selectEvent(lo);
}

function navigate() {
  const match = /^#event-(\d+)$/.exec(location.hash);
  const requested = match ? Number(match[1]) - 1 : 0;
  if (events.length) choose(requested >= 0 && requested < events.length ? requested : 0);
  else {
    plot.select(1);
    player.show();
  }
}

function showVerdict() {
  for (const code of ["confirmed", "dismissed"]) {
    const active = verdicts[current] === code;
    $(code).setAttribute("aria-pressed", active);
  }
}

function updateMark(i) {
  const state = verdicts[i] || "pending",
    event = events[i];
  const mark = rows[i].querySelector(".mark");
  mark.dataset.state = state;
  mark
    .querySelector("use")
    .setAttribute("href", { pending: "#i-arrow", confirmed: "#i-check", dismissed: "#i-x" }[state]);
  const title = `${labels[event.kind]} · ${stamp(event.start_s)} — ${stamp(event.end_s)} · ${verdictNames[state]}`;
  rows[i].title = title;
  rows[i].querySelector(".verdict-text").textContent = verdictNames[state];
}

function progress() {
  const confirmed = verdicts.filter((v) => v === "confirmed").length;
  const dismissed = verdicts.filter((v) => v === "dismissed").length;
  const done = confirmed + dismissed;
  $("progress").replaceChildren("Проверено ", elem("b", `${done} / ${events.length}`));
  $("bar").style.width = `${(100 * done) / Math.max(events.length, 1)}%`;
  $("totals").textContent =
    `Сбои: ${confirmed} · В норме: ${dismissed} · Осталось: ${events.length - done}`;
  showVerdict();
}

function decide(code) {
  if (current < 0) return;
  verdicts[current] = verdicts[current] === code ? null : code;
  updateMark(current);
  progress();
}

function download(file, content, mime) {
  const link = elem("a");
  const url = URL.createObjectURL(new Blob([content], { type: `${mime};charset=utf-8` }));
  link.href = url;
  link.download = `framewatch-${data.report_id.slice(0, 8)}.${file}`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function decisions() {
  return events.map((event, i) => ({ ...event, verdict: verdicts[i] }));
}

$("json").onclick = () => {
  const result = { format: data.format, report_id: data.report_id, events: decisions() };
  download("json", JSON.stringify(result, null, 2) + "\n", "application/json");
};
$("csv").onclick = () => {
  const columns = ["kind", "start_s", "end_s", "duration_s", "verdict"];
  const lines = decisions().map((e) => columns.map((key) => e[key] ?? "pending").join(","));
  download("csv", "\ufeff" + [columns.join(","), ...lines].join("\r\n") + "\r\n", "text/csv");
};

function validate(marks) {
  if (
    !marks ||
    marks.format !== data.format ||
    marks.report_id !== data.report_id ||
    Object.keys(marks).length !== 3 ||
    !Array.isArray(marks.events) ||
    marks.events.length !== events.length
  ) {
    throw new Error("Нужен JSON с отметками именно этого анализа.");
  }
  return marks.events.map((row, i) => {
    if (
      !row ||
      Object.keys(row).length !== 5 ||
      ![null, "confirmed", "dismissed"].includes(row.verdict) ||
      Object.keys(events[i]).some((key) => row[key] !== events[i][key])
    ) {
      throw new Error(`Неверные данные у события №${i + 1}. Предыдущие отметки сохранены.`);
    }
    return row.verdict;
  });
}

$("import").onclick = () => $("marks-file").click();
$("marks-file").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    if (file.size > 4096 + 256 * events.length)
      throw new Error("Файл слишком велик для этого отчёта.");
    const loaded = validate(JSON.parse(await file.text()));
    if (!$("exports").open) return;
    verdicts = loaded;
    rows.forEach((_, i) => updateMark(i));
    progress();
    $("exports").close();
    notify("Отметки загружены.");
  } catch (error) {
    $("bad-file").textContent =
      error instanceof SyntaxError ? "Не удалось прочитать JSON." : error.message;
    $("bad-file").hidden = false;
  }
};

function paper() {
  const output = $("paper");
  output.replaceChildren(
    elem("h2", "FrameWatch · Проверка видеозаписи"),
    elem(
      "p",
      `${$("specs").textContent} · ${stamp(analysis.duration_s)} · ${analysis.frames} кадров`,
    ),
    elem("p", $("totals").textContent),
  );
  if (events.length) {
    const table = elem("table");
    const line = table.createTHead().insertRow();
    for (const title of ["№", "Событие", "Начало", "Конец", "Длина", "Решение"])
      line.append(elem("th", title));
    const body = table.createTBody();
    events.forEach((event, i) => {
      const row = body.insertRow();
      for (const value of [
        i + 1,
        labels[event.kind],
        stamp(event.start_s),
        stamp(event.end_s),
        `${number(event.duration_s, 3)} с`,
        verdictNames[verdicts[i] || "pending"],
      ])
        row.insertCell().textContent = value;
    });
    output.append(table);
  } else output.append(elem("p", "Событий нет."));
  output.append(
    elem("p", $("thresholds").textContent),
    elem("p", `Код отчёта: ${data.report_id.slice(0, 16)}. Начало включено, конец исключён.`),
  );
}

window.addEventListener("beforeprint", paper);
$("print").onclick = () => {
  $("exports").close();
  window.print();
};
$("confirmed").onclick = () => decide("confirmed");
$("dismissed").onclick = () => decide("dismissed");
$("help").onclick = () => {
  player.video.pause();
  $("about").showModal();
};
$("report").onclick = () => {
  player.video.pause();
  $("bad-file").hidden = true;
  $("exports").showModal();
};
for (const b of document.querySelectorAll(".close")) b.onclick = () => b.closest("dialog").close();
window.addEventListener("keydown", (e) => {
  if (
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    e.defaultPrevented ||
    document.querySelector("dialog[open]")
  )
    return;
  if (e.target.matches("input, select") || (e.code === "Space" && e.target.matches("button,a")))
    return;
  const shortcuts = {
    Space: () => player.play(),
    KeyL: () => player.loop(),
    KeyC: () => player.toggle(),
    KeyF: () => player.fullscreen(),
    KeyJ: () => choose(current - 1),
    KeyK: () => choose(current + 1),
    Digit1: () => decide("confirmed"),
    Digit2: () => decide("dismissed"),
    ArrowLeft: () => player.seek(plot.position - 1 / analysis.sample_rate_hz),
    ArrowRight: () => player.seek(plot.position + 1 / analysis.sample_rate_hz),
  };
  if (!Object.hasOwn(shortcuts, e.code)) return;
  e.preventDefault();
  if (!e.repeat || e.code.startsWith("Arrow")) shortcuts[e.code]();
});

$("recording").textContent = demo ? "Кольцевая развязка" : "Проверка записи";
$("specs").textContent =
  `${analysis.width} × ${analysis.height}   ·   ${number(analysis.fps, 3)} кадр/с`;
$("length").textContent = ` / ${stamp(analysis.duration_s)}`;
$("thresholds").textContent =
  `Пороги: яркость ≤ ${settings.dark} или ≥ ${settings.bright}, резкость < ${number(settings.sharpness, 6)}, изменилось ≤ ${number(settings.change, 6)}% пикселей при средней разности ≤ 0,65. События от ${number(settings.min_duration, 6)} с.`;
$("description").textContent = demo
  ? "Учебная запись · Четыре сбоя добавлены для проверки детектора на Python."
  : `Время от начала записи · ${stamp(analysis.duration_s)} · ${points.length < analysis.samples ? "График сокращён с сохранением экстремумов" : "Измерения из отчёта Python"}`;
rows.forEach((_, i) => updateMark(i));
progress();
navigate();
if (demo) window.addEventListener("hashchange", navigate);
