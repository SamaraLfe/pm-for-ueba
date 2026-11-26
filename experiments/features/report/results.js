function showDataset() {
  const titles = { train: "Обучение", calibration: "Калибровка", test: "Тест" };
  const rows = Object.entries(data.audit.splits).map(([key, split]) =>
    row([titles[key], fmt(split.cases), fmt(split.unique_events), fmt(split.marked_cases)]),
  );
  fill("data-table", table(["Выборка", "Трасс", "Уникальных обменов", "Размеченных трасс"], rows));
}

function showThresholds() {
  const rows = data.scopes.common.map((action) =>
    row([
      code(action),
      ...features.map((feature) => {
        const rule = data.support[action][feature];
        return `${fmt(rule.boundary)} ${units[feature]}<small>Трасс в ветвях ${rule.support.join(" / ")}</small>`;
      }),
    ]),
  );
  fill("thresholds", table(["Действие", ...features.map((feature) => modelNames[feature])], rows));
}

function showNetwork() {
  const method = byId("network-method").value;
  const image = byId("network-image");
  const diagram = modelResult(method).diagram;
  image.hidden = !diagram;
  if (diagram) image.src = diagram;
  image.alt = `Сеть Петри · ${modelNames[method]}`;
  image.classList.toggle("zoom", byId("zoom").checked);
}

function showDetection() {
  const rows = models.map((model) => {
    const { test, budget, threshold } = modelResult(model);
    return row([
      modelNames[model],
      fmt(test.average_precision),
      fmt(test.auroc),
      `${budget.TP} / ${budget.FP}`,
      fmt(threshold),
      `${test.TP} / ${test.FP}`,
    ]);
  });
  fill(
    "detection-table",
    table(
      [
        "Сеть или признак",
        "AP",
        "AUROC",
        "Верные / ложные при доле ложных до 2%",
        "Рабочий порог",
        "Верные / ложные при рабочем пороге",
      ],
      rows,
    ),
  );
  drawCurve();
}

const curveColors = {
  base: "#20262b",
  packets: "#005ea2",
  duration_ms: "#a23e00",
  mean_frame_bytes: "#007356",
};

function drawCurve() {
  const canvas = byId("detection-curve");
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const left = 40,
    right = width - 16,
    top = 14,
    bottom = height - 46;
  const positives = data.audit.splits.test.marked_cases;
  const limit = data.budgets[5];
  const x = (value) => left + ((right - left) * value) / limit;
  const y = (value) => bottom - ((bottom - top) * value) / positives;
  ctx.font = "12px Arial";
  ctx.strokeStyle = "#d8dde0";
  ctx.fillStyle = "#3c4a53";
  for (const value of [0, 12, 24, 36, 48]) {
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.stroke();
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText(value, left - 7, y(value));
  }
  for (const value of [0, data.budgets[1], data.budgets[2], limit]) {
    ctx.beginPath();
    ctx.moveTo(x(value), top);
    ctx.lineTo(x(value), bottom);
    ctx.stroke();
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(value, x(value), bottom + 6);
  }
  ctx.fillText("Число ложных тревог", (left + right) / 2, bottom + 25, right - left);
  for (const model of models) {
    ctx.strokeStyle = curveColors[model];
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(x(0), y(0));
    for (const [tp, fp] of modelResult(model).curve) {
      if (fp > limit) break;
      ctx.lineTo(x(fp), y(tp));
    }
    ctx.stroke();
  }
  fill(
    "curve-caption",
    "<span>По вертикали — число обнаруженных размеченных трасс.</span>" +
      models
        .map(
          (model) =>
            `<span data-series="${model}"><i style="background:${curveColors[model]}"></i>${modelNames[model]}</span>`,
        )
        .join(""),
  );
}

let scorePage = 0;

function showTraceScores() {
  const method = byId("score-method").value;
  const result = modelResult(method);
  const query = byId("score-search").value.trim();
  const filter = byId("score-filter").value;
  const key = modelKey(method);
  const cases = new Set(result.examples.map((item) => item.id));
  const rows = [];
  for (const item of data.windows) {
    if (!item.id.includes(query) || (filter === "marked" && !item.phases.length)) continue;
    const [score, alert, , fitness, unknown] = item.models[key];
    if (filter === "alerts" && !alert) continue;
    const inspect = cases.has(item.id)
      ? `<button type="button" data-trace="${item.id}">Разобрать</button>`
      : "—";
    rows.push(
      row([
        code(item.id),
        item.phases.length ? `Фазы ${item.phases.join(", ")}` : "Фон",
        item.steps,
        fmt(score),
        fmt(fitness),
        unknown,
        alert ? "Тревога" : "Без тревоги",
        inspect,
      ]),
    );
  }

  const size = 12;
  const last = Math.max(0, Math.ceil(rows.length / size) - 1);
  scorePage = Math.min(scorePage, last);
  const start = scorePage * size;
  byId("score-prev").disabled = scorePage === 0;
  byId("score-next").disabled = scorePage === last;
  fill(
    "score-page",
    rows.length
      ? `${start + 1}–${Math.min(rows.length, start + size)} из ${fmt(rows.length)}`
      : "Трассы не найдены",
  );
  fill(
    "score-table",
    table(
      [
        "Трасса",
        "Разметка",
        "Шагов",
        "Оценка аномальности",
        "Fitness",
        "Неизвестных меток",
        "Решение детектора",
        "Разбор",
      ],
      rows.slice(start, start + size),
    ),
  );
}

function showConclusions() {
  const base = modelResult("base");
  const packets = modelResult("packets");
  const duration = modelResult("duration_ms");
  const frame = modelResult("mean_frame_bytes");
  const marked = base.explanation.all.n;
  const shared = frame.explanation.shared;
  const sharedBase = frame.explanation.shared_base;
  const [packetChanges, durationChanges, frameChanges] = features.map(
    (model) => modelResult(model).explanation.operational.flag.marked,
  );
  fill(
    "overall-findings",
    "<h3>Обнаружение трасс</h3>" +
      `<p>При сопоставимой доле ложных тревог базовая сеть обнаружила ${base.budget.TP} из ${marked} размеченных трасс. ` +
      `Сети с числом пакетов, длительностью и средним размером кадра обнаружили ${packets.budget.TP}, ${duration.budget.TP} и ${frame.budget.TP} соответственно. ` +
      `Базовая сеть также получила наибольшую AP (${fmt(base.test.average_precision)}). Среди сетей с признаками наибольшая AP у длительности (${fmt(duration.test.average_precision)}).</p>` +
      `<p>При рабочих порогах длительность дала ${duration.test.TP} верных и ${duration.test.FP} ложных тревог против ${base.test.TP} и ${base.test.FP} у базовой сети. ` +
      `Сеть с числом пакетов обнаружила столько же размеченных трасс, сколько базовая (${packets.test.TP}), а число ложных тревог выросло до ${packets.test.FP}. ` +
      `Средний размер кадра увеличил число верных тревог до ${frame.test.TP} и ложных — до ${frame.test.FP}.</p>` +
      "<h3>Локализация расхождения</h3>" +
      `<p>Первое расхождение совпало с хотя бы одним размеченным шагом в ${base.explanation.all.hit_any} из ${marked} трасс у базовой сети. ` +
      `После уточнения меток число совпадений составило ${packets.explanation.all.hit_any} для числа пакетов, ${duration.explanation.all.hit_any} для длительности ` +
      `и ${frame.explanation.all.hit_any} для среднего размера кадра. На ${shared.n} размеченных трассах, которые при доле ложных тревог до 2% обнаружили обе сети, ` +
      `базовая сеть указала размеченный шаг в ${sharedBase.hit_any} случаях, сеть со средним размером кадра — в ${shared.hit_any}. ` +
      `Этот результат показывает, насколько точно модель указала место отклонения в последовательности.</p>` +
      "<h3>Вклад метки в решение о тревоге</h3>" +
      `<p>При рабочем пороге подстановка альтернативной категории сняла ${packetChanges.cross} из ${packetChanges.checked} проверенных верных тревог для числа пакетов ` +
      `и ${durationChanges.cross} из ${durationChanges.checked} для длительности. Для среднего размера кадра ни одна проверенная замена не снизила оценку в ${frameChanges.checked} верных тревогах. ` +
      `Поэтому признак, который помогает указать размеченный шаг, может иметь иной эффект при проверке решения о тревоге.</p>` +
      "<p><strong>Итог.</strong> На рассмотренном сценарии признаки улучшили локализацию размеченной активности. Длительность сократила число ложных тревог при рабочем пороге с потерей одного обнаружения. При доле ложных тревог до 2% ни одна сеть с признаком не превзошла базовую по числу обнаруженных трасс.</p>",
  );
}
