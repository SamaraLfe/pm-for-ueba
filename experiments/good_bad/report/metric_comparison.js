{
  const comparison = report.metric_comparison;
  const ambiguityNames = {
    baseline: "Без расщепления",
    entropy: "Энтропия",
    supported: "Энтропия с опорой",
    overlap: "Перекрытие классов",
  };
  const splitNames = { none: "—", gini: "Прирост Джини", entropy: "Прирост энтропии" };
  const count = (row) => `${number(row.episodes)} / ${number(row.total_episodes)}`;
  const alarm = (row) => `${number(row.FP)} (${percent(row.FPR)})`;
  const selected = comparison.rows[comparison.winner];
  const baseline = comparison.rows.find((row) => row.ambiguity === "baseline");
  const selectedRules = (row) => row.history.filter((round) => round.accepted);
  const name = (row) =>
    row.split === "none"
      ? ambiguityNames[row.ambiguity]
      : `${ambiguityNames[row.ambiguity]} и ${splitNames[row.split].toLowerCase()}`;
  const winners = comparison.rows.filter((row) => {
    const score = (item) =>
      [
        item.validation.good.episodes,
        item.validation.good.FP,
        item.validation.pair.episodes,
        item.validation.pair.FP,
        item.validation.good.TP,
        item.patterns.length,
      ].join("/");
    return score(row) === score(selected);
  });
  get("metric-winner").textContent =
    winners.length === 6
      ? "Во всех шести сочетаниях были выбраны одни и те же четыре условия для метки in_TCP. На валидации были выявлены атаки в " +
        count(selected.validation.good) +
        " эпизодов. На тесте были выявлены атаки в " +
        count(selected.test.good) +
        " эпизодов при " +
        alarm(selected.test.good) +
        " ложных тревогах. Для исходных меток эти показатели на тесте составили " +
        count(baseline.test.good) +
        " эпизодов и " +
        alarm(baseline.test.good) +
        " ложную тревогу. Преимущество отдельного сочетания критериев в этом поиске не было установлено."
      : "Лучший результат на валидации получен для сочетания «" + name(selected) + "».";
  table(
    "metric-table",
    [
      "Неоднозначность метки",
      "Разделение по атрибуту",
      "Принято условий",
      "Валидация GoodPN (эпизоды / ложные тревоги)",
      "Валидация с BadPN (эпизоды / ложные совпадения)",
      "Тест GoodPN (эпизоды / ложные тревоги)",
      "Тест с BadPN (эпизоды / ложные совпадения)",
      "Точность совпадений BadPN среди тревог",
      "Эпизоды при многошаговой BadPN",
    ],
    comparison.rows.map((row) => [
      ambiguityNames[row.ambiguity],
      splitNames[row.split],
      selectedRules(row).length,
      `${count(row.validation.good)} · ${alarm(row.validation.good)}`,
      `${count(row.validation.pair)} · ${alarm(row.validation.pair)}`,
      `${count(row.test.good)} · ${alarm(row.test.good)}`,
      `${count(row.test.pair)} · ${alarm(row.test.pair)}`,
      percent(row.test.bad_conditional.precision),
      count(row.test.multi),
    ]),
  );
  table(
    "metric-rules",
    [
      "Конфигурация",
      "Итерация",
      "Текущая метка",
      "Условие",
      "Прирост",
      "Фоновые шаги (условие выполнено / не выполнено)",
      "Валидация GoodPN (эпизоды / ложные тревоги)",
    ],
    comparison.rows.flatMap((row) =>
      selectedRules(row).map(({ round, accepted: item }) => [
        name(row),
        round,
        item.rule.parent,
        `${item.rule.attribute} = ${item.rule.value}`,
        decimal(item.gain, 5),
        item.background.join(" / "),
        `${count(item.good)} · ${alarm(item.good)}`,
      ]),
    ),
  );
  get("metric-download").replaceChildren(
    localLink("metrics-comparison.json", "Результаты всех кандидатов и варианты BadPN в JSON"),
  );
}
