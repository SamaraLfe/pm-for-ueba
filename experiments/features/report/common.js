"use strict";

const data = JSON.parse(document.querySelector("#experiment").textContent);
const byId = (id) => document.getElementById(id);
const modelNames = {
  base: "Базовая сеть",
  packets: "Число пакетов",
  duration_ms: "Длительность",
  mean_frame_bytes: "Средний размер кадра",
};
const units = { packets: "пак.", duration_ms: "мс", mean_frame_bytes: "байт" };
const models = Object.keys(modelNames);
const features = models.slice(1);
const results = {};

function fill(id, html) {
  byId(id).innerHTML = html;
}

function fmt(value, digits = 4) {
  return value == null ? "—" : value.toLocaleString("ru-RU", { maximumFractionDigits: digits });
}

const code = (value) => `<code>${value}</code>`;

function row(cells, status = "") {
  return `<tr class="${status}">${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`;
}

function table(headers, rows) {
  return (
    `<table><thead><tr>${headers.map((value) => `<th scope="col">${value}</th>`).join("")}</tr></thead>` +
    `<tbody>${rows.join("")}</tbody></table>`
  );
}

function modelKey(model) {
  return model === "base" ? "base" : `common_${model}`;
}

function modelResult(model) {
  const key = modelKey(model);
  if (!results[key]) {
    const stats = data.stats[key];
    results[key] = {
      test: stats.splits.test,
      budget: stats.budgets[2],
      threshold: stats.cutoff,
      curve: stats.curve,
      known: new Set(stats.known),
      diagram: data.images[key],
      explanation: data.explanations.summary[key],
      examples: selectTraceExamples(
        data.explanations.rows.map((item) => ({ ...item, model: item.models[key] })),
      ),
      unknown: data.explanations.rows.filter(
        (item) => item.marked_steps.length && item.models[key].status === "unknown",
      ).length,
    };
  }
  return results[key];
}

function actionLabel(label, model) {
  const [action, suffix] = label.split(" [");
  if (!suffix) return action;
  const boundary = data.support[action][model].boundary;
  return `${action} ${suffix === "above]" ? ">" : "≤"} ${fmt(boundary)} ${units[model]}`;
}
