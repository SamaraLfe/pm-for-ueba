"use strict";

const report = JSON.parse(document.querySelector("#experiment-data").textContent);
const stats = report.stats;
const versions = { baseline: "Исходные метки", refined: "После расщепления" };
const kinds = { good: "GoodPN", bad: "BadPN" };
const get = (id) => document.getElementById(id);
const quantity = new Intl.NumberFormat("ru-RU");
const number = (value) => (value == null ? "—" : quantity.format(value));
const decimal = (value, digits = 3) =>
  value == null
    ? "—"
    : new Intl.NumberFormat("ru-RU", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(value);
const percent = (value) => (value == null ? "—" : `${decimal(value * 100, 2)}%`);
const outcome = (value) => (value ? "Тревога" : "Без тревоги");

function options(select, choices) {
  select.replaceChildren(...choices.map(([value, name]) => new Option(name, value)));
}

function table(id, headers, rows, label) {
  const target = get(id);
  if (label) target.setAttribute("aria-label", label);
  const head = document.createElement("thead");
  const header = head.insertRow();
  for (const text of headers) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = text;
    header.append(th);
  }
  const body = document.createElement("tbody");
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  target.replaceChildren(head, body);
  return body;
}

const zoom = { model: 100, trace: 100 };

function showNetwork(stage, key, diagrams = report.diagrams) {
  const range = document.createRange();
  const svg = range.createContextualFragment(diagrams[key]).firstElementChild;
  for (const element of svg.querySelectorAll("[id]")) element.removeAttribute("id");
  svg.removeAttribute("width");
  svg.removeAttribute("height");
  stage.replaceChildren(svg);
}

function resizeNetwork(area, amount) {
  if (amount === 0) zoom[area] = 100;
  else if (amount != null) zoom[area] = Math.min(350, Math.max(75, zoom[area] + amount));
  const viewport = get(`${area}-network`);
  const diagram = viewport.querySelector("svg");
  if (!diagram) return;
  const { width, height } = diagram.viewBox.baseVal;
  const usableHeight = parseFloat(getComputedStyle(viewport).maxHeight) - 24;
  const fitted = Math.min(viewport.clientWidth, (usableHeight * width) / height + 20);
  viewport.firstElementChild.style.width = `${Math.floor((fitted * zoom[area]) / 100)}px`;
}

function localLink(file, text, links = report.links) {
  const link = document.createElement("a");
  link.href = links[file];
  link.download = file;
  link.textContent = text;
  return link;
}
