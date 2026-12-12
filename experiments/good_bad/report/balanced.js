if (report.balanced) {
  const balanced = report.balanced;
  const bTest = balanced.test;
  const bFit = balanced.fitted;
  const bSelected = balanced.selected;
  const bExamples = bTest.examples;
  const bFamilies = { dos: "DoS", probe: "Разведка", r2l: "R2L", u2r: "U2R" };
  const bFamilyDescriptions = {
    dos: "Отказ в обслуживании. Нарушение работы узла или сетевого сервиса.",
    probe: "Разведка сети. Обнаружение узлов, открытых портов или доступных сервисов.",
    r2l: "Remote to Local. Получение локального доступа к узлу удалённым пользователем.",
    u2r: "User to Root. Получение привилегий администратора после входа с обычными правами.",
  };
  const bOutcomes = {
    confirmed_multi: "Многошаговое совпадение",
    confirmed_single: "Одношаговое совпадение",
    unexplained: "Отклонение без совпадения",
    missed: "Трасса принята GoodPN",
  };
  const bStrategies = { empty: "Без фрагментов", multi: "2–4 шага", mixed: "1–4 шага" };
  const bReplayStates = {
    match: "Переход разрешён",
    blocked: "Переход не разрешён",
    unseen: "Метка отсутствует в сети",
    after: "Шаг после первого расхождения",
    unknown: "Предел поиска",
  };
  const bEndStates = { accept: "достигнута", reject: "недостижима", unknown: "предел поиска" };

  const bRate = (row) => number(row.FP) + " (" + percent(row.FPR) + ")";
  const bCovered = (row) => number(row.episodes) + " / " + number(row.total_episodes);
  const valid = bSelected.validation;
  get("balanced-summary").textContent =
    "В выбранной конфигурации в дереве последовательно проверялось до четырёх условий для уточнения метки каждого шага. " +
    "При каждом разделении в каждой из двух групп требовалось не менее 16 фоновых шагов. " +
    "Параметр фильтрации шума был равен 0,2. Тревога регистрировалась при fitness ниже " +
    decimal(valid.cutoff, 6) +
    ". На валидации с этой конфигурацией были выявлены атаки в " +
    valid.episodes +
    " из " +
    valid.total_episodes +
    " эпизодов. Ложная тревога возникла в " +
    number(valid.FP) +
    " из " +
    number(valid.FP + valid.TN) +
    " фоновых трасс (" +
    percent(valid.FPR) +
    ").";
  table(
    "balanced-choices",
    [
      "Допустимая доля на валидации",
      "Калибровка",
      "Метки",
      "Эпизоды валидации",
      "Ложные тревоги валидации",
      "Эпизоды теста",
      "Ложные тревоги теста",
      "Выбор",
    ],
    balanced.good_choices.map((row) => [
      percent(row.budget),
      row.rule || "Общий порог",
      row.name.replace("Три прежних расщепления", "Три условия"),
      bCovered(row.validation),
      bRate(row.validation),
      bCovered(row.test),
      bRate(row.test),
      row.key === bSelected.key ? "Основная конфигурация" : "Альтернатива",
    ]),
  );

  const bLabel = (label) => (balanced.label_conditions[label] || [label]).join(" · ");
  const bFamily = (family) => bFamilies[family] || family;
  table(
    "attack-taxonomy",
    ["Семейство", "Цель атаки", "Эпизоды в тесте", "Типы по разметке (число эпизодов)"],
    bTest.families.map((row) => [
      bFamily(row.family),
      bFamilyDescriptions[row.family],
      number(row.total),
      Object.entries(balanced.taxonomy?.[row.family] || {})
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([name, count]) => `${name} (${count})`)
        .join(", ") || "—",
    ]),
  );
  const auditedSplits = balanced.split_audit || [];
  table(
    "split-candidates",
    [
      "Условие",
      "Прирост Джини",
      "Доля размеченных при выполнении",
      "Доля фоновых при выполнении",
      "Фоновые шаги (да / нет)",
      "Решение",
    ],
    auditedSplits
      .slice(0, 5)
      .map((row, i) => [
        `${row.feature} = ${row.value}`,
        decimal(row.gain, 5),
        percent(row.attack_share),
        percent(row.background_share),
        `${row.background_yes} / ${row.background_no}`,
        i === 0 ? "Выбрано" : "Меньший прирост",
      ]),
  );
  get("balanced-features").textContent = balanced.features.join(", ") + ".";
  const firstPattern = bFit.patterns.find((row) => row.sequence.length === 1);
  if (firstPattern) {
    const [label, ...conditions] = balanced.label_conditions[firstPattern.sequence[0]];
    get("balanced-split-example").textContent =
      "Пример из выбранной BadPN. Шаг " +
      label +
      " был отнесён к соответствующему участку трассы при выполнении всех условий — " +
      conditions.join(" и ") +
      ". Такой шаг наблюдался в " +
      number(firstPattern.episodes) +
      " обучающих эпизодах.";
  }
  table(
    "balanced-partitions",
    ["Выборка", "Период", "Трассы", "Размеченные трассы", "Эпизоды"],
    [
      ["train", "Обучение", "Неделя 1, пн–ср"],
      ["validation", "Валидация", "Неделя 1, чт–пт"],
      ["test", "Тест", "Неделя 2"],
    ].map(([key, title, days]) => {
      const row = balanced.partitions[key];
      return [title, days, number(row.cases), number(row.marked), number(row.incidents)];
    }),
  );
  table(
    "balanced-rules",
    ["Исходная метка", "Предшествующие условия", "Условие последнего расщепления"],
    Object.values(balanced.label_conditions).map(([label, ...conditions]) => [
      label,
      conditions.slice(0, -1).join(" и ") || "—",
      conditions.at(-1),
    ]),
  );

  const bNet = (kind, key) => {
    const stage = get("balanced-" + kind + "-network").firstElementChild;
    const caption = get("balanced-" + kind + "-links");
    if (!report.diagrams[key]) {
      stage.replaceChildren();
      caption.textContent = "Для данной группы сеть не построена.";
      return;
    }
    showNetwork(stage, key);
    resizeNetwork("balanced-" + kind, 0);
    const enlarge = document.createElement("button");
    enlarge.type = "button";
    enlarge.textContent = "Увеличить";
    enlarge.addEventListener("click", () => resizeNetwork("balanced-" + kind, 25));
    const fit = document.createElement("button");
    fit.type = "button";
    fit.textContent = "Вписать";
    fit.addEventListener("click", () => resizeNetwork("balanced-" + kind, 0));
    caption.replaceChildren(
      localLink(key + ".pnml", "Скачать PNML"),
      " · ",
      localLink(key + ".svg", "Скачать SVG"),
      " ",
      enlarge,
      " ",
      fit,
    );
  };
  bNet("good", "balanced_good");
  options(get("balanced-network-kind"), [
    ["balanced_bad", "Все фрагменты"],
    ...Object.entries(bTest.family_networks).map(([family, row]) => [
      "balanced_bad_" + family,
      bFamily(family) + " · " + number(row.patterns) + " фрагментов",
    ]),
  ]);
  const bShowBad = () => bNet("bad", get("balanced-network-kind").value);
  get("balanced-network-kind").addEventListener("change", bShowBad);
  bShowBad();
  get("balanced-bad-summary").textContent =
    "На обучении тревоги GoodPN были зарегистрированы на " +
    bFit.train_marked +
    " размеченных и " +
    bFit.train_background +
    " фоновых трассах. Критериям отбора соответствовал " +
    bFit.eligible_patterns +
    " участок трассы. В итоговую BadPN были включены " +
    bFit.patterns.length +
    " последовательностей. В сети были построены " +
    bTest.bad_size.visible +
    " переходов с метками шагов и " +
    bTest.bad_size.silent +
    " скрытых перехода без наблюдаемых шагов.";
  table(
    "balanced-bad-choices",
    [
      "Разрешённая длина участка",
      "Лимит числа последовательностей",
      "Последовательностей включено в BadPN",
      "Эпизоды с тревогой и совпадением",
      "Ложные тревоги с совпадением",
      "Решение",
    ],
    bFit.bad_choices.map((row) => [
      bStrategies[row.strategy],
      number(row.budget),
      number(row.patterns),
      bCovered(row.pair),
      bRate(row.pair),
      row.strategy === bFit.strategy && row.budget === bFit.budget ? "Выбран" : "—",
    ]),
  );
  table(
    "balanced-patterns",
    ["№", "Последовательность меток", "Эпизоды в обучении", "Семейства"],
    bFit.patterns.map((row, i) => [
      i + 1,
      row.sequence.map(bLabel).join(" → "),
      row.episodes,
      Object.entries(row.families)
        .map(([family, count]) => bFamily(family) + ": " + count)
        .join(", "),
    ]),
  );
  table(
    "balanced-test",
    [
      "Условие",
      "Обнаруженные эпизоды",
      "Отклонённые размеченные трассы",
      "Ложные тревоги",
      "Доля ложных тревог",
    ],
    [
      ["GoodPN", bTest.good],
      ["GoodPN и BadPN", bTest.pair],
      ["GoodPN и многошаговый фрагмент", bTest.multi_control],
      ["GoodPN и одношаговый фрагмент", bTest.single],
    ].map(([label, row]) => [
      label,
      bCovered(row),
      number(row.TP) + " / " + number(row.TP + row.FN),
      number(row.FP),
      percent(row.FPR),
    ]),
  );
  table(
    "balanced-family",
    [
      "Семейство",
      "Всего эпизодов",
      "Выявлено GoodPN",
      "Совпадение BadPN",
      "Совпадение с фрагментом того же семейства",
    ],
    bTest.families.map((row) => [
      bFamily(row.family),
      row.total,
      row.good,
      row.pair,
      row.family_pattern,
    ]),
  );
  const { ablation: controls, diagnostics: diagnostic } = report.extended.ablation;
  const methods = {
    original: "Исходные метки",
    greedy: "Жадное расщепление",
    tree: "Деревья Джини",
  };
  table(
    "balanced-controls",
    [
      "Представление",
      "Валидация, эпизоды",
      "Тест, эпизоды",
      "Охват эпизодов",
      "Ложные тревоги",
      "Полнота по трассам",
    ],
    ["original", "greedy", "tree"].map((key) => {
      const row = controls.find((r) => r.labels === key && r.noise === 0.2);
      return [
        methods[key],
        bCovered(row.validation),
        bCovered(row.test),
        percent(row.test.episodes / row.test.total_episodes),
        bRate(row.test),
        percent(row.test.recall),
      ];
    }),
  );
  const locations = diagnostic.rows[diagnostic.selected.existing].test;
  get("test-episode-total").textContent = number(bTest.good.total_episodes);
  get("good-episode-count").textContent = number(bTest.good.episodes);
  get("matched-episode-count").textContent = number(locations.matched);
  get("localized-episode-count").textContent = number(locations.localized);
  get("localization-result").textContent =
    "В " +
    (locations.matched - locations.localized) +
    " эпизодах совпадения были найдены только на участках без разметки соответствующего эпизода. " +
    "Из локализованных эпизодов в " +
    locations.localized_multi +
    " был найден совпавший участок длиной не менее двух шагов.";

  const bExampleSelect = get("balanced-example");
  options(
    bExampleSelect,
    bExamples.map((row, i) => [
      i,
      bFamily(row.family) + " · " + bOutcomes[row.kind] + " · " + row.incidents.join(", "),
    ]),
  );
  const bKindSelect = get("balanced-replay-kind");
  const bHitSelect = get("balanced-hit");
  let bStep;
  function bRenderExample() {
    const row = bExamples[Number(bExampleSelect.value)];
    const previousKind = bKindSelect.value;
    const availableBad = Object.entries(row.bad_replays || {}).filter(([, replays]) =>
      replays.some((replay) => replay.end === "accept"),
    );
    options(bKindSelect, [
      ["good", "GoodPN"],
      ...availableBad.map(([key]) => [
        key,
        key === "bad" ? "BadPN · все фрагменты" : "BadPN · " + bFamily(key.slice(4)),
      ]),
    ]);
    if ([...bKindSelect.options].some((option) => option.value === previousKind))
      bKindSelect.value = previousKind;
    const kind = bKindSelect.value;
    const isGood = kind === "good";
    const stage = get("balanced-replay-network").firstElementChild;
    showNetwork(stage, "balanced_" + kind);
    resizeNetwork("balanced-replay", 0);
    const previousHit = bHitSelect.value;
    options(
      bHitSelect,
      row.hits.flatMap(([start, end, id], i) =>
        isGood || row.bad_replays[kind][i].end !== "accept"
          ? []
          : [[i, "Фрагмент " + id + " · шаги " + (start + 1) + "–" + end]],
      ),
    );
    if ([...bHitSelect.options].some((option) => option.value === previousHit))
      bHitSelect.value = previousHit;
    bHitSelect.disabled = isGood;
    const hit = isGood ? null : row.hits[Number(bHitSelect.value)];
    const replay = isGood ? row.good_replay : row.bad_replays[kind][Number(bHitSelect.value)];
    const offset = hit ? hit[0] : 0;
    const body = table(
      "balanced-trace",
      ["Шаг", "Метка и условия", "Разметка шага", "Статус в выбранной сети", "Фрагменты BadPN"],
      row.sequence.map((label, i) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = String(i + 1);
        button.setAttribute("aria-label", "Шаг " + (i + 1));
        button.addEventListener("click", () => bSelectStep(i, body, replay, offset, row, isGood));
        const step = replay.steps[i - offset];
        const marked = row.step_incidents?.[i];
        const fragments = row.hits
          .filter(([start, end]) => i >= start && i < end)
          .map(([, , id]) => `№${id}`);
        const state =
          isGood && row.known_steps?.[i] === false
            ? "Метка отсутствует в GoodPN"
            : step
              ? bReplayStates[step.status]
              : isGood
                ? "Точный поиск не завершён"
                : "Вне выбранного фрагмента";
        return [
          button,
          bLabel(label),
          marked?.map((item) => `${item.name} (${item.id})`).join(", ") || "—",
          state,
          fragments.join(", ") || "—",
        ];
      }),
    );
    get("balanced-example-note").textContent =
      "Эпизоды: " +
      row.incidents.join(", ") +
      ". Fitness GoodPN: " +
      decimal(row.good_fitness, 4) +
      ", порог: " +
      decimal(bSelected.validation.cutoff, 4) +
      ". " +
      (row.good_fitness < bSelected.validation.cutoff ? "Тревога GoodPN." : "Нет тревоги GoodPN.") +
      " Категория по разметке — " +
      bFamily(row.family) +
      ".";
    const detail = row.fitness_detail;
    if (detail) {
      table(
        "balanced-fitness-detail",
        [
          "Fitness по фишкам",
          "Шаги с известной меткой",
          "Недостающие фишки",
          "Оставшиеся фишки",
          "Fitness с учётом меток",
          "Разность с порогом",
        ],
        [
          [
            decimal(detail.token_fitness, 5),
            `${row.sequence.length - detail.unknown_activities} / ${row.sequence.length}`,
            detail.missing_tokens,
            detail.remaining_tokens,
            decimal(row.good_fitness, 5),
            decimal(row.good_fitness - bSelected.validation.cutoff, 5),
          ],
        ],
      );
    }
    const representative = hit || row.hits[0];
    let explanation = "В трассе отсутствует точное совпадение с отобранными фрагментами BadPN.";
    if (representative) {
      const [start, end, id] = representative;
      const pattern = bFit.patterns[id - 1];
      const support = Object.entries(pattern.families).map(
        ([family, count]) => `${bFamily(family)} (${count})`,
      );
      const markedSteps = row.step_incidents?.flatMap((items, i) =>
        i >= start && i < end && items.some((item) => item.family === row.family) ? [i + 1] : [],
      );
      explanation =
        `Фрагмент №${id} совпал на шагах ${start + 1}–${end}. В обучении он встретился ` +
        `в ${pattern.episodes} эпизодах. Семейства по разметке обучения — ${support.join(", ")}. ` +
        (markedSteps
          ? markedSteps.length
            ? `Внутри фрагмента разметка выбранного семейства есть на шагах ${markedSteps.join(", ")}.`
            : "Внутри этого фрагмента нет шагов с разметкой выбранного семейства."
          : "") +
        (isGood ? "" : ` Конечная маркировка BadPN ${bEndStates[replay.end]}.`);
    }
    get("balanced-fragment-note").textContent = explanation;
    bSelectStep(
      Math.min(bStep ?? offset, row.sequence.length - 1),
      body,
      replay,
      offset,
      row,
      isGood,
    );
  }
  // Смещение связывает шаг фрагмента BadPN с позицией в исходной трассе.
  function bSelectStep(index, body, replay, offset, row, isGood) {
    bStep = index;
    const step = replay.steps[index - offset];
    [...body.rows].forEach((line, i) => {
      line.classList.toggle("highlight", i === index);
      line.querySelector("button").setAttribute("aria-pressed", String(i === index));
    });
    for (const transition of get("balanced-replay-network").querySelectorAll("[data-node]")) {
      const active = step && step.nodes.includes(transition.dataset.node);
      transition.classList.toggle("step-match", Boolean(active && step.status === "match"));
      transition.classList.toggle("step-blocked", Boolean(active && step.status === "blocked"));
    }
    get("balanced-step-status").textContent =
      "Шаг " +
      (index + 1) +
      ": " +
      bLabel(row.sequence[index]) +
      ". " +
      (isGood && row.known_steps?.[index] === false
        ? "Метка отсутствует в GoodPN"
        : step
          ? bReplayStates[step.status]
          : isGood
            ? "Точный поиск не завершён"
            : "Шаг вне выбранного фрагмента") +
      (step && step.available?.length
        ? ". Доступные метки: " + step.available.map(bLabel).join(", ")
        : "") +
      ".";
  }
  for (const select of [bExampleSelect, bKindSelect, bHitSelect]) {
    select.addEventListener("change", () => {
      bStep = undefined;
      bRenderExample();
    });
  }
  get("balanced-replay-fit").addEventListener("click", () => resizeNetwork("balanced-replay", 0));
  get("balanced-replay-zoom").addEventListener("click", () => resizeNetwork("balanced-replay", 25));
  bKindSelect.value = "bad";
  bRenderExample();
  const findings = [
    "При одинаковом параметре фильтрации шума и лимите ложных тревог наибольший охват на валидации был получен с деревьями Джини. GoodPN были выявлены атаки в " +
      bTest.good.episodes +
      " из " +
      bTest.good.total_episodes +
      " тестовых эпизодов (" +
      percent(bTest.good.episodes / bTest.good.total_episodes) +
      "). Ложные тревоги зарегистрированы на " +
      number(bTest.good.FP) +
      " из " +
      number(bTest.good.TN + bTest.good.FP) +
      " фоновых трасс (" +
      percent(bTest.good.FPR) +
      ").",
    "Обязательное совпадение с BadPN сократило бы число ложных тревог до " +
      bTest.pair.FP +
      " при потере " +
      (bTest.good.episodes - bTest.pair.episodes) +
      " выявленных эпизодов. Поэтому тревоги были получены по GoodPN, а BadPN была использована для поиска повторяющихся последовательностей шагов.",
    "Локализация была подтверждена для " +
      percent(locations.localized / bTest.good.episodes) +
      " обнаруженных эпизодов. Причины атак по этим совпадениям не устанавливались.",
  ];
  get("balanced-findings").replaceChildren(
    ...findings.map((text) => {
      const item = document.createElement("li");
      item.textContent = text;
      return item;
    }),
  );
  get("balanced-audit").replaceChildren(
    localLink("balanced.json", "Полные показатели и правила"),
    " · ",
    localLink("balanced_test.csv.gz", "Решения по всем тестовым трассам"),
  );
}
