# Этап 2. Код и тесты KidsMap

Основа ветки — `main` на `7b5ba861`. Изменения проверялись в отдельном worktree на синтетических данных.

## 2.1 Линтеры

Ruff проверяет Python 3.12, ESLint — файлы `static/js/**/*.js`. Общая команда сравнивает диагностику изменённых файлов с их версией в общей базе Git. Новые синтаксические ошибки, правила Ruff `F`/`B` и ошибки ESLint блокируют проверку. Остальные новые замечания отображаются как предупреждения. Предкоммитные проверки защищают приватные ключи и имена файлов окружения, SQLite и ключей KidsMap.

Временные неопределённые переменные отдельно заблокировали Ruff (`F821`) и ESLint (`no-undef`). Проверка подготовленных файлов остановила добавление тестового SQLite-файла.

Статистика `ruff check --statistics src` с настройками этапа.

```text
4250	E501 	[ ] line-too-long
1791	E702 	[ ] multiple-statements-on-one-line-semicolon
 882	I001 	[-] unsorted-imports
 737	E701 	[ ] multiple-statements-on-one-line-colon
 491	F401 	[-] unused-import
 219	F405 	[ ] undefined-local-with-import-star-usage
 112	W293 	[*] blank-line-with-whitespace
 101	E402 	[ ] module-import-not-at-top-of-file
  49	DJ008	[ ] django-model-without-dunder-str
  47	UP031	[ ] printf-string-formatting
  45	B904 	[ ] raise-without-from-inside-except
  42	DJ012	[ ] django-unordered-body-content-in-model
  42	W291 	[*] trailing-whitespace
  38	F841 	[-] unused-variable
  34	B905 	[ ] zip-without-explicit-strict
  16	UP017	[*] datetime-timezone-utc
  16	E731 	[ ] lambda-assignment
  16	UP037	[*] quoted-annotation
  15	E741 	[ ] ambiguous-variable-name
  15	F403 	[ ] undefined-local-with-import-star
  14	F811 	[-] redefined-while-unused
  12	B007 	[ ] unused-loop-control-variable
   7	F541 	[*] f-string-missing-placeholders
   5	B023 	[ ] function-uses-loop-variable
   5	E401 	[*] multiple-imports-on-one-line
   4	DJ007	[ ] django-all-with-model-form
   4	DJ001	[ ] django-nullable-model-string-field
   3	UP035	[*] deprecated-import
   3	UP032	[*] f-string
   2	DJ006	[ ] django-exclude-with-model-form
   2	UP034	[*] extraneous-parentheses
   1	B017 	[ ] assert-raises-exception
   1	F402 	[ ] import-shadowed-by-loop-var
   1	UP033	[ ] lru-cache-with-maxsize-none
   1	B026 	[ ] star-arg-unpacking-after-keyword-arg
   1	B018 	[ ] useless-expression
Found 9024 errors.
[*] 1561 fixable with `--fix` (144 unsafe fixes available with `--fix --unsafe-fixes`).
```

`F821` отсутствует. Найдено 14 существующих `F811`.

- `src/catalog/controllers/place_controller.py:899:13` — `is_events_section_enabled`
- `src/catalog/domain_admin/__init__.py:163:5` — `path`
- `src/catalog/domain_admin/category.py:303:33` — `path`
- `src/catalog/domain_admin/category.py:342:38` — `Prefetch`
- `src/catalog/domain_admin/category.py:342:48` — `Count`
- `src/catalog/domain_admin/category.py:342:55` — `Q`
- `src/catalog/domain_admin/category.py:344:46` — `TemplateResponse`
- `src/catalog/domain_admin/review.py:21:26` — `path`
- `src/catalog/forms.py:303:7` — `MultipleFileInput`
- `src/catalog/forms.py:316:7` — `MultipleFileField`
- `src/catalog/testcases/catalog.py:396:9` — `settings`
- `src/catalog/testcases/catalog.py:630:36` — `Event`
- `src/catalog/testcases/catalog.py:630:50` — `SiteGalleryImage`
- `src/catalog/testcases/catalog.py:670:36` — `Event`

## 2.2 Изолированные тесты

`make test-fast` проверяет публичные страницы, поиск, публикацию, вход, действие админки и SQL-бюджеты. В измеренном прогоне прошло 63 теста за 54–73 секунды. Команда строит одноразовую схему из моделей и заполняет её существующим справочником. `make test-module` и `make test-all` сохраняют проверку миграций. Шесть тестов загрузки и обработки портретов прошли, содержимое рабочей `media/` сверено по SHA-256.

## 2.3 Форматирование

`10d40a90` содержит только механическое форматирование пяти сервисов. Для каждого файла `ast.dump(ast.parse(...))` совпал до и после. Существующие окончания неизменённых строк сохранены. Коммит внесён в `.git-blame-ignore-revs`.

## 2.4 Визуальные тесты

Chromium и операционная система закреплены через Docker-образ. Фикстура содержит карточки мест, событие, специалиста и авторизованный кабинет. Внешние виджеты и аналитика отключены, время и анимации зафиксированы. Набор строит 23 снимка на 390 и 1366 px, проверяет отсутствие прокрутки по горизонтали, ошибок JS и неожиданных HTTP-ошибок. Допуск — 0,1% пикселей. В CI при ошибке сохраняются фактические PNG, изображения отличий и журнал тестового сервера.

Два повторных запуска Chromium сверены с 23 эталонами без учитываемых отличий. Порог по цвету исключает округление на 1–2 из 255 уровней в отдельном канале RGB. Временное увеличение нижнего отступа кнопки на 4 px дало 2,4039% отличий на мобильной главной и сгенерировало один PNG с разницей.

Отдельный прогон JavaScript дал 614 успешных тестов и 6 пропусков. Из 97 проверок Python-скриптов 96 прошли и одна пропущена. `make check` подтвердил отсутствие ошибок Django и новых миграций.


## Полная проверка PostgreSQL

В изолированных прогонах проверены все 4 416 уникальных тестов из плана `make test-all`. Параллельная часть на `7c4075f1` завершилась с 4 206 тестами и тремя пропусками. После исправления префикса короткого Unix-сокета последовательная часть на `499ded33` повторно запустила все 210 запланированных тестов без ошибок. Префикс сохранил штатные проверки изоляции, а прежние утверждения остались в силе. Списки тестов обеих частей образуют исходный план без пропусков и повторов.

Работа сохранена в локальной ветке `codex/stage-2-quality`. Настроенные проверки GitHub Actions входят в ветку. Для её коммита доступны локальные результаты.
