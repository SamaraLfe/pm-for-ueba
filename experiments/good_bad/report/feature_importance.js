{
  const { ranking, models, woe_selection: selection } = report.feature_importance;
  const label = get("iv-label");
  const feature = get("iv-feature");
  const labels = Object.keys(ranking);
  options(
    label,
    labels.map((name) => [name, name]),
  );
  if (labels.includes("in_UDP")) label.value = "in_UDP";

  function showCategories() {
    const row = ranking[label.value].find((entry) => entry.feature === feature.value);
    table(
      "iv-categories",
      [
        "Значение",
        "Размеченные шаги",
        "Фоновые шаги",
        "Доля среди размеченных",
        "Доля среди фоновых",
        "WoE",
        "Вклад в IV",
      ],
      row.categories.map((category) => [
        category.value,
        number(category.attack_steps),
        number(category.background_steps),
        percent(category.attack_share),
        percent(category.background_share),
        decimal(category.woe, 3),
        decimal(category.contribution, 4),
      ]),
    );
  }

  function showRanking() {
    const rows = ranking[label.value];
    options(
      feature,
      rows.map((row) => [row.feature, row.feature]),
    );
    table(
      "iv-ranking",
      ["Место", "Признак", "IV", "Число значений"],
      rows.map((row, i) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = row.feature;
        button.addEventListener("click", () => {
          feature.value = row.feature;
          showCategories();
        });
        return [i + 1, button, decimal(row.iv, 4), number(row.categories.length)];
      }),
    );
    showCategories();
  }

  label.addEventListener("change", showRanking);
  feature.addEventListener("change", showCategories);
  showRanking();

  get("woe-prefilter").hidden = !selection;
  if (selection) {
    const woeLabel = get("woe-label");
    options(
      woeLabel,
      labels.map((name) => [name, name]),
    );
    woeLabel.value = label.value;
    function showSelection() {
      table(
        "woe-selection",
        [
          "Место",
          "Признак",
          "Значение с наибольшим |WoE|",
          "WoE",
          "Размеченные шаги со значением",
          "Фоновые шаги со значением",
        ],
        selection[woeLabel.value].map((row, i) => [
          i + 1,
          row.feature,
          row.value,
          decimal(row.woe, 3),
          number(row.attack_steps),
          number(row.background_steps),
        ]),
      );
    }
    woeLabel.addEventListener("change", showSelection);
    showSelection();
  }

  const count = (row) => `${number(row.episodes)} / ${number(row.total_episodes)}`;
  const falseAlarms = (row) => `${number(row.FP)} (${percent(row.FPR)})`;
  const variants = [
    ["Джини, все признаки", models.gini],
    ...(models.woe_gini ? [["Отбор по WoE, выбор условий по Джини", models.woe_gini]] : []),
    ["Бинарный IV, все признаки", models.iv],
  ];
  table(
    "iv-comparison",
    [
      "Критерий",
      "Первое условие для in_UDP",
      "Эпизоды валидации",
      "Ложные тревоги на валидации",
      "Эпизоды теста",
      "Ложные тревоги на тесте",
      "Совпадения BadPN на тесте",
      "Локализованные эпизоды на тесте",
    ],
    variants.map(([name, row]) => {
      const root = row.trees.in_UDP;
      return [
        name,
        root.feature ? `${root.feature} = ${root.value}` : "Без расщепления",
        count(row.validation),
        falseAlarms(row.validation),
        count(row.test),
        falseAlarms(row.test),
        number(row.test_bad.matched),
        number(row.test_bad.localized),
      ];
    }),
  );
  if (models.woe_gini) {
    const baseline = models.gini.validation;
    const filtered = models.woe_gini.validation;
    get("iv-summary").textContent =
      "При отборе по WoE на валидации были выявлены атаки в " +
      count(filtered) +
      " эпизодов при " +
      falseAlarms(filtered) +
      " ложных тревогах. " +
      "При Джини со всеми признаками были выявлены атаки в " +
      count(baseline) +
      " эпизодов при " +
      falseAlarms(baseline) +
      " ложных тревогах. " +
      "При одинаковом лимите отсев признаков по WoE сократил и число ложных тревог, и охват эпизодов.";
  }
  get("iv-download").append(
    localLink("feature-importance.json", "Выгрузка рейтинга, условий деревьев и результатов"),
  );
}
