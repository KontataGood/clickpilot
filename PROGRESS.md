# Состояние ClickPilot 2.0

## F12 · репетиция двух сборок

Добавлена [проверка смены EXE и синтетического профиля](docs/foundation.md) на Windows runner. Linux — 63 теста с Qt, 38 в минимальной среде, Ruff и mypy на восьми типизированных файлах. Отдельный прогон Windows обязателен для подтверждения результата.

## Проверка Windows EXE

Добавлен [изолированный режим запуска](docs/foundation.md) с подтверждением готовности Qt и штатного выхода. В Linux прошёл 61 тест, включая проверку отсутствия регистрации listener и вызовов ввода в этом режиме. Результат проверки самого EXE определяется шагом Probe packaged GUI в Windows CI. F12 и F13 требуют дальнейших проверок стенда.

## Исправления чтения и горячих клавиш

Восемь новых проверок воспроизвели дефекты до правки. После правки прошли 60 тестов в Linux с Qt и 36 в отдельной среде без GUI. [Изменения и ограничения](docs/foundation.md). [PR 5](https://github.com/KontataGood/clickpilot/pull/5) прошёл [CI 12](https://github.com/KontataGood/clickpilot/actions/runs/51979611766), включая Linux, Windows pytest и проверку сборки. F03, F08, F12 и F13 остаются открыты.

## F08 и F12 · частично

Сохранены [1471 наблюдение с подменой ввода](docs/benchmarks/README.md). Тест возврата к исходному файлу прошёл на плоском и многопрофильном примерах. Локально 53 теста с Qt, 31 без GUI, Ruff и mypy на шести файлах типизированной области. Проверки настоящего EXE и полной методики Windows остаются открыты. Phase 1 не начата.

## F11 · проверки Foundation

[PR 4](https://github.com/KontataGood/clickpilot/pull/4) прошёл [Windows CI 11](https://github.com/KontataGood/clickpilot/actions/runs/51978871236), 48 тестов и сборка. Добавлены [проверки F11](docs/foundation.md), локально 29 тестов в чистой Linux-среде, Ruff и строгий mypy. Проверка упакованных файлов не подтверждает запуск EXE.

## Foundation

F01 утверждена. Оба ADR приняты. Документы опубликованы в [PR 2](https://github.com/KontataGood/clickpilot/pull/2), база Foundation — e8205dd886dc14bafeeacaa317c27c134fc8d405. [Windows CI 9](https://github.com/KontataGood/clickpilot/actions/runs/51976716685) успешно выполнил Run tests и Build Windows application на этапе документации. Слияние и релиз не разрешены.

### Итерация Foundation

- F04, F05, F06 и F07 выполнены локально на подменах. F09 и F10 оформлены как [контракты и векторы](docs/foundation.md), без реализации ядра. Обнаружены конфликт F6/F6, потеря версии при чтении и некорректное приведение autostart.
- Linux CPython 3.12.16, pytest 9.2.0, PySide6-Essentials 6.12.1. Команда `env -u DISPLAY -u WAYLAND_DISPLAY PYTHONPATH=src python -m pytest -q -p no:cacheprovider` дала 45 passed. Ruff 0.17.8 check и format --check прошли для четырёх новых Python-файлов. Реальный ввод не использовался.
- F02 частично выполнена по логам CI. Следующий шаг — повторить Windows-проверку новой ветки с зафиксированными версиями. F03, F08, F11, F12 и F13 остаются открыты. Тесты Linux не измеряют тайминги ОС. В workflow и runtime изменений нет.

### Повторная проверка F02

[PR 3](https://github.com/KontataGood/clickpilot/pull/3) на cd3f7f698ac8db08afc5f8ffc888ebcd311792ff проверен через [Windows CI 10](https://github.com/KontataGood/clickpilot/actions/runs/51978450862). На Python 3.12.10 x64 прошли 45 тестов за 0,63 с, сборка успешна. Установленные пакеты задания тестов совпали со снимком CI 9. Workflow использовал requirements-dev.txt без constraints, поэтому установка с принудительной фиксацией версий и паспорт стенда ещё нужны.

### Проверка запуска F03

На Linux две ошибки импорта воспроизведены до правки. После неё 48 passed с тем же изолированным запуском pytest. Ruff check и format --check прошли для run_clickpilot.py и tests/test_entrypoint.py. Осталась проверка реального EXE на отдельном Windows-стенде.

## История до публикации

**Контрольная точка F01.** Аудит F00 завершён для [указанных SHA](docs/audit.md). Изменены только документы. Тесты Linux — 28 с подменой PyAutoGUI и 86 у Gideon. Штатный запуск обоих приложений не подтверждён. Windows CI для этой локальной ветки не выполнялся на момент подготовки.

На согласовании — [границы ядра и миграция](ARCHITECTURE.md), [стек и сроки зависимостей](docs/adr/001-runtime.md), [полномочия Gideon](docs/adr/002-gideon.md), [критерии ТЗ](REQUIREMENTS.md) и [план с порогами](ROADMAP.md). После решения записать статус ADR и перейти к F02, F04, F05 и F09 согласно зависимостям.

Открытые риски — импорт из исходников, отзывчивость GUI, гонки отмены, целостность настроек, привязка экранов и права локального клиента. Проверки F03–F12 ещё не выполнены. Создание удалённой ветки и дерева через GitHub получило HTTP 403. До публикации сверить main и наличие ветки, после публикации проверить diff и Windows workflow.

### F08 · Windows

[Методика и артефакты](docs/benchmarks/README.md). В Linux предварительно проверены 100 отмен и укороченные фазы. Результаты Windows фиксируются отдельно после выполнения workflow.
