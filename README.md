# Process mining for UEBA and anomaly detection

Процессная аналитика для обнаружения и объяснения аномалий поведения пользователей и сущностей

## Обзор

Материалы собраны в папке [review](https://github.com/SamaraLfe/pm-for-ueba/blob/main/review/README.md)

google drive: [https://drive.google.com/drive/folders/1hhIjDdlAouX7xs_51yRQAAoEQnPjiBam?usp=sharing](https://drive.google.com/drive/folders/1hhIjDdlAouX7xs_51yRQAAoEQnPjiBam?usp=sharing)

## Эксперимент DARPA 2000

[Код, данные и результаты эксперимента](DARPA_detection_experiment)

Сравнение Alpha+ и Inductive Miner на журнале DARPA 2000 LLDOS 1.0
при трёх способах формирования трасс: окна 1 минута, окна 5 минут
и сеансы активности узла.

Представлены результаты conformance checking, оценки обнаружения
аномалий и разборы отдельных трасс через сети Петри.

[Открыть интерактивный отчёт в браузере](https://samaralfe.github.io/pm-for-ueba/DARPA_detection_experiment/report.html)

## Эксперимент с признаками сетевых обменов

[Код и воспроизведение эксперимента](DARPA_detection_feature_experiment)

На пятиминутных трассах DARPA 2000 LLDOS 1.0 сопоставлены базовая сеть Петри
и три сети с уточнением меток по числу пакетов, длительности обмена
или среднему размеру кадра.

В отчёте представлены результаты обнаружения и локализации аномалий,
проверка влияния метки на срабатывание и разбор трасс на сетях Петри.

[Открыть интерактивный отчёт в браузере](https://samaralfe.github.io/pm-for-ueba/DARPA_detection_feature_experiment/report.html)

## Эксперимент DARPA 1998 с двумя сетями Петри

На сетевых трассах DARPA 1998 исследовалось, как расщепление меток влияет на обнаружение атак. GoodPN оценивала соответствие трассы модели нормального поведения. BadPN искала последовательности шагов, характерные для отклонённых размеченных трасс. В эксперименте были отдельно проверены отбор признаков по WoE, выбор условий по Джини и IV и влияние способа формирования трасс.

На тесте GoodPN выявила 81 из 140 эпизодов при 5,03% ложных тревог среди фоновых трасс. Для 39 выявленных эпизодов были получены совпадения с BadPN. В 21 случае совпавший участок включал шаг с разметкой того же эпизода.

- [Интерактивный отчёт на GitHub Pages](https://samaralfe.github.io/pm-for-ueba/DARPA_1998_GoodPN_BadPN/report.html)
- [Код, модели и воспроизведение](DARPA_1998_GoodPN_BadPN/)
