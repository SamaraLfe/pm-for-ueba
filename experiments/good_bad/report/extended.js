{
  const study = report.extended;
  const control = study.ablation;
  const coverage = (row) => `${number(row.episodes)} / ${number(row.total_episodes)}`;
  const alarm = (row) => `${number(row.FP)} (${percent(row.FPR)})`;
  const labelNames = {
    original: "Исходные метки",
    tree: "Деревья Джини",
    greedy: "Жадное расщепление",
  };
  table(
    "extended-ablation",
    [
      "Метки",
      "Шум",
      "Валидация: эпизоды",
      "Валидация: ложные тревоги",
      "Тест: эпизоды",
      "Тест: ложные тревоги",
      "Тест: средний fitness фона",
    ],
    control.ablation.map((row) => [
      labelNames[row.labels],
      decimal(row.noise, 2) + (row.tuned ? " ★" : ""),
      coverage(row.validation),
      alarm(row.validation),
      coverage(row.test),
      alarm(row.test),
      decimal(row.test.normal_fitness, 4),
    ]),
  );
  table(
    "extended-search",
    [
      "Сохранено цепочек",
      "Оценок по раундам",
      "Число принятых условий",
      "Валидация: эпизоды / ложные тревоги",
      "Тест: эпизоды / ложные тревоги",
      "Локализовано BadPN на тесте",
    ],
    study.search.rows.map((row) => [
      row.width,
      row.evaluations.join(" / "),
      row.rules.length,
      `${coverage(row.validation)} · ${alarm(row.validation)}`,
      `${coverage(row.test)} · ${alarm(row.test)}`,
      number(row.evidence.localized),
    ]),
  );
  const geometries = ["traces-60-0", "traces-300-0", "traces-600-0", "traces-300-1"].map(
    (key) => study[key],
  );
  const common = new Set(
    geometries[0].test_episode_ids.filter((id) =>
      geometries.every((row) => row.test_episode_ids.includes(id)),
    ),
  );
  table(
    "extended-operating-points",
    [
      "Представление",
      "Лимит на валидации",
      "Валидация: эпизоды",
      "Валидация: ложные тревоги",
      "Тест: общий набор эпизодов",
      "Тест: ложные тревоги",
    ],
    geometries.flatMap((row) =>
      (row.operating_points || []).map((point) => [
        `${row.window_seconds / 60} мин${row.group_service ? ", с учётом сервиса" : ""}`,
        percent(point.budget),
        coverage(point.validation),
        alarm(point.validation),
        `${point.test_detected_ids.filter((id) => common.has(id)).length} / ${common.size}`,
        alarm(point.test),
      ]),
    ),
  );
  table(
    "extended-geometry",
    [
      "Окно, мин",
      "Объединение записей",
      "Тестовые трассы",
      "Медиана шагов",
      "Валидация: эпизоды / ложные тревоги",
      "Тест: эпизоды",
      "Тест: общий набор эпизодов",
      "Тест: ложные тревоги",
      "Локализовано многошаговой BadPN",
    ],
    geometries.map((row) => [
      row.window_seconds / 60,
      row.group_service ? "Направление, протокол, группа сервиса" : "Направление и протокол",
      number(row.audit.test.cases),
      row.audit.test.median_steps,
      `${coverage(row.validation)} · ${alarm(row.validation)}`,
      coverage(row.test),
      `${row.test_detected_ids.filter((id) => common.has(id)).length} / ${common.size}`,
      alarm(row.test),
      number(row.evidence.localized_multi),
    ]),
  );
  const holdoutTotals = {
    test_episodes: 0,
    seen: { detected: 0, matched: 0, localized: 0 },
    held_out: { detected: 0, matched: 0, localized: 0 },
  };
  for (const row of control.holdout) {
    holdoutTotals.test_episodes += row.test_episodes;
    for (const mode of ["seen", "held_out"]) {
      for (const key of ["detected", "matched", "localized"])
        holdoutTotals[mode][key] += row[mode][key];
    }
  }
  const transfer = (metrics) =>
    [metrics.detected, metrics.matched, metrics.localized].map(number).join(" / ");
  table(
    "extended-holdout",
    [
      "Тип по разметке",
      "Семейство",
      "Эпизоды в тесте",
      "Исключено учебных эпизодов типа",
      "Тип виден в обучении: выявлено / совпало / локализовано",
      "Тип исключён: выявлено / совпало / локализовано",
      "Ложные тревоги на тесте: тип виден / исключён",
    ],
    [
      ...control.holdout.map((row) => [
        row.name,
        row.family.toUpperCase(),
        row.test_episodes,
        row.training_episodes_removed,
        transfer(row.seen),
        transfer(row.held_out),
        `${percent(row.seen.FPR)} / ${percent(row.held_out.FPR)}`,
      ]),
      [
        "Всего",
        "—",
        holdoutTotals.test_episodes,
        "—",
        transfer(holdoutTotals.seen),
        transfer(holdoutTotals.held_out),
        "—",
      ],
    ],
  );
  const badLabels = {
    existing: "Исходная BadPN",
    global: "Общая с локализованной поддержкой",
    families: "По семействам",
  };
  table(
    "extended-bad",
    [
      "Подход",
      "Сетей / фрагментов / переходов",
      "Валидация: локализовано / ложные совпадения",
      "Тест: совпавшие эпизоды",
      "Тест: локализовано",
      "Тест: локализовано многошаговыми фрагментами",
      "Тест: ложные совпадения",
      "Локализовано по семействам",
    ],
    Object.entries(control.diagnostics.selected).map(([name, index]) => {
      const row = control.diagnostics.rows[index];
      const nets = Object.values(row.networks);
      const transitions = nets.reduce((count, net) => count + net.visible + net.silent, 0);
      return [
        badLabels[name],
        `${nets.length} / ${row.patterns} / ${transitions}`,
        `${row.validation.localized} / ${alarm(row.validation.pair)}`,
        row.test.matched,
        row.test.localized,
        row.test.localized_multi,
        alarm(row.test.pair),
        Object.entries(row.test_by_family)
          .map(([family, count]) => `${family.toUpperCase()} ${count}`)
          .join(", ") || "—",
      ];
    }),
  );
  const days = { wednesday: "Среда", thursday: "Четверг", friday: "Пятница" };
  table(
    "extended-rolling",
    ["День валидации", "Метки", "Эпизоды", "Ложные тревоги", "Средний fitness фона"],
    control.rolling.flatMap((row) =>
      Object.entries(row.results).map(([name, result]) => [
        days[row.day],
        labelNames[name],
        coverage(result),
        alarm(result),
        decimal(result.normal_fitness, 4),
      ]),
    ),
  );
  const baseline = control.ablation.find((row) => row.labels === "original" && row.noise === 0.2);
  const tree = control.ablation.find((row) => row.labels === "tree" && row.noise === 0.2);
  const [single, wider] = study.search.rows;
  const baseBad = control.diagnostics.rows[control.diagnostics.selected.existing].test;
  const familyBad = control.diagnostics.rows[control.diagnostics.selected.families]?.test;
  const service = study["traces-300-1"];
  const observations = [
    "При одинаковом числе оценок GoodPN расширение поиска с одной до трёх цепочек увеличило число обнаруженных тестовых эпизодов с " +
      single.test.episodes +
      " до " +
      wider.test.episodes +
      ". Число эпизодов с локализованным совпадением BadPN снизилось с " +
      single.evidence.localized +
      " до " +
      wider.evidence.localized +
      ".",
    "При объединении записей с учётом группы сервиса атаки были выявлены в " +
      service.test.episodes +
      " эпизодов при доле ложных тревог " +
      percent(service.test.FPR) +
      ". Для исходной агрегации эти показатели составили " +
      tree.test.episodes +
      " и " +
      percent(tree.test.FPR) +
      " соответственно.",
    "При поочерёдном исключении типов атак из обучения число обнаруженных эпизодов снизилось с " +
      holdoutTotals.seen.detected +
      " до " +
      holdoutTotals.held_out.detected +
      " из " +
      holdoutTotals.test_episodes +
      ".",
    "С общей BadPN были локализованы атаки в " +
      baseBad.localized +
      " эпизод при " +
      baseBad.pair.FP +
      " ложном совпадении. С сетями по семействам были локализованы атаки в " +
      familyBad.localized +
      " эпизодов. Число ложных совпадений составило " +
      familyBad.pair.FP +
      ".",
  ];
  get("extended-findings").replaceChildren(
    ...observations.map((text) => {
      const item = document.createElement("li");
      item.textContent = text;
      return item;
    }),
  );
  const files = [
    ["ablation", "Контрольные сравнения, перенос и локализация"],
    ["search", "Ширина поиска"],
    ["traces-60-0", "Окно 1 мин"],
    ["traces-300-0", "Окно 5 мин"],
    ["traces-600-0", "Окно 10 мин"],
    ["traces-300-1", "Окно 5 мин с учётом сервиса"],
  ];
  get("extended-downloads").replaceChildren(
    ...files.flatMap(([key, title], index) => [
      ...(index ? [" · "] : []),
      localLink(`extended-${key}.json`, title),
    ]),
  );
}
