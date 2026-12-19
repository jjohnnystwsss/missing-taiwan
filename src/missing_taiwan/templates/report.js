"use strict";
(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const { meta, economies, sources, series, effects } = data;
  const years = meta.years;
  const target = meta.target;
  const zh = Object.fromEntries(economies.map((e) => [e.iso3, e.zh]));
  const en = Object.fromEntries(economies.map((e) => [e.iso3, e.en]));
  const N = economies.length;
  const COLOR = { target: "#a01f63", other: "#3d7fc1", context: "#9aa3ad", ink: "#20262e", hairline: "#d9dee4", muted: "#56606c" };
  const $ = (id) => document.getElementById(id);

  /* ---------- 小工具：一律用 textContent，不組 HTML 字串 ---------- */
  const build = (create) => (tag, attributes = {}, ...children) => {
    const node = create(tag);
    for (const [name, value] of Object.entries(attributes)) {
      if (value === null || value === undefined || value === false) continue;
      if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else node.setAttribute(name, value === true ? "" : value);
    }
    for (const child of children.flat()) {
      if (child !== null && child !== undefined) node.append(child);
    }
    return node;
  };
  const h = build((tag) => document.createElement(tag));
  const s = build((tag) => document.createElementNS("http://www.w3.org/2000/svg", tag));
  const minus = (text) => text.replace("-", "−");
  const fixed = (value, digits = 3) => minus(value.toFixed(digits));
  const signed = (value, digits = 3) => {
    const text = value.toFixed(digits);
    return Number(text) === 0 ? text.replace("-", "") : minus((value > 0 ? "+" : "") + text);
  };
  const grouped = (value) => value.toLocaleString("en-US", { maximumFractionDigits: 2 });
  const spaced = (text) => (/[\x21-\x7e]$/.test(text) ? `${text} ` : text); // 英數字後面接中文時補空格
  const widthOf = (text) => sum([...text].map((c) => (c.charCodeAt(0) > 0x2e80 ? 12.5 : 7.4)));
  const sum = (list) => list.reduce((a, b) => a + b, 0);

  /* ---------- 狀態：全部寫進網址的 # ---------- */
  const findSeries = (source, weight) => series.find((x) => x.source === source && x.weight === weight);
  const growthSources = [...new Set(series.map((x) => x.source))];
  const coverageKeys = data.rates.filter((r) => r.eligible > 0).map((r) => `${r.source}.${r.metric}`);
  const rankMetrics = [...new Set(data.ranks.map((r) => r.metric))];
  const others = economies.filter((e) => e.iso3 !== target).map((e) => e.iso3);
  const defaultCompare = (data.influence.find((r) => r.analysis === "equal_growth" && r.source === meta.primary && r.iso3 !== target) || {}).iso3 || others[0];
  const defaults = {
    source: meta.primary, weight: "equal", a: String(meta.showcase[0]), b: String(meta.showcase[1]),
    active: "a", eco: defaultCompare, cov: "", cell: target,
    rank: rankMetrics[1] || rankMetrics[0] || "", ry: String(years[years.length - 1]),
  };
  const allowed = {
    source: growthSources, weight: ["equal", "population"], a: years.map(String), b: years.map(String),
    active: ["a", "b"], eco: others, cov: ["", ...coverageKeys], cell: economies.map((e) => e.iso3),
    rank: rankMetrics.length ? rankMetrics : [""], ry: years.map(String),
  };
  let state = { ...defaults };

  function readHash() {
    const given = new URLSearchParams(location.hash.slice(1));
    const next = { ...defaults };
    for (const key of Object.keys(defaults)) {
      const value = given.get(key);
      if (value !== null && allowed[key].includes(value)) next[key] = value;
    }
    if (!findSeries(next.source, next.weight)) next.weight = "equal";
    return next;
  }
  function writeHash() {
    const changed = Object.entries(state).filter(([key, value]) => value !== defaults[key]);
    const hash = changed.length ? "#" + new URLSearchParams(changed) : "";
    if (hash !== location.hash) history.replaceState(null, "", location.pathname + location.search + hash);
  }
  function update(change) {
    state = { ...state, ...change };
    if (!findSeries(state.source, state.weight)) state.weight = "equal";
    writeHash();
    draw();
  }

  /* ---------- 提示框與鍵盤 ---------- */
  const tip = $("tip");
  let tipOwner = null;
  function showTip(element, lines) {
    tipOwner = element;
    tip.replaceChildren(h("strong", {}, lines[0]), ...lines.slice(1).map((line) => h("span", {}, line)));
    tip.hidden = false;
    placeTip();
  }
  function placeTip() {
    const box = tipOwner.getBoundingClientRect();
    const size = tip.getBoundingClientRect();
    const left = Math.min(Math.max(8, box.left + box.width / 2 - size.width / 2), innerWidth - size.width - 8);
    const above = box.top - size.height - 10;
    tip.style.left = `${left}px`;
    tip.style.top = `${above > 8 ? above : Math.min(box.bottom + 10, innerHeight - size.height - 8)}px`;
  }
  const hideTip = () => { tip.hidden = true; };
  // 用鍵盤移到圖上時瀏覽器會自動捲動，提示框要跟著走，不能被當成使用者捲開。
  addEventListener("scroll", () => {
    if (tip.hidden) return;
    if (tipOwner === document.activeElement) placeTip();
    else hideTip();
  }, { passive: true });
  addEventListener("keydown", (event) => { if (event.key === "Escape") hideTip(); });

  /** 一組圖形只佔一個 Tab 停留點，方向鍵在裡面移動，Enter 或空白鍵選取。 */
  function interactive(node, { key, label, lines, current, pick }) {
    node.classList.add("hit");
    node.setAttribute("role", pick ? "button" : "img");
    node.setAttribute("aria-label", label);
    node.setAttribute("tabindex", current ? "0" : "-1");
    node.dataset.fk = key;
    if (pick) node.setAttribute("aria-pressed", String(Boolean(current)));
    node.addEventListener("pointerenter", () => showTip(node, lines));
    node.addEventListener("pointerleave", hideTip);
    node.addEventListener("focus", () => { if (node.matches(":focus-visible")) showTip(node, lines); });
    node.addEventListener("blur", hideTip);
    if (pick) node.addEventListener("click", () => { hideTip(); pick(); });
    node.addEventListener("keydown", (event) => {
      const items = [...node.closest("svg").querySelectorAll(".hit")];
      const index = items.indexOf(node);
      const move = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
      let next = null;
      if (move) next = items[(index + move + items.length) % items.length];
      else if (event.key === "Home") next = items[0];
      else if (event.key === "End") next = items[items.length - 1];
      else if ((event.key === "Enter" || event.key === " ") && pick) { event.preventDefault(); hideTip(); pick(); return; }
      if (!next) return;
      event.preventDefault();
      items.forEach((item) => item.setAttribute("tabindex", item === next ? "0" : "-1"));
      next.focus();
    });
    return node;
  }
  function ensureTabStop(svg) {
    const items = [...svg.querySelectorAll(".hit")];
    if (items.length && !items.some((item) => item.getAttribute("tabindex") === "0")) items[0].setAttribute("tabindex", "0");
    return svg;
  }

  /* ---------- 刻度 ---------- */
  function niceStep(raw) {
    const magnitude = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((v) => v >= raw * 0.999);
  }
  function symmetric(peak, ticks = 3) {
    const step = niceStep((peak || 1) * 1.1 / ticks);
    return { step, limit: step * Math.ceil((peak || 1) * 1.1 / step - 1e-9) };
  }
  function ticksBetween(low, high, count) {
    const step = niceStep((high - low) / count);
    const list = [];
    for (let v = Math.ceil(low / step - 1e-9); v * step <= high + 1e-9; v += 1) list.push(Number((v * step).toPrecision(12)));
    return list;
  }
  const tickText = (v) => minus(String(v));

  /* ---------- 資料取用 ---------- */
  const yearData = (key, year) => (effects[key] || {})[String(year)];
  const deltaOf = (key, year, iso3) => {
    const entry = yearData(key, year);
    return entry && entry.delta ? entry.delta[iso3] : null;
  };
  const deltas = (key, iso3) => Object.fromEntries(years.map((y) => [y, deltaOf(key, y, iso3)]));
  const peakOf = (list) => Math.max(0, ...list.filter((v) => v !== null && v !== undefined).map(Math.abs));
  const influenceOf = (key) => data.influence.filter((r) => `${r.analysis}|${r.source}` === key);
  function explain(reason) {
    return reason.split("; ").map((part) => {
      const [left, status] = part.split(":");
      const [iso3, ...rest] = left.split(" ");
      const what = rest[0] === "population" ? `${rest[1]} 年人口` : "";
      return `${zh[iso3] || iso3}${what}（${data.status_labels[status] || status}）`;
    }).join("、");
  }
  const releaseOf = (source) => {
    if (!source.startsWith("hybrid:")) return sources[source].release || sources[source].title;
    return source.slice(7).split("+").map((part) => {
      const { name, release } = sources[part];
      return release.startsWith(name) ? release : `${spaced(name)}${release}`;
    }).join("，加上");
  };

  const partsOf = (source) => (source.startsWith("hybrid:") ? source.slice(7).split("+") : [source]);
  const credit = (keys) => [...new Set(keys)].map((x) => sources[x].license.attribution).join("\n");
  const resultsOnly = (keys) => keys.filter((x) => meta.profile === "public" && sources[x].license.publish === "derived");
  const hiddenNote = (keys) => {
    const names = resultsOnly(keys).map((x) => sources[x].name);
    return names.length ? `公開版只列由${spaced(` ${names.join("、")}`)}算出的平均、差值與名次，不列它的個別原始數值。` : "";
  };

  /* ---------- 以零為中心的逐年直條圖 ---------- */
  function columns(box, { values, scale, color, height, marks = {}, labels = new Set(), name, pick, reasons = {}, describe }) {
    const width = Math.max(260, box.clientWidth);
    const left = 40, right = 4, top = 16, bottom = Object.keys(marks).length ? 44 : 26;
    const plot = height - top - bottom;
    const band = (width - left - right) / years.length;
    const bar = Math.min(24, band * 0.62);
    const y = (v) => top + plot * (scale.limit - v) / (2 * scale.limit);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": name });
    const count = Math.round(scale.limit / scale.step);
    for (let i = -count; i <= count; i += 1) {
      const v = Number((i * scale.step).toPrecision(10));
      svg.append(
        s("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), stroke: i === 0 ? COLOR.ink : COLOR.hairline }),
        s("text", { x: left - 6, y: y(v) + 4, "text-anchor": "end" }, i === 0 ? "0" : (v > 0 ? "+" : "") + tickText(v)),
      );
    }
    years.forEach((year, i) => {
      const center = left + band * (i + 0.5);
      const v = values[year];
      const chosen = marks[year];
      if (v === null || v === undefined) {
        svg.append(s("text", { x: center, y: y(0) - 6, "text-anchor": "middle" }, "缺"));
      } else if (Math.abs(v) < 1e-9) {
        svg.append(s("text", { class: "strong", x: center, y: y(0) - 6, "text-anchor": "middle" }, "0"));
      } else {
        const x0 = center - bar / 2, x1 = center + bar / 2, sign = v >= 0 ? -1 : 1;
        const r = Math.min(4, Math.abs(y(v) - y(0)), bar / 2), end = y(v);
        svg.append(s("path", {
          fill: color,
          d: `M${x0} ${y(0)}V${end - sign * r}Q${x0} ${end} ${x0 + r} ${end}H${x1 - r}Q${x1} ${end} ${x1} ${end - sign * r}V${y(0)}Z`,
        }));
        if (labels.has(year)) {
          svg.append(s("text", { class: "strong", x: center, y: end + (v >= 0 ? -6 : 15), "text-anchor": "middle" }, signed(v)));
        }
      }
      const short = band < 34;
      svg.append(s("text", { class: chosen ? "strong" : null, x: center, y: height - bottom + 18, "text-anchor": "middle" }, short ? `’${String(year).slice(2)}` : String(year)));
      if (chosen) svg.append(s("text", { class: "strong", x: center, y: height - bottom + 36, "text-anchor": "middle" }, chosen));
      const lines = v === null || v === undefined
        ? ["無法計算", `${year} 年`, reasons[year] ? `缺：${explain(reasons[year])}` : ""]
        : [`${signed(v, 6)} 個百分點`, `${year} 年`, ...(describe ? describe(year) : [])];
      svg.append(interactive(s("rect", { x: left + band * i, y: top - 8, width: band, height: height - top + 8 }), {
        key: pick ? `year-${year}` : null,
        label: `${name}，${lines.slice(1, 2)}，${lines[0]}`,
        lines: lines.filter(Boolean),
        current: pick ? Boolean(chosen) : false,
        pick: pick ? () => pick(year) : null,
      }));
    });
    // 同一張圖有兩個選取年時，只留第一個當 Tab 停留點。
    [...svg.querySelectorAll('.hit[tabindex="0"]')].slice(1).forEach((node) => node.setAttribute("tabindex", "-1"));
    box.replaceChildren(ensureTabStop(svg));
  }

  /* ---------- 單年分布：12 個點，兩條平均線 ---------- */
  function strip(box, entry, domain) {
    const width = Math.max(260, box.clientWidth), height = 178, left = 10, right = 10, base = 142;
    const x = (v) => left + (width - left - right) * (v - domain[0]) / (domain[1] - domain[0]);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": "各經濟體成長率分布" });
    for (const t of ticksBetween(domain[0], domain[1], width < 420 ? 4 : 6)) {
      svg.append(
        s("line", { x1: x(t), x2: x(t), y1: 52, y2: base, stroke: COLOR.hairline }),
        s("text", { x: x(t), y: base + 18, "text-anchor": "middle" }, `${tickText(t)}%`),
      );
    }
    svg.append(s("line", { x1: left, x2: width - right, y1: base, y2: base, stroke: COLOR.context }));
    const line = (v, label, row, dashed, isLow) => {
      // 較低的平均把文字放左邊，較高的放右邊；放不下時移到兩條線的另一側，不壓到線。
      const room = widthOf(label) + 8;
      const start = isLow ? x(v) < room : x(v) + room < width;
      const at = start ? Math.max(x(entry.full), x(entry.minus[target])) : Math.min(x(entry.full), x(entry.minus[target]));
      svg.append(
        s("line", { x1: x(v), x2: x(v), y1: row - 4, y2: base, stroke: dashed ? COLOR.target : COLOR.ink, "stroke-width": 2, "stroke-dasharray": dashed ? "6 4" : null }),
        s("text", { class: "strong", x: at + (start ? 6 : -6), y: row + 6, "text-anchor": start ? "start" : "end", stroke: "#ffffff", "stroke-width": 4, "paint-order": "stroke" }, label),
      );
    };
    const fullIsLow = entry.full < entry.minus[target];
    line(entry.full, `全部 ${entry.n} 個 ${fixed(entry.full)}%`, 10, false, fullIsLow);
    line(entry.minus[target], `拿掉${zh[target]} ${fixed(entry.minus[target])}%`, 30, true, !fullIsLow);
    const placed = [];
    const ordered = economies.map((e) => e.iso3).filter((i) => entry.value[i] !== null).sort((a, b) => (a === target) - (b === target) || entry.value[a] - entry.value[b]);
    for (const iso3 of ordered) {
      const cx = x(entry.value[iso3]);
      let cy = base - 12;
      while (placed.some((p) => Math.hypot(p.cx - cx, p.cy - cy) < 13)) cy -= 6;
      placed.push({ cx, cy });
      const own = iso3 === target;
      svg.append(s("circle", { cx, cy, r: own ? 6.5 : 5, fill: own ? "#ffffff" : COLOR.context, stroke: own ? COLOR.target : "#ffffff", "stroke-width": own ? 3 : 2 }));
      if (own) {
        const start = cx < width / 2;
        svg.append(s("text", { class: "strong", x: cx + (start ? 12 : -12), y: cy + 4, "text-anchor": start ? "start" : "end", stroke: "#ffffff", "stroke-width": 4, "paint-order": "stroke" }, zh[iso3]));
      }
      svg.append(interactive(s("circle", { cx, cy, r: 12 }), {
        label: `${zh[iso3]}，成長率 ${fixed(entry.value[iso3], 6)}%`,
        lines: [`${fixed(entry.value[iso3], 4)}%`, zh[iso3], `拿掉後平均差 ${signed(entry.delta[iso3], 4)} 個百分點`],
        current: own,
      }));
    }
    box.replaceChildren(ensureTabStop(svg));
  }

  /* ---------- 表格與下載 ---------- */
  function table(header, rows, { caption, numeric = [], mark } = {}) {
    return h("table", {},
      caption ? h("caption", {}, caption) : null,
      h("thead", {}, h("tr", {}, header.map((c, i) => h("th", { scope: "col", class: numeric.includes(i) ? "num" : null }, c)))),
      h("tbody", {}, rows.map((row) => h("tr", { class: mark && mark(row) ? "is-target" : null },
        row.map((c, i) => h(i === 0 ? "th" : "td", { scope: i === 0 ? "row" : null, class: numeric.includes(i) ? "num" : null }, c === null || c === undefined ? "" : c))))),
    );
  }
  function download(name, header, rows) {
    const quote = (v) => {
      const text = v === null || v === undefined ? "" : String(v);
      return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    };
    const body = "\ufeff" + [header, ...rows].map((r) => r.map(quote).join(",")).join("\r\n") + "\r\n";
    const link = h("a", { href: URL.createObjectURL(new Blob([body], { type: "text/csv;charset=utf-8" })), download: name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  function fillDetails(id, { name, header, rows, raw, options }) {
    const box = $(id);
    box.querySelector(".table-tools").replaceChildren(h("button", { type: "button", "data-fk": `csv-${id}`, onclick: () => download(`${name}.csv`, header, raw || rows) }, "下載 CSV"));
    box.querySelector(".scroll").replaceChildren(table(header, rows, options));
  }
  const key = () => findSeries(state.source, state.weight).key;
  const weightName = () => (state.weight === "equal" ? "等權" : "人口加權");
  const slug = () => `${state.source.replace(/[:+]/g, "-")}-${state.weight}`;

  /* ---------- 控制列 ---------- */
  function drawToolbar() {
    const current = findSeries(state.source, state.weight);
    $("source").replaceChildren(...growthSources.map((source) => {
      const own = findSeries(source, "equal");
      return h("option", { value: source, selected: source === state.source }, own.label + (own.usable_years ? "" : "（湊不齊成員）"));
    }));
    const legend = $("weight").querySelector("legend");
    $("weight").replaceChildren(legend, ...["equal", "population"].map((weight) => h("label", {},
      h("input", { type: "radio", name: "weight", value: weight, checked: weight === state.weight, disabled: !findSeries(state.source, weight), "data-fk": `weight-${weight}`, onchange: () => update({ weight }) }),
      h("span", {}, weight === "equal" ? "等權" : "人口加權"),
    )));
    $("series-note").textContent = current.hybrid
      ? `混合來源，不是任何機構發布的版本：${releaseOf(state.source)}`
      : `版本：${releaseOf(state.source)}`;
  }

  /* ---------- 第一節 ---------- */
  function drawValues() {
    const k = key(), own = deltas(k, target), usable = years.filter((y) => own[y] !== null);
    const up = usable.filter((y) => own[y] > 1e-10).length, down = usable.filter((y) => own[y] < -1e-10).length;
    const flat = usable.length - up - down;
    const gaps = years.filter((y) => own[y] === null);
    const name = zh[target];
    $("values-finding").textContent = usable.length
      ? `${usable.length} 個可計算的年份裡，加入${name}讓平均上升 ${up} 年、下降 ${down} 年${flat ? `、持平 ${flat} 年` : ""}。${gaps.length ? `${gaps.join("、")} 年湊不齊成員，不計算。` : ""}`
      : `這個來源沒有一年湊得齊 ${N} 個成員，所以沒有可比較的數字。`;
    $("values-caption").textContent = `全部 ${N} 個的${weightName()}平均，減去拿掉${name}後 ${N - 1} 個的平均（百分點）。來源：${releaseOf(state.source)}`;
    const marks = {};
    marks[state.a] = "甲";
    marks[state.b] = marks[state.b] ? "甲乙" : "乙";
    const peakYear = usable.reduce((best, y) => (best === null || Math.abs(own[y]) > Math.abs(own[best]) ? y : best), null);
    columns($("chart-deltas"), {
      values: own, scale: symmetric(peakOf(Object.values(own))), color: COLOR.target, height: 340, marks,
      labels: new Set([Number(state.a), Number(state.b), peakYear]), name: `加入${name}造成的差值`,
      reasons: Object.fromEntries(gaps.map((y) => [y, (yearData(k, y) || {}).missing])),
      describe: (y) => [`全部 ${fixed(yearData(k, y).full, 4)}%`, `拿掉${name} ${fixed(yearData(k, y).minus[target], 4)}%`],
      pick: (y) => update({ [state.active]: String(y) }),
    });
    $("pick").replaceChildren(
      h("fieldset", { class: "segmented" }, h("legend", {}, "點圖上的年份，更換"),
        ...["a", "b"].map((which) => h("label", {},
          h("input", { type: "radio", name: "active", checked: state.active === which, "data-fk": `active-${which}`, onchange: () => update({ active: which }) }),
          h("span", {}, which === "a" ? "案例甲" : "案例乙")))),
    );
    drawCases(k);
    $("values-credit").textContent = `${credit(partsOf(state.source))}\n${hiddenNote(partsOf(state.source))}`.trim();
    const rows = years.map((y) => {
      const e = yearData(k, y);
      return e && e.delta ? [y, e.value[target], e.n, e.full, e.n - 1, e.minus[target], e.delta[target]] : [y, null, null, null, null, null, e ? explain(e.missing) : "沒有資料"];
    });
    fillDetails("values-table", {
      name: `deltas-${slug()}`,
      header: ["年", `${name}成長率（%）`, "成員數", "全部平均（%）", "拿掉後成員數", "拿掉後平均（%）", "差（百分點）"],
      raw: rows,
      rows: rows.map((r) => r.map((c, i) => (c === null ? (i === 1 && r[2] !== null ? "不列" : "—") : typeof c === "string" ? `無法計算：${c}` : i === 6 ? signed(c, 6) : [1, 3, 5].includes(i) ? fixed(c, 6) : String(c)))),
      options: { numeric: [1, 2, 3, 4, 5, 6] },
    });
  }

  function drawCases(k) {
    const box = $("cases");
    const entries = ["a", "b"].map((which) => ({ which, year: state[which], entry: yearData(k, state[which]) }));
    const shown = entries.filter((e) => e.entry && e.entry.value).flatMap((e) => [...Object.values(e.entry.value).filter((v) => v !== null), e.entry.full, e.entry.minus[target]]);
    const pad = shown.length ? (Math.max(...shown) - Math.min(...shown)) * 0.06 || 1 : 1;
    const domain = shown.length ? [Math.min(...shown) - pad, Math.max(...shown) + pad] : [0, 1];
    box.replaceChildren();
    for (const { which, year, entry } of entries) {
      const chart = h("div", { class: "chart" });
      const head = h("header", {},
        h("h3", {}, which === "a" ? "案例甲" : "案例乙"),
        h("label", {}, "年份 ", h("select", { "data-fk": `case-${which}`, onchange: (event) => update({ [which]: event.target.value, active: which }) },
          years.map((y) => h("option", { value: y, selected: String(y) === year }, String(y))))));
      const panel = h("article", { class: "case" + (state.active === which ? " active" : "") }, head);
      box.append(panel);
      if (!entry || !entry.value) {
        panel.append(h("p", {}, `${year} 年無法計算。缺：${entry ? explain(entry.missing) : "沒有資料"}`));
        continue;
      }
      const equal = state.weight === "equal";
      const share = entry.weight[target];
      const anyValue = economies.some((e) => entry.value[e.iso3] !== null);
      const line = (top, bottom, result) => `${fixed(top, 6)} ÷ ${bottom} = ${fixed(result, 6)}%`;
      panel.append(anyValue ? chart : "", h("dl", { class: "sums" },
        h("dt", {}, `全部 ${N} 個`), h("dd", {}, line(entry.full * (equal ? N : 1), equal ? N : "1", entry.full)),
        h("dt", {}, `拿掉${zh[target]}`), h("dd", {}, line(entry.minus[target] * (equal ? N - 1 : 1 - share), equal ? N - 1 : fixed(1 - share, 6), entry.minus[target])),
        h("dt", {}, "差"), h("dd", { class: "result" }, `${signed(entry.delta[target], 6)} 個百分點`)));
      if (!equal) panel.append(h("p", { class: "note" }, `分子是「人口比重 × 成長率」的加總，人口取 ${Number(year) - 1} 年，${zh[target]}佔 ${fixed(share * 100, 2)}%。`));
      const rows = economies.map((e) => [e.iso3, entry.value[e.iso3], entry.weight[e.iso3], entry.delta[e.iso3]]).sort((p, q) => (q[1] === null || p[1] === null ? q[3] - p[3] : q[1] - p[1]));
      const header = ["經濟體", "成長率（%）", "權重", "拿掉後的差（百分點）", "出處"];
      const details = h("details", { open: openCases.has(which) }, h("summary", {}, `${year} 年的 ${N} 個成員與出處`),
        h("div", { class: "table-tools" }, h("button", { type: "button", onclick: () => download(`case-${year}-${slug()}.csv`, header, rows.map((r) => [...r, origin(r[0], year)])) }, "下載 CSV")),
        h("div", { class: "scroll" }, table(header, rows.map((r) => [zh[r[0]], r[1] === null ? "不列" : fixed(r[1], 4), `${fixed(r[2] * 100, 2)}%`, signed(r[3], 4), origin(r[0], year)]), { numeric: [1, 2, 3], mark: (r) => r[0] === zh[target] })));
      details.addEventListener("toggle", () => (details.open ? openCases.add(which) : openCases.delete(which)));
      panel.append(details);
      if (anyValue) strip(chart, entry, domain);
    }
  }
  const openCases = new Set();
  function originSource(iso3) {
    if (!state.source.startsWith("hybrid:")) return state.source;
    const [base, donor] = state.source.slice(7).split("+");
    return iso3 === target ? donor : base;
  }
  function origin(iso3, year) {
    const source = originSource(iso3);
    const metric = (data.cells[source] || {}).real_gdp_growth_pct;
    const cell = metric && metric.cells[iso3] && metric.cells[iso3][years.indexOf(Number(year))];
    return cell && cell[3] ? `${sources[source].name}，${cell[3]}，${cell[4]}` : sources[source].name;
  }

  /* ---------- 第二節 ---------- */
  function drawInfluence() {
    const k = key(), rows = influenceOf(k), own = rows.find((r) => r.iso3 === target);
    const name = zh[target];
    if (!own) {
      $("influence-finding").textContent = "這個來源沒有可計算的年份，無法排序。";
      for (const id of ["influence-caption", "chart-influence", "compare-caption", "chart-compare"]) $(id).replaceChildren();
      fillDetails("influence-table", { name: "influence", header: ["經濟體"], rows: [] });
      return;
    }
    const top = rows[0];
    $("influence-finding").textContent = `${name}的平均絕對差是 ${fixed(own.mean_abs_delta_pp)} 個百分點，${N} 個經濟體裡排第 ${own.influence_rank}。最大的是${zh[top.iso3]}，${fixed(top.mean_abs_delta_pp)}。`
      + (own.period_complete ? "" : `只有 ${own.valid_years}／${own.expected_years} 年可計算，期間不完整。`);
    $("influence-caption").textContent = `逐一拿掉每個經濟體，${weightName()}平均的絕對差，${own.valid_years} 年平均（百分點）。點一列可看它的逐年數列。`;

    const box = $("chart-influence");
    const width = Math.max(280, box.clientWidth), rowHeight = 32, right = 62, top0 = 8;
    const left = 38 + Math.max(...rows.map((r) => widthOf(zh[r.iso3])));
    const height = top0 + rowHeight * rows.length + 28;
    const high = ticksBetween(0, top.mean_abs_delta_pp * 1.02, 4);
    const maximum = Math.max(top.mean_abs_delta_pp, high[high.length - 1]);
    const x = (v) => left + (width - left - right) * v / maximum;
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": "平均絕對差排序" });
    for (const t of high) {
      svg.append(s("line", { x1: x(t), x2: x(t), y1: top0, y2: height - 24, stroke: COLOR.hairline }),
        s("text", { x: x(t), y: height - 6, "text-anchor": "middle" }, tickText(t)));
    }
    rows.forEach((row, i) => {
      const cy = top0 + rowHeight * (i + 0.5);
      const color = row.iso3 === target ? COLOR.target : row.iso3 === state.eco ? COLOR.other : COLOR.context;
      const strong = row.iso3 === target || row.iso3 === state.eco;
      svg.append(
        s("text", { class: strong ? "strong" : null, x: left - 10, y: cy + 4, "text-anchor": "end" }, `${row.influence_rank}　${zh[row.iso3]}`),
        s("line", { x1: x(0), x2: x(row.mean_abs_delta_pp), y1: cy, y2: cy, stroke: color, "stroke-width": 2 }),
        s("circle", { cx: x(row.mean_abs_delta_pp), cy, r: 6, fill: color, stroke: "#ffffff", "stroke-width": 2 }),
        s("text", { class: strong ? "strong" : null, x: width - 2, y: cy + 4, "text-anchor": "end" }, fixed(row.mean_abs_delta_pp)),
        interactive(s("rect", { x: 0, y: cy - rowHeight / 2, width, height: rowHeight }), {
          key: `eco-${row.iso3}`,
          label: `第 ${row.influence_rank}，${zh[row.iso3]}，平均絕對差 ${fixed(row.mean_abs_delta_pp, 6)} 個百分點`,
          lines: [`${fixed(row.mean_abs_delta_pp, 6)} 個百分點`, `${zh[row.iso3]}，第 ${row.influence_rank}`, `帶符號平均 ${signed(row.mean_signed_delta_pp, 4)}`, `最大在 ${row.max_abs_year} 年，${fixed(row.max_abs_delta_pp, 4)}`],
          current: row.iso3 === state.eco,
          pick: row.iso3 === target ? null : () => update({ eco: row.iso3 }),
        }),
      );
    });
    box.replaceChildren(ensureTabStop(svg));

    const pair = [[target, COLOR.target], [state.eco, COLOR.other]];
    const scale = symmetric(peakOf(pair.flatMap(([iso3]) => Object.values(deltas(k, iso3)))));
    $("compare-caption").textContent = `逐年差值，兩張圖用同一把尺（百分點）`;
    const holder = $("chart-compare");
    holder.replaceChildren();
    for (const [iso3, color] of pair) {
      const chart = h("div", { class: "chart" });
      holder.append(h("p", { class: "legend" }, h("span", {}, h("i", { class: "dot", style: `background:${color}` }), `拿掉${zh[iso3]}`)), chart);
      const values = deltas(k, iso3);
      const peak = years.filter((y) => values[y] !== null).reduce((b, y) => (b === null || Math.abs(values[y]) > Math.abs(values[b]) ? y : b), null);
      columns(chart, { values, scale, color, height: 196, labels: new Set([peak]), name: `拿掉${zh[iso3]}的差值`, reasons: Object.fromEntries(years.map((y) => [y, (yearData(k, y) || {}).missing])) });
    }
    const header = ["經濟體", "名次", "平均絕對差", "帶符號平均", "最大絕對差", "最大的年份", "有效年數"];
    const raw = rows.map((r) => [zh[r.iso3], r.influence_rank, r.mean_abs_delta_pp, r.mean_signed_delta_pp, r.max_abs_delta_pp, r.max_abs_year, `${r.valid_years}/${r.expected_years}`]);
    fillDetails("influence-table", {
      name: `influence-${slug()}`, header, raw,
      rows: raw.map((r) => [r[0], String(r[1]), fixed(r[2], 6), signed(r[3], 6), fixed(r[4], 6), String(r[5]), r[6]]),
      options: { numeric: [1, 2, 3, 4, 5, 6], mark: (r) => r[0] === name },
    });
  }

  /* ---------- 第三節 ---------- */
  const SYMBOL = { observed: "●", derived: "◆", entity_absent: "✕", year_missing: "○", dependency_missing: "◇", forecast_excluded: "△", not_applicable: "–", source_error: "？" };
  const stateText = { withheld: "公開版不含", not_run: "這次沒有執行", source_error: "讀取失敗，無法判斷" };
  function drawPresence() {
    const link = (fact) => (fact ? [fact.text, " ", h("a", { href: fact.url, rel: "noreferrer" }, "出處"), `（${fact.checked_on} 查閱）`] : ["本專案沒有查證"]);
    $("presence").replaceChildren(table(
      ["來源", "資料庫有代碼", "下載檔有這一列", `${years[0]}–${years[years.length - 1]} 有數字`, "彙總值有算進去"],
      data.presence.map((row) => {
        const closed = stateText[row.state];
        return [sources[row.source].name, h("span", {}, link(row.database_code)),
          closed || (row.has_row ? `有。${row.row_in_file}` : `沒有。${row.row_in_file}`),
          closed || `${row.observed}／${row.eligible} 格`, h("span", {}, link(row.aggregate_inclusion))];
      })));
  }
  function drawCoverage() {
    const order = Object.keys(sources);
    const rate = (source, metric) => data.rates.find((r) => r.source === source && r.metric === metric);
    const grid = h("table", { class: "matrix" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "指標"), order.map((source) => h("th", { scope: "col" }, sources[source].name)))),
      h("tbody", {}, data.metrics.map((metric) => h("tr", {}, h("th", { scope: "row" }, metric.zh), order.map((source) => {
        const r = rate(source, metric.key), id = `${source}.${metric.key}`;
        const closed = stateText[sources[source].state];
        if (closed) return h("td", {}, h("span", { class: "none" }, closed));
        if (!r || r.eligible === 0) return h("td", {}, h("span", { class: "none" }, "此來源不提供"));
        const own = data.coverage.find((c) => c.source === source && c.metric === metric.key && c.economy === target);
        const open = state.cov === id;
        return h("td", {}, h("button", { type: "button", "aria-expanded": String(open), "data-fk": `cov-${id}`, onclick: () => update({ cov: open ? "" : id }) },
          `${r.observed}／${r.eligible}（${fixed(100 * r.rate, 1)}%）`, h("small", {}, `${zh[target]}：${data.status_labels[own.cell_status]}`)));
      })))));
    $("coverage-matrix").replaceChildren(grid);

    const box = $("coverage-detail");
    if (!state.cov) { box.replaceChildren(); return; }
    const [source, metric] = state.cov.split(".");
    const info = (data.cells[source] || {})[metric];
    if (!info) { box.replaceChildren(); return; }
    const label = data.metrics.find((m) => m.key === metric).zh;
    const legend = [...new Set(Object.values(info.cells).flat().map((c) => c[0]))].map((status) => h("li", {}, `${SYMBOL[status]} ${data.status_labels[status]}`));
    const overview = h("table", { class: "grid-years" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "經濟體"), years.map((y) => h("th", { scope: "col" }, `’${String(y).slice(2)}`)))),
      h("tbody", {}, economies.map((e) => h("tr", { class: e.iso3 === target ? "is-target" : null }, h("th", { scope: "row" }, e.zh),
        info.cells[e.iso3].map((c, i) => h("td", { title: `${years[i]}：${data.status_labels[c[0]]}`, "aria-label": `${years[i]} 年，${data.status_labels[c[0]]}` }, SYMBOL[c[0]]))))));
    const header = ["年", "狀態", "原始值", `換算後（${info.unit}）`, "檔案與位置"];
    const cells = info.cells[state.cell];
    const raw = cells.map((c, i) => [years[i], data.status_labels[c[0]], c[1], c[2], [c[3], c[4]].filter(Boolean).join("，")]);
    box.replaceChildren(h("div", { class: "detail" },
      h("h4", {}, `${sources[source].name}：${label}`),
      h("p", {}, `原始欄位 ${info.raw_key}，原始單位 ${info.raw_unit}。換算：${info.conversion}。${info.note ? info.note + "。" : ""}${info.values_shown ? "" : "公開版只列狀態與出處，不列數值。"}`),
      h("ul", { class: "legend" }, legend),
      h("div", { class: "scroll" }, overview),
      h("div", { class: "controls" },
        h("label", {}, "看單一經濟體 ", h("select", { "data-fk": "cell", onchange: (event) => update({ cell: event.target.value }) }, economies.map((e) => h("option", { value: e.iso3, selected: e.iso3 === state.cell }, e.zh)))),
        h("button", { type: "button", onclick: () => download(`cells-${source}-${metric}-${state.cell}.csv`, header, raw) }, "下載 CSV")),
      info.labels[state.cell] ? h("p", { class: "note" }, `來源檔案裡的原始標籤：${info.labels[state.cell]}`) : null,
      h("div", { class: "scroll" }, table(header, raw.map((r) => [String(r[0]), r[1], r[2] || "—", r[3] === null ? "—" : grouped(r[3]), r[4] || "—"]), { numeric: [2, 3] }))));
  }

  /* ---------- 第四節 ---------- */
  function drawMultiples() {
    const shown = series.filter((x) => x.weight === "equal" && x.usable_years > 0);
    const scale = symmetric(peakOf(shown.flatMap((x) => Object.values(deltas(x.key, target)))));
    const box = $("chart-multiples");
    box.replaceChildren();
    for (const item of shown) {
      const chart = h("div", { class: "chart" });
      box.append(h("figure", {}, h("figcaption", {}, `${item.label}${item.hybrid ? "（不是任何機構發布的版本）" : ""}`), chart));
      const values = deltas(item.key, target);
      const peak = years.filter((y) => values[y] !== null).reduce((b, y) => (b === null || Math.abs(values[y]) > Math.abs(values[b]) ? y : b), null);
      columns(chart, { values, scale, color: COLOR.target, height: 200, labels: new Set([peak]), name: item.label, reasons: Object.fromEntries(years.map((y) => [y, (yearData(item.key, y) || {}).missing])) });
    }
    const ranks = shown.map((x) => ({ x, row: influenceOf(x.key).find((r) => r.iso3 === target) })).filter((p) => p.row);
    const count = (kind) => data.comparison.filter((r) => r.direction === kind).length;
    const parts = [`等權平均，百分點。${zh[target]}的影響排名：${ranks.map((p) => `${spaced(p.x.label)}第 ${p.row.influence_rank}`).join("，")}。`];
    if (data.comparison.length) parts.push(`PWT 與 IMF 有 ${data.comparison.length} 個共同年可比：方向相同 ${count("same")} 年，相反 ${count("opposite")} 年，接近零 ${count("near_zero")} 年。`);
    for (const [name, source] of Object.entries(sources)) {
      if (stateText[source.state]) parts.push(`${sources[name].name}：${source.reason}。`);
    }
    $("multiples-finding").textContent = parts.join("");
    const used = shown.flatMap((x) => partsOf(x.source));
    $("multiples-credit").textContent = `${credit(used)}\n${hiddenNote([...new Set(used)])}`.trim();

    const growth = Object.keys(sources).filter((source) => ((data.cells[source] || {}).real_gdp_growth_pct || {}).cells)
      .filter((source) => data.cells[source].real_gdp_growth_pct.cells[target].some((c) => c[2] !== null));
    const direction = Object.fromEntries(data.comparison.map((r) => [r.year, { same: "相同", opposite: "相反", near_zero: "接近零" }[r.direction]]));
    const gap = Object.fromEntries(data.decomposition.map((r) => [r.year, r.full_gap_pp]));
    const header = ["年", ...growth.map((g) => `${zh[target]}成長率，${sources[g].name}（%）`), ...shown.map((x) => `差值，${x.label}`)];
    if (data.comparison.length) header.push("PWT 與 IMF 方向");
    if (data.decomposition.length) header.push("兩種混合版的平均差");
    const raw = years.map((y, i) => [y, ...growth.map((g) => data.cells[g].real_gdp_growth_pct.cells[target][i][2]), ...shown.map((x) => deltaOf(x.key, y, target)),
      ...(data.comparison.length ? [direction[y] || "—"] : []), ...(data.decomposition.length ? [gap[y] === undefined ? null : gap[y]] : [])]);
    fillDetails("comparison-table", {
      name: "source-comparison", header, raw,
      rows: raw.map((r) => r.map((c, i) => (c === null ? "—" : typeof c === "string" ? c : i === 0 ? String(c) : i <= growth.length ? fixed(c, 4) : signed(c, 6)))),
      options: { numeric: header.map((_, i) => i).slice(1) },
    });
  }

  function drawRanks() {
    const box = $("ranks");
    if (!data.ranks.length) {
      const skipped = data.skipped.find((x) => x.analysis === "nominal_rank");
      box.replaceChildren(h("p", {}, `名次只用 IMF 同一版的當期美元資料計算。${skipped ? skipped.reason : "這次沒有執行"}。`));
      return;
    }
    const label = (m) => data.metrics.find((x) => x.key === m).zh;
    const rows = data.ranks.filter((r) => r.metric === state.rank && String(r.year) === state.ry);
    const top = data.top5.filter((r) => r.metric === state.rank);
    const changed = top.filter((r) => r.changed);
    const runs = [];
    for (const r of changed) {
      const name = r.entered.map((i) => zh[i]).join("、"), last = runs[runs.length - 1];
      if (last && last.name === name && last.to === r.year - 1) last.to = r.year;
      else runs.push({ name, from: r.year, to: r.year });
    }
    const finding = changed.length
      ? `${spaced(label(state.rank))}前五的名單，${top.length} 年裡有 ${changed.length} 年會因為拿掉${zh[target]}而換人。遞補的是${runs.map((r) => `${r.name}（${r.from === r.to ? r.from : `${r.from}–${r.to}`}）`).join("、")}。`
      : `${spaced(label(state.rank))}前五的名單，${top.length} 年裡沒有一年因為拿掉${zh[target]}而改變。`;
    const ranked = [...new Set(data.ranks.map((r) => r.source))];
    const header = ["經濟體", `${label(state.rank)}（${data.metrics.find((x) => x.key === state.rank).unit}）`, "全部的名次", `拿掉${zh[target]}後`, "同分成員"];
    const raw = rows.map((r) => [zh[r.iso3], r.value, r.rank_full, r.rank_minus, r.tie_count]);
    const hideValues = resultsOnly(ranked).length > 0; // 整欄都沒有數值時，不留空欄
    const visible = (row) => (hideValues ? row.filter((_, i) => i !== 1) : row);
    box.replaceChildren(
      h("p", {}, finding, "名次往前移只是因為少了一個成員，不代表競爭力改變。"),
      h("div", { class: "controls" },
        h("label", {}, "指標 ", h("select", { "data-fk": "rank", onchange: (e) => update({ rank: e.target.value }) }, rankMetrics.map((m) => h("option", { value: m, selected: m === state.rank }, label(m))))),
        h("label", {}, "年份 ", h("select", { "data-fk": "ry", onchange: (e) => update({ ry: e.target.value }) }, years.map((y) => h("option", { value: y, selected: String(y) === state.ry }, String(y))))),
        h("button", { type: "button", onclick: () => download(`ranks-${state.rank}-${state.ry}.csv`, visible(header), raw.map(visible)) }, "下載 CSV")),
      h("div", { class: "scroll" }, table(visible(header), raw.map((r) => visible(r[2] === null
        ? [r[0], r[1] === null ? "—" : grouped(r[1]), "湊不齊成員，不排名", "", ""]
        : [r[0], r[1] === null ? "—" : grouped(r[1]), String(r[2]), r[3] === null ? "—" : `${r[3]}${r[3] < r[2] ? "（往前 1）" : ""}`, r[4] > 1 ? `${r[4]} 個同分` : "無"])),
      { numeric: hideValues ? [1, 2] : [1, 2, 3], mark: (r) => r[0] === zh[target] })),
      h("p", { class: "note credit" }, `${credit(ranked)}\n${hiddenNote(ranked)}`.trim()));
  }

  function drawRegression() {
    const box = $("regression"), model = data.regression;
    if (!model.full) { box.replaceChildren(h("p", {}, "這次沒有執行迴歸。")); return; }
    if (model.full.status !== "ok") { box.replaceChildren(h("p", {}, `無法估計：${model.full.reason}`)); return; }
    const own = model.leave_one_out.find((r) => r.omitted_iso3 === target);
    const usable = model.leave_one_out.filter((r) => r.status === "ok").sort((a, b) => Math.abs(b.slope_delta) - Math.abs(a.slope_delta));
    const place = usable.findIndex((r) => r.omitted_iso3 === target) + 1;
    const scatter = h("div", { class: "chart" }), slopes = h("div", { class: "chart" });
    const text = own.status === "ok"
      ? `全部 ${model.full.n} 個的斜率是 ${fixed(model.full.slope, 4)}，拿掉${zh[target]}變成 ${fixed(own.slope, 4)}，差 ${signed(own.slope_delta, 4)}。以變動大小排，${usable.length} 個裡第 ${place}。`
      : `全部 ${model.full.n} 個的斜率是 ${fixed(model.full.slope, 4)}。拿掉一個成員後${own.reason}，不估計。`;
    const header = ["拿掉", "樣本數", "截距", "斜率", "斜率差"];
    const raw = [["（沒有拿掉）", model.full.n, model.full.intercept, model.full.slope, 0], ...usable.map((r) => [zh[r.omitted_iso3], r.n, r.intercept, r.slope, r.slope_delta])];
    box.replaceChildren(
      h("p", {}, text, `斜率單位：${model.slope_unit}。每個經濟體只有一個點，${model.start_year} 到 ${model.end_year} 年。這條線描述樣本，不代表因果，也沒有做顯著性檢定。`),
      h("div", { class: "split" },
        h("figure", {}, h("figcaption", {}, `橫軸：${model.x_definition}。縱軸：每人實質 GDP 年均成長率（%）`),
          h("ul", { class: "legend" }, h("li", {}, h("i", { class: "line", style: `border-color:${COLOR.ink}` }), `全部 ${model.full.n} 個`),
            own.status === "ok" ? h("li", {}, h("i", { class: "line dashed", style: `border-color:${COLOR.target}` }), `拿掉${zh[target]}`) : null), scatter),
        h("figure", {}, h("figcaption", {}, "逐一拿掉後，斜率變動多少（全部 − 拿掉後）"), slopes)),
      h("details", {}, h("summary", {}, "迴歸數字"), h("div", { class: "table-tools" }, h("button", { type: "button", onclick: () => download("regression.csv", header, raw) }, "下載 CSV")),
        h("div", { class: "scroll" }, table(header, raw.map((r) => [r[0], String(r[1]), fixed(r[2], 6), fixed(r[3], 7), signed(r[4], 7)]), { numeric: [1, 2, 3, 4], mark: (r) => r[0] === zh[target] }))));
    drawScatter(scatter, model, own);
    if (usable.length) drawSlopes(slopes, usable);
    else slopes.replaceChildren(h("p", {}, "拿掉一個成員後樣本太少，不估計。"));
  }
  function drawScatter(box, model, own) {
    const width = Math.max(280, box.clientWidth), height = Math.min(420, width * 0.82), left = 34, right = 14, top = 10, bottom = 34;
    const span = (list, pad) => { const a = Math.min(...list), b = Math.max(...list); return [a - (b - a) * pad, b + (b - a) * pad]; };
    const dx = span(model.points.map((p) => p.x), 0.08), dy = span(model.points.map((p) => p.y), 0.12);
    const x = (v) => left + (width - left - right) * (v - dx[0]) / (dx[1] - dx[0]);
    const y = (v) => top + (height - top - bottom) * (dy[1] - v) / (dy[1] - dy[0]);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": "起始所得與後續成長散點圖" });
    for (const t of ticksBetween(dy[0], dy[1], 5)) svg.append(s("line", { x1: left, x2: width - right, y1: y(t), y2: y(t), stroke: COLOR.hairline }), s("text", { x: left - 6, y: y(t) + 4, "text-anchor": "end" }, tickText(t)));
    for (const t of ticksBetween(dx[0], dx[1], 5)) svg.append(s("text", { x: x(t), y: height - 10, "text-anchor": "middle" }, tickText(t)));
    const line = (fit, color, dashed) => svg.append(s("line", { x1: x(dx[0]), x2: x(dx[1]), y1: y(fit.intercept + fit.slope * dx[0]), y2: y(fit.intercept + fit.slope * dx[1]), stroke: color, "stroke-width": 2, "stroke-dasharray": dashed ? "6 4" : null }));
    line(model.full, COLOR.ink, false);
    if (own.status === "ok") line(own, COLOR.target, true);
    const taken = model.points.map((p) => ({ l: x(p.x) - 7, r: x(p.x) + 7, t: y(p.y) - 7, b: y(p.y) + 7 }));
    const clash = (a) => taken.some((b) => a.l < b.r && a.r > b.l && a.t < b.b && a.b > b.t) || a.l < left || a.r > width;
    for (const p of model.points) {
      const isTarget = p.iso3 === target, cx = x(p.x), cy = y(p.y), w = zh[p.iso3].length * 12.5;
      const spots = [[10, 4, "start", 10, 10 + w], [-10, 4, "end", -10 - w, -10], [0, -11, "middle", -w / 2, w / 2], [0, 21, "middle", -w / 2, w / 2]];
      const spot = spots.find(([, ty, , l, r]) => !clash({ l: cx + l, r: cx + r, t: cy + ty - 11, b: cy + ty + 3 }));
      svg.append(s("circle", { cx, cy, r: isTarget ? 6.5 : 5, fill: isTarget ? "#ffffff" : COLOR.context, stroke: isTarget ? COLOR.target : "#ffffff", "stroke-width": isTarget ? 3 : 2 }));
      if (spot) {
        taken.push({ l: cx + spot[3], r: cx + spot[4], t: cy + spot[1] - 11, b: cy + spot[1] + 3 });
        svg.append(s("text", { class: isTarget ? "strong" : null, x: cx + spot[0], y: cy + spot[1], "text-anchor": spot[2], stroke: "#ffffff", "stroke-width": 3, "paint-order": "stroke" }, zh[p.iso3]));
      }
      svg.append(interactive(s("circle", { cx, cy, r: 13 }), {
        label: `${zh[p.iso3]}，x ${fixed(p.x, 3)}，年均成長 ${fixed(p.y, 3)}%`,
        lines: [`每年 ${fixed(p.y, 3)}%`, zh[p.iso3], `起始每人所得約 ${grouped(Math.round(Math.exp(p.x)))} 美元（2021 年 PPP）`], current: isTarget,
      }));
    }
    box.replaceChildren(ensureTabStop(svg));
  }
  function drawSlopes(box, rows) {
    const width = Math.max(280, box.clientWidth), rowHeight = 28, left = 14 + Math.max(...rows.map((r) => widthOf(zh[r.omitted_iso3]))), right = 64, height = rowHeight * rows.length + 28;
    const { step, limit } = symmetric(peakOf(rows.map((r) => r.slope_delta)));
    const x = (v) => left + (width - left - right) * (v + limit) / (2 * limit);
    const svg = s("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": "逐一拿掉後的斜率變動" });
    for (let i = -Math.round(limit / step); i <= Math.round(limit / step); i += 1) {
      const v = Number((i * step).toPrecision(10));
      svg.append(s("line", { x1: x(v), x2: x(v), y1: 0, y2: height - 24, stroke: i === 0 ? COLOR.ink : COLOR.hairline }), s("text", { x: x(v), y: height - 6, "text-anchor": "middle" }, i === 0 ? "0" : (v > 0 ? "+" : "") + tickText(v)));
    }
    rows.forEach((row, i) => {
      const cy = rowHeight * (i + 0.5), isTarget = row.omitted_iso3 === target, color = isTarget ? COLOR.target : COLOR.context;
      svg.append(
        s("text", { class: isTarget ? "strong" : null, x: left - 8, y: cy + 4, "text-anchor": "end" }, zh[row.omitted_iso3]),
        s("line", { x1: x(0), x2: x(row.slope_delta), y1: cy, y2: cy, stroke: color, "stroke-width": 2 }),
        s("circle", { cx: x(row.slope_delta), cy, r: 5.5, fill: color, stroke: "#ffffff", "stroke-width": 2 }),
        s("text", { class: isTarget ? "strong" : null, x: width - 2, y: cy + 4, "text-anchor": "end" }, signed(row.slope_delta)),
        interactive(s("rect", { x: 0, y: cy - rowHeight / 2, width, height: rowHeight }), {
          label: `拿掉${zh[row.omitted_iso3]}，斜率 ${fixed(row.slope, 5)}，差 ${signed(row.slope_delta, 5)}`,
          lines: [signed(row.slope_delta, 6), `拿掉${zh[row.omitted_iso3]}`, `斜率 ${fixed(row.slope, 6)}`], current: isTarget,
        }));
    });
    box.replaceChildren(ensureTabStop(svg));
  }

  /* ---------- 第五節 ---------- */
  function drawFiles() {
    const rows = Object.values(sources).flatMap((source) => source.files.map((f) => [
      source.name, f.file, f.release || "", (f.retrieved_at_utc || "").replace("T", " ").replace("+00:00", " UTC") + (f.retrieval === "manual" ? "（人工下載）" : ""),
      f.source_updated_at || "—", h("span", { class: "hash" }, f.sha256), /^https?:/.test(f.url) ? h("a", { href: f.url, rel: "noreferrer" }, "原始檔") : f.url]));
    $("files").replaceChildren(table(["來源", "檔名", "版本", "取得時間", "來源標示的更新時間", "SHA-256", "網址"], rows));
    const names = ["effects.csv", "influence.csv", "coverage.csv", "ranks.csv", "comparison.csv", "hybrid_decomposition.csv", "regression.json", "audit.json", "manifest.json", "methods.md", "summary.en.md", "figure-deltas.svg", "figure-ranking.svg"];
    $("downloads").replaceChildren("以下檔案和這一頁放在同一個資料夾：", ...names.flatMap((name, i) => [i ? "、" : "", h("a", { href: name, download: name }, name)]), "。每張圖下方的表格也可以直接下載 CSV。");
  }
  function drawCitations() {
    const current = findSeries(state.source, state.weight), k = current.key;
    const own = influenceOf(k).find((r) => r.iso3 === target);
    const involved = state.source.replace("hybrid:", "").split("+");
    const credit = involved.map((x) => `${sources[x].title}（${sources[x].license.name}）`).join("、");
    const creditEn = involved.map((x) => `${sources[x].title_en} (${sources[x].license.name_en || sources[x].license.name})`).join(" and ");
    const tail = own ? `平均絕對差 ${fixed(own.mean_abs_delta_pp)} 個百分點，在 ${N} 個經濟體中排第 ${own.influence_rank}。` : "沒有可計算的年份。";
    const synthetic = meta.synthetic ? ["合成測試資料。", "SYNTHETIC TEST DATA. "] : ["", ""];
    $("cite-zh").textContent = `${synthetic[0]}圖：加入與移除${zh[target]}時，${meta.sample_label}的${weightName()}平均實質 GDP 成長率之差，${years[0]}–${years[years.length - 1]} 年，單位百分點。${tail}資料：${credit}；${current.hybrid ? "混合來源，" : ""}由 Missing Taiwan ${meta.version} 計算，run_id ${meta.run_id}。描述統計，不作因果解釋。`;
    $("cite-en").textContent = `${synthetic[1]}Figure: Difference in ${state.weight === "equal" ? "the equal-weighted" : "the population-weighted"} mean real GDP growth rate of ${meta.sample_label_en} with and without ${en[target]}, ${years[0]}–${years[years.length - 1]}, in percentage points. ${own ? `Mean absolute difference ${own.mean_abs_delta_pp.toFixed(3)} pp, rank ${own.influence_rank} of ${N}. ` : "No computable year. "}Data: ${creditEn}${current.hybrid ? ", hybrid series" : ""}; computed by Missing Taiwan ${meta.version}, run_id ${meta.run_id}. Descriptive statistics, not causal estimates.`;
  }

  /* ---------- 繪製與事件 ---------- */
  function draw() {
    const active = document.activeElement, focusKey = active && active.dataset ? active.dataset.fk : null;
    drawToolbar();
    drawValues();
    drawInfluence();
    drawCoverage();
    drawMultiples();
    drawRanks();
    drawRegression();
    drawCitations();
    if (focusKey) {
      const again = document.querySelector(`[data-fk="${CSS.escape(focusKey)}"]`);
      if (again) {
        if (again.classList.contains("hit")) again.closest("svg").querySelectorAll(".hit").forEach((n) => n.setAttribute("tabindex", n === again ? "0" : "-1"));
        again.focus({ preventScroll: true });
      }
    }
  }
  $("app").hidden = false;
  state = readHash();
  writeHash(); // 去掉網址裡無效的選項
  $("source").dataset.fk = "source";
  $("source").addEventListener("change", (event) => update({ source: event.target.value }));
  addEventListener("hashchange", () => { state = readHash(); draw(); });
  document.addEventListener("click", async (event) => {
    const anchor = event.target.closest('a[href^="#"]');
    if (anchor) {
      // 網址的 # 用來存選項，頁內連結改用捲動，不蓋掉選項。
      const section = document.getElementById(anchor.getAttribute("href").slice(1));
      if (!section) return;
      event.preventDefault();
      section.scrollIntoView();
      section.setAttribute("tabindex", "-1");
      section.focus({ preventScroll: true });
      return;
    }
    const button = event.target.closest("[data-copy]");
    if (!button) return;
    const source = $(button.dataset.copy), original = button.textContent;
    try {
      await navigator.clipboard.writeText(source.textContent);
      button.textContent = "已複製";
    } catch {
      getSelection().selectAllChildren(source);
      button.textContent = "已選取，請按複製鍵";
    }
    setTimeout(() => { button.textContent = original; }, 2000);
  });
  let lastWidth = innerWidth, timer = 0;
  addEventListener("resize", () => {
    if (innerWidth === lastWidth) return;
    lastWidth = innerWidth;
    clearTimeout(timer);
    timer = setTimeout(draw, 120);
  });
  drawPresence();
  drawFiles();
  draw();
})();
