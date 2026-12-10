# KidsMap

KidsMap — каталог детских кружков, секций и курсов по Азербайджану.

Проект помогает родителям быстро находить подходящие занятия по региону, району, метро, возрасту, цене и отзывам, а владельцам кружков — управлять своими карточками через отдельный owner-flow с модерацией.

Если проект открывается в новом AI-чате, попросите ассистента **сначала прочитать [AI_HANDOFF.md](./AI_HANDOFF.md)**. Этот файл подготовлен как подробный контекст для продолжения работы без потери понимания продукта и текущих технических правил.

## Что уже есть

- каталог кружков и секций по регионам Азербайджана
- мультиязычность `RU / AZ / EN`
- регистрация и логин
- подтверждение email через OTP
- восстановление пароля по email
- личный кабинет пользователя
- owner-кабинет
- заявки на управление карточками
- модерация карточек и ownership-заявок
- отзывы о кружках
- отдельные отзывы о сайте
- лайки / дизлайки для отзывов
- карта кружков
- Google Maps / геокодирование
- админка на отдельном поддомене

## Продуктовая идея

KidsMap — не просто список карточек. Это сервис, где:

- родитель может быстро сузить выбор по понятным параметрам
- владелец кружка может подать заявку на карточку и управлять ею после модерации
- модератор сохраняет контроль качества контента и прав на управление карточками
- карточка должна быть полезной как в списке, так и на детальной странице: фото, возраст, цена, расписание, адрес, контакты, карта, отзывы

## Текущий стек

- Backend: `Django`
- База данных: `PostgreSQL` в Docker; `Redis` используется как общий кэш между Gunicorn workers
- Frontend: Django templates + custom CSS + vanilla JS
- Инфраструктура: `Docker Compose`
- Прод: VPS Contabo
- Домен сайта: `https://kidsmap.az`
- Админка: `https://admin.kidsmap.az/ru/admin/`

## Структура проекта

```text
/home/ramin/kidsmap
├── config/                  # служебный конфиг и entry points
├── locale/                  # переводы RU/AZ/EN
├── media/                   # загруженные файлы
├── scripts/                 # deploy/run helper scripts
├── src/
│   ├── catalog/
│   │   ├── controllers/     # orchestration/use-case entry points
│   │   ├── interfaces/      # контракты
│   │   ├── repositories/    # работа с ORM / persistence
│   │   ├── services/        # бизнес-логика
│   │   ├── templates/       # app templates
│   │   └── migrations/
│   └── config/              # settings / urls / wsgi
├── static/                  # исходные статические файлы
├── staticfiles/             # collectstatic output
├── templates/               # общие шаблоны
├── docker-compose.yml
├── DEPLOYMENT.md
└── AI_HANDOFF.md
```

## Архитектурный принцип

Проект уже ведётся в стиле:

- `interfaces`
- `repositories`
- `controllers`
- `services`

Это важно сохранять. При доработках не стоит уводить бизнес-логику в шаблоны, `views/` или произвольные хелперы без необходимости.

## Основные пользовательские потоки

### 1. Обычный пользователь

- регистрируется
- подтверждает email
- входит в аккаунт
- редактирует профиль
- ставит лайки и пишет отзывы
- может отправить заявку на управление карточкой

### 2. Владелец кружка

- после одобрения ownership-заявки получает доступ к управлению карточкой
- создаёт / редактирует карточки через owner-интерфейс
- карточки проходят модерацию
- видит статусы карточек и заявок

### 3. Модератор / админ

- работает в админке
- модерирует ownership-заявки
- управляет карточками
- видит аудит и структурированные разделы админки

## Важные бизнес-правила

- регистрация больше **не спрашивает тип пользователя**
- новая регистрация создаёт обычного пользователя
- ownership-заявку на карточку может отправить **любой авторизованный пользователь**
- после одобрения ownership-заявки пользователь автоматически получает owner-роль
- карточки не должны ломать существующие URL
- локализация должна быть полной, включая dynamic labels
- карта каталога и карточек зависит от наличия `lat/lng`

## Запуск локально

### Вариант 1. Через venv

```bash
cd /home/ramin/kidsmap
source .venv/bin/activate
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### Вариант 2. Через Docker

```bash
cd /home/ramin/kidsmap
cp .env.example .env
docker compose run --rm web ./scripts/release-server.sh
docker compose up -d --build
```

## Основные env-переменные

Смотри [.env.example](./.env.example), но наиболее важные:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG` — по умолчанию `0` (боевой режим). Для локальной разработки задайте `DJANGO_DEBUG=1` (это делает `run_local_server.sh`), иначе Django потребует `DATABASE_URL`, `REDIS_URL` и настоящий `DJANGO_SECRET_KEY`. При `DJANGO_TESTING=1` по умолчанию `1`, как раньше.
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DJANGO_ADMIN_HOST`
- `GOOGLE_MAPS_API_KEY`
- `GOOGLE_MAPS_MAP_ID` (нужен для Advanced Markers)
- `GOOGLE_ANALYTICS_MEASUREMENT_ID`
- `GOOGLE_ANALYTICS_PROPERTY_ID`
- `GOOGLE_APPLICATION_CREDENTIALS`
- `EMAIL_*`
- `DB_*`

## Как запустить тесты

Python 3.12, зависимости из `requirements-test.txt` и GNU gettext (`msgfmt`).
Локальные команды собирают переводы во временной папке и запускают Django
с изолированными SQLite, медиа, почтой и кешем.

```bash
make test-fast
make test-module M=catalog.testcases.test_query_budget
make test-all
```

Список быстрых тестов находится в `scripts/smoke_tests.txt`. Он проверяет
публичные страницы, поиск, публикацию, вход, действие в админке и SQL-бюджеты.
Быстрый набор поднимает схему из моделей и загружает справочник каталога.
Историю миграций проверяют `test-module` и полный набор.
`make test-all` требует Docker и запускает полный набор на одноразовом PostgreSQL.
`make check` выполняет системные проверки и проверку миграций. Если виртуальное
окружение находится вне проекта, передайте `PYTHON=/путь/к/python`.

Для линтеров установите `pip install -r requirements-lint.txt` и `npm ci`.
`make lint` проверяет изменения относительно общей базы с `origin/main`.
`pre-commit install` включает проверки для подготовленных файлов.

Для браузерных проверок нужен Docker на Linux. Установите зависимости из
lock-файла и ту же версию Playwright, что в CI.

```bash
npm ci --ignore-scripts
npm install --prefix .tmp/place-e2e-runtime --no-save --package-lock=false playwright@1.62.1
make test-visual
```

Тест запускает локальный Django с синтетическими данными и Chromium из
закреплённого Docker-образа. В `.tmp/public-visual-*` сохраняются снимки,
диффы, отчёт axe и медианы трёх мобильных прогонов Lighthouse. Опции
`--axe-only` и `--lighthouse-only` запускают нужную проверку отдельно.
Для Lighthouse статика собирается через `collectstatic` и отдаётся
сжатыми ответами WhiteNoise. В отчёте отдельно видны размеры CSS и JS
до сжатия и объёмы, полученные по сети.
`--css-coverage` записывает правила CSS, которые не сработали на фикстурах
в проверенных языках и состояниях.
Если изменение интерфейса ожидаемое,
запустите `python scripts/e2e/public_visual/run.py --update`, просмотрите PNG и
добавьте подтверждённые изменения эталонов в коммит.

## Git flow

```bash
cd /home/ramin/kidsmap
git status
git add -A
git commit -m "Your message"
git push -u origin HEAD
```

## Деплой на сервер

Подробный runbook лежит в [DEPLOYMENT.md](./DEPLOYMENT.md).

Короткий ручной сценарий:

```bash
ssh root@157.173.119.227
cd /opt/kidsmap
git stash push -m "before-deploy"
git fetch origin
git checkout main
git pull --ff-only origin main
docker compose build web
docker compose up -d db
docker compose run --rm web ./scripts/release-server.sh
docker compose up -d web
```

Smoke-check:

```bash
docker compose ps
curl -sS -L -o /dev/null -w '%{http_code} %{url_effective}\n' http://127.0.0.1:8000/
curl -sS -L -o /dev/null -w '%{http_code} %{url_effective}\n' http://127.0.0.1:8000/catalog/
curl -sS -L -o /dev/null -w '%{http_code} %{url_effective}\n' https://admin.kidsmap.az/ru/admin/login/
```

## Что важно не ломать

- публичные URL
- owner-flow
- мультиязычность
- media/display изображений
- карточки с уже существующими фото и данными
- админку и moderation flow

## Частые проблемные зоны

- локализация динамических значений
- mobile responsiveness
- карта и координаты
- корректность фильтрации каталога
- owner-кабинет и статусы карточек
- media/static cache после деплоя
- расхождения локалки и прод-сервера

## Для нового чата / нового ассистента

Если работа продолжается в новом чате, правильный prompt такой:

> Прочитай сначала `AI_HANDOFF.md`, потом кратко перескажи архитектуру и только после этого предлагай изменения.

Это позволяет новому ассистенту быстро понять:

- как устроен проект
- какие ограничения уже есть
- какие правила работы обязательны
- что обязательно проверять после правок
