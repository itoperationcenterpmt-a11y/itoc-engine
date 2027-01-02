/* TERA v3.0 — Offline Apache ECharts Rendering Engine
   Theme-aware (auto Light/Dark), responsive (ResizeObserver), zero memory leaks,
   and 100% air-gapped (uses frontend/vendor/echarts/echarts.min.js). */
"use strict";
const _EC_SPECS = new Map();
const _EC_INST = new Map();
let _EC_SEQ = 0;
let _EC_RO = null;

function ecVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}
function ecColor(c) {
  if (!c) return ecVar("--s1", "#38bdf8");
  const s = String(c).trim();
  if (s.startsWith("var(")) {
    const inner = s.slice(4, -1).split(",")[0].trim();
    return ecVar(inner, "#38bdf8");
  }
  if (s.startsWith("--")) return ecVar(s, "#38bdf8");
  return s;
}
function ecIsDark() {
  const dt = document.documentElement.dataset.theme;
  if (dt === "dark") return true;
  if (dt === "light") return false;
  return matchMedia("(prefers-color-scheme: dark)").matches;
}
function ecBox(spec, h = 220, cls = "") {
  const id = "ec_" + (++_EC_SEQ);
  _EC_SPECS.set(id, spec);
  return `<div class="ec-box ${cls}" id="${id}" data-ec="${id}" style="height:${h}px"></div>`;
}
function ecDisposeAll() {
  _EC_INST.forEach(inst => { try { inst.dispose(); } catch (_) {} });
  _EC_INST.clear();
  if (_EC_RO) { _EC_RO.disconnect(); _EC_RO = null; }
}
function ecBuildOption(spec) {
  const dark = ecIsDark();
  const ink = ecVar("--ink", dark ? "#f1f5f9" : "#0f172a");
  const muted = ecVar("--muted", dark ? "#94a3b8" : "#64748b");
  const line = ecVar("--line", dark ? "#1f2e47" : "#e2e8f0");
  const surf = ecVar("--surface", dark ? "#111929" : "#ffffff");
  const tipStyle = {
    backgroundColor: dark ? "rgba(15,23,42,.95)" : "rgba(255,255,255,.97)",
    borderColor: line, borderWidth: 1, textStyle: {color: ink, fontSize: 12, fontFamily: "Inter,system-ui,sans-serif"},
    extraCssText: "border-radius:10px;box-shadow:0 12px 32px -8px rgba(0,0,0,.35);backdrop-filter:blur(8px);",
  };

  if (spec.type === "bars") {
    const {labels, fulls, series, stack, unit, dec, ref} = spec;
    const ff = v => dec ? fx(v, dec) : fmt(v);
    /* On the TV nobody can hover: text and bars follow the screen height, and a chart with few bars carries its values */
    const tv = typeof WALL !== "undefined" && WALL.on, fz = tv ? Math.max(12, Math.min(42, Math.min(innerHeight, innerWidth * 0.5625) * 0.0155)) : 10.5, tot = labels.map((_, i) => series.reduce((a, s) => a + (s.v[i] || 0), 0)), named = tv && labels.length <= 16 && innerWidth > 1100 && (stack || series.length === 1);
    const sList = series.map((s, idx) => {
      const col = ecColor(s.c);
      return {
        name: s.name, type: s.line ? "line" : "bar", stack: stack && !s.line ? "tot" : undefined,
        smooth: !!s.line, showSymbol: false, barMaxWidth: tv ? fz * (named ? 4 : 1.8) : stack ? 24 : 18,
        label: named && idx === series.length - 1 ? {show: true, position: "top", color: ink, fontSize: fz, fontWeight: 700, formatter: p => ff(tot[p.dataIndex]) + (unit || "")} : undefined,
        yAxisIndex: s.y2 ? 1 : 0,
        itemStyle: s.line ? {color: col} : {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{offset: 0, color: col}, {offset: 1, color: col + "b8"}]),
          borderRadius: stack ? (idx === series.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]) : [4, 4, 0, 0],
        },
        lineStyle: s.line ? {width: 2.4, color: col} : undefined,
        data: s.v,
        markLine: idx === 0 && ref && ref.v > 0 ? {
          silent: true, symbol: "none",
          lineStyle: {color: ecColor(ref.c || "--warn"), type: "dashed", width: 1.5},
          label: {formatter: ref.label || "", color: ecColor(ref.c || "--warn"), fontSize: tv ? fz : 10, position: "insideEndTop"},
          data: [{yAxis: ref.v}],
        } : undefined,
      };
    });
    const hasY2 = series.some(s => s.y2);
    return {
      animationDuration: 380,
      grid: tv ? {left: fz * 4.2, right: hasY2 ? fz * 4 : fz, top: fz * 1.8, bottom: fz * 2.2} : {left: 46, right: hasY2 ? 42 : 14, top: 14, bottom: 26},
      tooltip: {
        ...tipStyle, trigger: "axis", axisPointer: {type: "shadow", shadowStyle: {color: dark ? "rgba(56,189,248,.07)" : "rgba(28,92,171,.06)"}},
        formatter: ps => {
          const i = ps[0] ? ps[0].dataIndex : 0;
          const hd = `<div style="font-weight:700;margin-bottom:4px">${esc((fulls && fulls[i]) || labels[i] || "")}</div>`;
          return hd + ps.map(p => `<div style="display:flex;justify-content:space-between;gap:12px"><span>${p.marker}${esc(p.seriesName)}</span><b class="num">${p.value == null ? "–" : ff(p.value) + (series[p.seriesIndex] && series[p.seriesIndex].unit != null ? series[p.seriesIndex].unit : (unit || ""))}</b></div>`).join("");
        },
      },
      xAxis: {type: "category", data: labels, axisLine: {lineStyle: {color: line}}, axisTick: {show: false}, axisLabel: {color: muted, fontSize: fz, interval: named ? 0 : "auto", hideOverlap: !named, ...(named ? {width: innerWidth * 0.55 / labels.length, overflow: "truncate"} : {})}},
      yAxis: hasY2 ? [
        {type: "value", splitLine: {lineStyle: {color: line, type: "dashed"}}, axisLabel: {color: muted, fontSize: 10.5}},
        {type: "value", max: 100, splitLine: {show: false}, axisLabel: {color: muted, fontSize: 10.5, formatter: "{value}%"}},
      ] : {type: "value", ...(tv ? {minInterval: dec ? 0 : 1, max: unit === "%" ? 100 : undefined} : {}), splitLine: {lineStyle: {color: line, type: "dashed"}}, axisLabel: {color: muted, fontSize: fz}},
      series: sList,
    };
  }

  if (spec.type === "lines") {
    const {labels, fulls, series, unit, dec, ref, marks} = spec;
    const ff = v => v == null ? "no data" : fx(v, dec ?? 1) + (unit || "");
    const markArea = marks && marks.length ? {
      silent: true, itemStyle: {color: "rgba(239,68,68,.22)"},
      data: marks.map(i => [{xAxis: i}, {xAxis: Math.min(labels.length - 1, i + 1)}]),
    } : undefined;
    return {
      animationDuration: 420,
      grid: {left: 48, right: 16, top: 16, bottom: 26},
      tooltip: {
        ...tipStyle, trigger: "axis", axisPointer: {type: "line", lineStyle: {color: ecVar("--accent", "#38bdf8"), width: 1, type: "dashed"}},
        formatter: ps => {
          const i = ps[0] ? ps[0].dataIndex : 0;
          const hd = `<div style="font-weight:700;margin-bottom:4px">${esc((fulls && fulls[i]) || labels[i] || "")}</div>`;
          return hd + ps.map(p => `<div style="display:flex;justify-content:space-between;gap:12px"><span>${p.marker}${esc(p.seriesName)}</span><b class="num">${ff(p.value)}</b></div>`).join("");
        },
      },
      xAxis: {type: "category", boundaryGap: false, data: labels, axisLine: {lineStyle: {color: line}}, axisTick: {show: false}, axisLabel: {color: muted, fontSize: 10.5}},
      yAxis: {type: "value", splitLine: {lineStyle: {color: line, type: "dashed"}}, axisLabel: {color: muted, fontSize: 10.5}},
      series: series.map((s, idx) => {
        const col = ecColor(s.c);
        return {
          name: s.name, type: "line", smooth: 0.32, showSymbol: false, symbolSize: 6,
          lineStyle: {width: 2.3, color: col}, itemStyle: {color: col},
          areaStyle: series.length <= 3 ? {color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{offset: 0, color: col + "44"}, {offset: 1, color: col + "02"}])} : undefined,
          data: s.v,
          markArea: idx === 0 ? markArea : undefined,
          markLine: idx === 0 && ref && ref.v > 0 ? {
            silent: true, symbol: "none",
            lineStyle: {color: ecColor(ref.c || "--warn"), type: "dashed", width: 1.5},
            label: {formatter: ref.label || "", color: ecColor(ref.c || "--warn"), fontSize: 10, position: "insideEndTop"},
            data: [{yAxis: ref.v}],
          } : undefined,
        };
      }),
    };
  }

  if (spec.type === "donut") {
    const {parts, center, sub} = spec;
    const tot = parts.reduce((a, p) => a + (p.v || 0), 0);
    return {
      animationDuration: 420,
      tooltip: {...tipStyle, trigger: "item", formatter: p => `<b>${esc(p.name)}</b><br/>${fmt(p.value)} (${p.percent}%)`},
      title: {
        text: center != null ? String(center) : (tot >= 1e6 ? fx(tot / 1e6, 2) + "M" : tot >= 1e5 ? fx(tot / 1e3, 0) + "K" : fmt(tot)),
        subtext: sub || "", left: "center", top: sub ? "38%" : "43%",
        textStyle: {color: ink, fontSize: 18, fontWeight: 700, fontFamily: ecVar("--f-mono", "IBM Plex Mono,monospace")},
        subtextStyle: {color: muted, fontSize: 10.5}, itemGap: 2,
      },
      series: [{
        type: "pie", radius: ["62%", "86%"], center: ["50%", "50%"], avoidLabelOverlap: false,
        itemStyle: {borderRadius: 5, borderColor: surf, borderWidth: 2},
        label: {show: false}, emphasis: {scale: true, scaleSize: 5},
        data: parts.filter(p => p.v > 0).map(p => ({name: p.k, value: p.v, itemStyle: {color: ecColor(p.c)}})),
      }],
    };
  }

  if (spec.type === "gauge") {
    const {pct, lo, hi, target, valTxt, sub} = spec;
    const v = pct == null ? null : Math.max(lo, Math.min(hi, pct));
    const warn = target != null ? target : hi;
    const col = pct == null ? ecVar("--low", "#64748b") : spec.noTarget ? ecVar("--s1", "#2a78d6") : pct >= warn ? ecVar("--good", "#10b981") : pct >= warn - (hi - lo) * 0.25 ? ecVar("--warn", "#f59e0b") : ecVar("--crit", "#ef4444");
    return {
      animationDuration: 520,
      series: [{
        type: "gauge", startAngle: 205, endAngle: -25, min: lo * 100, max: hi * 100, center: ["50%", "64%"], radius: "96%",
        progress: {show: v != null, width: 13, roundCap: true, itemStyle: {color: col}},
        axisLine: {roundCap: true, lineStyle: {width: 13, color: [[1, ecVar("--sunken", dark ? "#1f262e" : "#eef1f6")]]}},
        pointer: {show: target != null, icon: "rect", length: "22%", width: 3, offsetCenter: [0, "-82%"], itemStyle: {color: ink}},
        axisTick: {show: false}, splitLine: {show: false}, axisLabel: {show: false},
        title: {show: !!sub, offsetCenter: [0, "18%"], color: muted, fontSize: 11},
        detail: {valueAnimation: false, offsetCenter: [0, "-10%"], color: ink, fontSize: 21, fontWeight: 700, fontFamily: ecVar("--f-mono", "IBM Plex Mono,monospace"), formatter: () => valTxt},
        data: [{value: target != null ? target * 100 : (v != null ? v * 100 : lo * 100), name: sub || ""}],
      }, {
        type: "gauge", startAngle: 205, endAngle: -25, min: lo * 100, max: hi * 100, center: ["50%", "64%"], radius: "96%", silent: true,
        progress: {show: v != null, width: 13, roundCap: true, itemStyle: {color: col}},
        axisLine: {show: false}, pointer: {show: false}, axisTick: {show: false}, splitLine: {show: false}, axisLabel: {show: false}, detail: {show: false},
        data: [{value: v != null ? v * 100 : lo * 100}],
      }],
    };
  }

  if (spec.type === "heat") {
    const {grid, color, unit} = spec;
    const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const hrs = [...Array(24).keys()].map(h => pad(h));
    const data = []; let mx = 0;
    grid.forEach((r, d) => r.forEach((v, h) => { data.push([h, 6 - d, v || 0]); if (v > mx) mx = v; }));
    const col = ecColor(color || "--s1");
    return {
      animationDuration: 350,
      grid: {left: 36, right: 10, top: 8, bottom: 24},
      tooltip: {...tipStyle, position: "top", formatter: p => `<b>${days[6 - p.value[1]]} ${hrs[p.value[0]]}.00</b><br/>${unit ? fx(p.value[2], 0) + " " + esc(unit) : fmt(p.value[2])}`},
      xAxis: {type: "category", data: hrs, splitArea: {show: false}, axisLine: {show: false}, axisTick: {show: false}, axisLabel: {color: muted, fontSize: 10, interval: 2}},
      yAxis: {type: "category", data: days.slice().reverse(), splitArea: {show: false}, axisLine: {show: false}, axisTick: {show: false}, axisLabel: {color: muted, fontSize: 10.5}},
      visualMap: {min: 0, max: mx || 1, show: false, inRange: {color: [ecVar("--sunken", dark ? "#172236" : "#eef2f7"), col]}},
      series: [{type: "heatmap", data, itemStyle: {borderRadius: 3, borderColor: surf, borderWidth: 1.5}}],
    };
  }
  return {};
}

function hydrateCharts(root) {
  if (typeof echarts === "undefined") return;
  const scope = root || $("view") || document;
  // Dispose instances whose DOM nodes are gone
  _EC_INST.forEach((inst, id) => {
    if (!document.getElementById(id)) { try { inst.dispose(); } catch (_) {} _EC_INST.delete(id); _EC_SPECS.delete(id); }
  });
  if (!_EC_RO && typeof ResizeObserver !== "undefined") {
    _EC_RO = new ResizeObserver(entries => {
      entries.forEach(en => { const inst = _EC_INST.get(en.target.id); if (inst) inst.resize(); });
    });
  }
  scope.querySelectorAll(".ec-box[data-ec]").forEach(el => {
    const id = el.dataset.ec, spec = _EC_SPECS.get(id);
    if (!spec) return;
    let inst = _EC_INST.get(id);
    if (inst) { try { inst.dispose(); } catch (_) {} }
    inst = echarts.init(el, null, {renderer: "canvas"});
    inst.setOption(ecBuildOption(spec));
    _EC_INST.set(id, inst);
    if (_EC_RO) _EC_RO.observe(el);
  });
}
function rethemeCharts() {
  if (typeof echarts === "undefined") return;
  _EC_INST.forEach((inst, id) => {
    const spec = _EC_SPECS.get(id);
    if (spec) inst.setOption(ecBuildOption(spec), true);
  });
}
