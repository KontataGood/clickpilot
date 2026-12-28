# Карточка испытания Windows VM

Исходные сведения владельца на 28.12 16:08 UTC+3 — только подготовка. Hyper-V Gen2, vTPM, Windows 11 x64, локальные аккаунты, SwitchName пуст, DVD извлечён, Clean-Windows создан. ISO ru-ru 26H2 26300.9457 проверен по SHA-256 Microsoft. Фактическая версия гостя и ресурсы не проверены (задано 4 vCPU / 6 ГБ). Это не результаты испытаний.

- Реальные build/UBR, vCPU и память, подтверждение S0 и изоляции — NOT_RUN
- [Комплект переноса](offline-kit.md), SHA подготовительной ветки, версии и издатели, хеши approved.txt, ZIP и ISO, независимая сверка, отсоединение носителя — NOT_RUN

Копировать для каждого образа. [Протокол](windows-vm.md). Пустые поля означают отсутствие данных. Статусы PASS, FAIL, BLOCKED, NOT_RUN. Не записывать имена учётных записей, текст ввода, содержимое окон и секреты.

- Серия, дата UTC, разрешённый режим и ссылка на решение, S0/S1, результат проверки изоляции, способ внешнего останова —
- Windows edition/build/UBR, гипервизор, vCPU/RAM, питание, экраны (границы, основной, Гц, DPI), Python -VV, SHA256 packages.txt —
- A/B отдельно — git SHA, чистота дерева, SHA256 EXE, размер dist в байтах, версия PyInstaller, результат pytest, путь и SHA256 каждой обезличенной таблицы —

| Проверка | Статус | Ожидание / наблюдение / ссылка на данные / причина блокировки |
|---|---|---|
| F08 таймер, 18 серий на сборку | NOT_RUN | |
| F08 idle, нагрузка, 100 отмен | NOT_RUN | |
| F08 10 пар стартов | NOT_RUN | |
| F12 два профиля и восстановление | NOT_RUN | |
| E1 Explorer | NOT_RUN | |
| E2 трей и выход | NOT_RUN | |
| E3 поля после отката | NOT_RUN | |
| D1 координаты и DPI | NOT_RUN | |
| H1 доставка команд подмене | BLOCKED | Нужна защищённая сборка |
| F13 аварийный запрет | BLOCKED | Нет независимого измеряемого запрета |
| Возврат S0 | NOT_RUN | |

Приложить оригиналы timer.csv, cancel.csv, session.csv и сводку для каждой сборки. Дополнительные таблицы ниже сохранять отдельно в UTF-8, первая строка каждой таблицы приведена в порядке столбцов.

```text
build,trial,order,ready_ms,exit_code,cache_note
build,fixture,stage,original_sha256,before_sha256,after_sha256,restored_sha256,status
build,display,scale_pct,point,expected_x,expected_y,actual_x,actual_y,status
build,series,trial,seed,delay_ms,run_id,seq,event,monotonic_ns
build,series,metric,unit,n,p50,p95,max,missed,late,delta_vs_A
```

События аварийного теста — stop_requested, gate_closed, dispatch, release, cleanup_done, terminal. Неприменимые числа оставить пустыми. Отметить причины всех пропусков.

- Инциденты, повторные серии и объяснение отклонений —
- Непроверенные требования и риски —
- F13 — BLOCKED до получения доказательств. Отдельное решение Виктора и дата —
