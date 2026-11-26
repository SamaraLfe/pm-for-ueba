function showExplanationTables() {
  const location = models.map((method) => {
    const result = modelResult(method);
    const { all, shared, shared_base: reference } = result.explanation;
    const common =
      method === "base" ? "—" : `${reference.hit_any} → ${shared.hit_any} из ${shared.n}`;
    return row([
      modelNames[method],
      `${all.localized} из ${all.n}`,
      result.unknown,
      all.hit_first,
      all.hit_any,
      common,
    ]);
  });
  fill(
    "localization-table",
    table(
      [
        "Сеть или признак",
        "Найдено первое расхождение",
        "Неопределённо",
        "Совпало с первым размеченным шагом",
        "Совпало с любым размеченным шагом",
        "Совпадения на общих верных тревогах (базовая → уточнённая сеть)",
      ],
      location,
    ),
  );

  const flag = byId("trace-mode").value === "budget" ? "flag2" : "flag";
  const changes = features.flatMap((method) => {
    const groups = modelResult(method).explanation.operational[flag];
    return [
      ["marked", "Верная"],
      ["background", "Ложная"],
    ].map(([key, label]) => {
      const outcome = groups[key];
      return row([
        modelNames[method],
        label,
        outcome.alerts,
        outcome.eligible,
        outcome.checked,
        outcome.drops,
        outcome.cross,
      ]);
    });
  });
  const mode = flag === "flag" ? "Рабочий порог" : "До 17 ложных тревог";
  fill(
    "attribution-table",
    table(
      [
        "Признак",
        "Тип тревоги",
        `Тревог (${mode.toLowerCase()})`,
        "Доступна замена",
        "Оценка воспроизведена",
        "Оценка снизилась",
        "Тревога снята",
      ],
      changes,
    ),
  );
}

function traceAlerts(item) {
  return byId("trace-mode").value === "budget" ? item.model.flag2 : item.model.flag;
}

function traceDecision(item) {
  const marked = item.marked_steps.length > 0;
  if (traceAlerts(item)) return marked ? "Верное срабатывание" : "Ложное срабатывание";
  return marked ? "Пропущенная размеченная трасса" : "Фоновая трасса без тревоги";
}

function selectTraceExamples(cases) {
  const alerts = (item) => Number(item.model.flag) + Number(item.model.flag2);
  const marked = (item) => item.marked_steps.length > 0;
  const ranked = [...cases].sort(
    (a, b) =>
      alerts(b) - alerts(a) ||
      Number(marked(b)) - Number(marked(a)) ||
      a.steps.length - b.steps.length ||
      a.id.localeCompare(b.id),
  );
  const examples = [];
  const used = new Set();

  function pick(title, matches) {
    const item = ranked.find((candidate) => !used.has(candidate.id) && matches(candidate));
    if (!item) return;
    used.add(item.id);
    examples.push({ ...item, title });
  }

  pick(
    "Расхождение на размеченном шаге",
    (item) => item.model.fail > 1 && alerts(item) && item.marked_steps.includes(item.model.fail),
  );
  pick("На этом шаге доступна другая категория", ({ model }) => {
    if (model.fail <= 1 || !model.before_fail) return false;
    const label = model.labels[model.fail - 1];
    const action = label.split(" [")[0];
    return (
      label.includes(" [") &&
      model.before_fail.some((available) => available.startsWith(`${action} [`))
    );
  });
  pick(
    "Замена метки меняет решение",
    ({ model }) => model.fail !== 1 && (model.cross || model.cross2),
  );
  pick(
    "Расхождение в фоновой трассе",
    (item) => item.model.fail > 1 && !marked(item) && alerts(item),
  );
  pick("", (item) => item.model.fail !== 1 && marked(item) && !alerts(item));
  const refinedFirst = cases.some(
    ({ model }) => model.fail === 1 && model.labels[0].includes(" ["),
  );
  pick(
    "Расхождение на первом шаге",
    ({ model }) => model.fail === 1 && (!refinedFirst || model.labels[0].includes(" [")),
  );
  return examples;
}

// Сохраняем выбранную трассу при смене модели, если она доступна в новой выборке.
function refreshTraceCases(preferred = byId("trace-id").value) {
  const method = byId("trace-method").value;
  const { examples } = modelResult(method);
  fill(
    "trace-id",
    examples
      .map((item) => {
        const title = [traceDecision(item), item.title, item.id].filter(Boolean).join(" · ");
        return `<option value="${item.id}"${item.id === preferred ? " selected" : ""}>${title}</option>`;
      })
      .join(""),
  );
  byId("trace-id").disabled = examples.length === 0;
  showTrace();
}

function divergenceDetails(item, method) {
  const { model } = item;
  const heading = "<h3>Где возникло расхождение</h3>";
  if (model.status === "unknown")
    return (
      heading +
      "<p>Проверка достигла предела перебора состояний. Позиция расхождения не определена.</p>"
    );
  if (!model.fail)
    return (
      heading +
      "<p>Сеть выполнила все шаги. Оценка детектора также учитывает остаток токенов после завершения трассы.</p>"
    );

  const index = model.fail - 1;
  const rawLabel = model.labels[index];
  const label = code(actionLabel(rawLabel, method));
  const [action, start, end, , values] = item.steps[index];
  const position = start === end ? `обмен № ${start}` : `обмены № ${start}–${end}`;
  const previous =
    index > 0
      ? ` после шага ${index} (${code(actionLabel(model.labels[index - 1], method))})`
      : " в начале трассы";
  const reason =
    model.fail_reason === "unseen_label"
      ? "Метка отсутствует в сети."
      : "Метка есть в сети, но переход с этой меткой на данном месте недоступен.";
  const location =
    heading +
    `<p><strong>Шаг ${model.fail}</strong> (${position}) с меткой ${label}${previous}. ${reason}</p>`;
  if (!rawLabel.includes(" [")) {
    return (
      location +
      "<p>На этом шаге использована исходная метка действия без уточнения по признаку.</p>"
    );
  }

  const name = modelNames[method].toLowerCase();
  const value = values[features.indexOf(method)];
  const unit = units[method];
  const boundary = data.support[action][method].boundary;
  const relation = value > boundary ? "выше" : "не выше";
  const feature =
    `<p><strong>Признак шага — ${name}.</strong> Максимум по обменам шага составил ${fmt(value)} ${unit} ` +
    `и оказался ${relation} границы ${fmt(boundary)} ${unit} для действия ${code(action)}.</p>`;
  if (!model.before_fail) return location + feature;

  const suffix = value > boundary ? "at_or_below" : "above";
  const alternative = `${action} [${suffix}]`;
  const alternativeLabel = code(actionLabel(alternative, method));
  const allowed = model.before_fail.includes(alternative);
  const availability = allowed ? "была доступна" : "также была недоступна";
  return (
    location +
    feature +
    `<p>На этом месте другая категория того же действия, ${alternativeLabel}, ${availability}.</p>`
  );
}

function replacementDetails(item, method, threshold) {
  const { model } = item;
  if (method === "base") return "";
  const heading = "<h3>Как метка повлияла на оценку и тревогу</h3>";
  if (model.verified == null)
    return heading + "<p>В сети нет альтернативных меток для действий этой трассы.</p>";
  if (!model.verified)
    return (
      heading +
      "<p>При повторной проверке исходная оценка не воспроизвелась. Влияние замены определить не удалось.</p>"
    );

  const firstChange = model.changes.find((change) => change.step === model.fail);
  const alarm = traceAlerts(item);
  const tolerance = byId("trace-mode").value === "budget" ? 0 : 1e-12;
  function explainChange(change) {
    const alternateAlarm = change.after > threshold + tolerance;
    const outcome =
      alarm === alternateAlarm
        ? alarm
          ? "Тревога сохранилась."
          : "Обе оценки остались без тревоги."
        : alarm
          ? "При повторном расчёте тревога исчезла."
          : "При повторном расчёте возникла тревога.";
    const alternative = code(actionLabel(change.label, method));
    return `Подставлена метка ${alternative}. Оценка всей трассы — ${fmt(model.score)} → ${fmt(change.after)}. ${outcome}`;
  }

  let details = heading;
  if (firstChange) {
    details += `<p><strong>Шаг ${firstChange.step}, первое расхождение.</strong> ${explainChange(firstChange)}</p>`;
  }
  if (model.best && model.best.step !== firstChange?.step) {
    const index = model.best.step - 1;
    const original = code(actionLabel(model.labels[index], method));
    details += `<p><strong>Шаг ${model.best.step}, наибольшее снижение.</strong> Исходная метка ${original}. ${explainChange(model.best)}</p>`;
  } else if (!model.best && !firstChange) {
    details += "<p>Проверенные замены не снизили оценку трассы.</p>";
  }
  return details;
}

function showTraceNetwork(model, method) {
  const figure = byId("trace-figure");
  const container = byId("trace-network");
  const { diagram, known } = modelResult(method);
  figure.hidden = !diagram;
  if (!diagram) return;

  const svgText = atob(diagram.split(",")[1]);
  const svgDocument = new DOMParser().parseFromString(svgText, "image/svg+xml");
  const svg = document.importNode(svgDocument.documentElement, true);
  if (svg.localName !== "svg") {
    figure.hidden = true;
    return;
  }
  const fullView = svg.getAttribute("viewBox");
  svg.setAttribute("role", "img");
  svg.setAttribute(
    "aria-label",
    `Сеть Петри, ${modelNames[method]}. Подсвечены переходы выбранной трассы.`,
  );
  container.replaceChildren(svg);

  const failed = model.fail ? model.labels[model.fail - 1] : null;
  const previous = model.fail
    ? model.labels[model.fail - 2]
    : model.status === "accept"
      ? model.labels.at(-1)
      : null;
  const available = new Set(model.before_fail ?? []);
  const transitions = new Map();
  for (const node of svg.querySelectorAll("g.node")) {
    const text = node.querySelector("text");
    const label = text?.textContent.trim();
    if (!label || !known.has(label)) continue;
    if (!transitions.has(label)) transitions.set(label, []);
    transitions.get(label).push(node);
    text.textContent = actionLabel(label, method);
    const shape = node.querySelector("polygon");
    const innerWidth = shape ? shape.getBBox().width - 16 : 0;
    if (innerWidth > 0 && text.getComputedTextLength() > innerWidth) {
      text.setAttribute("textLength", innerWidth);
      text.setAttribute("lengthAdjust", "spacingAndGlyphs");
    }
    node.classList.toggle("previous-transition", label === previous);
    node.classList.toggle("failed-transition", label === failed);
    node.classList.toggle("available-transition", available.has(label));
  }

  const expected = [...available].find(
    (label) => failed && label.split(" [")[0] === failed.split(" [")[0],
  );
  const choices = [
    ["Расхождение", failed],
    ["Предыдущий шаг", model.fail ? previous : null],
    ["Другая категория", expected],
    ["Доступный переход", expected ? null : [...available].find((label) => label !== previous)],
    ["Последний шаг трассы", model.status === "accept" ? previous : null],
  ].filter(([, label]) => transitions.has(label));
  const controls = byId("trace-network-controls");
  controls.replaceChildren();
  function focusTransition(label) {
    svg.setAttribute("viewBox", fullView);
    for (const node of svg.querySelectorAll(".focus-transition"))
      node.classList.remove("focus-transition");
    for (const button of controls.children)
      button.setAttribute("aria-pressed", String(button.dataset.label === (label ?? "")));
    if (!label) return;
    const node = transitions.get(label)[0];
    node.classList.add("focus-transition");
    const bounds = node.getBBox();
    const transform = svg.getScreenCTM().inverse().multiply(node.getScreenCTM());
    const center = new DOMPoint(
      bounds.x + bounds.width / 2,
      bounds.y + bounds.height / 2,
    ).matrixTransform(transform);
    const viewWidth = Math.max(bounds.width + 190, Math.min(700, container.clientWidth));
    const viewHeight = (viewWidth * svg.clientHeight) / container.clientWidth;
    svg.setAttribute(
      "viewBox",
      `${center.x - viewWidth / 2} ${center.y - viewHeight / 2} ${viewWidth} ${viewHeight}`,
    );
  }
  for (const [text, label] of [...choices, ["Вся сеть", null]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.dataset.label = label ?? "";
    button.addEventListener("click", () => focusTransition(label));
    controls.append(button);
  }
  focusTransition(choices[0]?.[1]);
  const captions = [];
  if (previous)
    captions.push(
      `<span class="trace-key previous">${model.fail ? "Метка предыдущего шага" : "Метка последнего шага"}</span>`,
    );
  if (available.size)
    captions.push(
      '<span class="trace-key available">Переходы, доступные перед расхождением</span>',
    );
  if (transitions.has(failed))
    captions.push('<span class="trace-key failed">Наблюдаемый, но недоступный переход</span>');
  if (failed && !transitions.has(failed)) {
    captions.push(
      `<span class="trace-absent">В сети отсутствует переход для шага ${model.fail} с меткой ${code(actionLabel(failed, method))}.</span>`,
    );
  }
  fill("trace-network-caption", captions.join(""));
}

function showTrace() {
  const method = byId("trace-method").value;
  const result = modelResult(method);
  const item = result.examples.find((row) => row.id === byId("trace-id").value);
  if (!item) {
    fill("trace-summary", "<p>Для выбранной сети нет отобранных трасс.</p>");
    byId("trace-figure").hidden = true;
    return;
  }
  const model = item.model;
  const threshold = byId("trace-mode").value === "budget" ? result.budget.cutoff : result.threshold;
  fill(
    "trace-summary",
    `<div class="panel trace-explanation"><div><p><strong>${traceDecision(item)}.</strong> ` +
      `Трасса ${code(item.id)} · ${item.steps.length} шагов · ${fmt(item.records)} обменов. ` +
      `Оценка ${fmt(model.score)} при пороге ${fmt(threshold)}.</p></div>` +
      `<div>${divergenceDetails(item, method)}</div>` +
      (method === "base" ? "" : `<div>${replacementDetails(item, method, threshold)}</div>`) +
      "</div>",
  );
  showTraceNetwork(model, method);
}
