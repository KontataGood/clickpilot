# Выделенный стенд Windows · F08, F12, F13

Статус — план, измерения в интерактивной VM ещё не выполнены. [ADR 003](adr/003-core-scope.md) сохраняет запрет на подключение реального ввода. Оператор заполняет [отчёт](windows-vm-report.md) отдельно на каждый образ. Без выделенной VM и согласия владельца остановиться до запуска. Основной ПК пользователя исключён.

## 1. Изоляция и исходная точка

Предложенная конфигурация для сравнения — Windows 11 Pro 24H2 x64 с Explorer, 4 vCPU, 8 ГиБ фиксированной памяти, CPython 3.12.10 x64, PowerShell 7. Записать фактический build с UBR, гипервизор, ресурсы, питание, частоту экранов и масштаб. [Ограничения пакетов](windows-ci-9.txt) взяты с Windows Server 2025. Различия образов отмечать явно.

- Одноразовая локальная учётная запись без администратора, личных данных, облака и автозапуска. Только консоль гостя, без RDP, перенаправления устройств, общего буфера, папок, drag-and-drop и синхронизации. Заранее подготовить проверенные исходники с Git-историей, Python и локальный каталог пакетов. Отключить сеть. Внешнее управление питанием VM должно оставаться доступным оператору независимо от гостя.
- Внутри гостя открыть пустое локальное окно Блокнота без документов и восстановления вкладок. Для наблюдений использовать только его клиентскую область. Закрыть остальные приложения, кроме Explorer и средств измерения. Не направлять ввод в системные элементы. При потере изоляции, неожиданном старте или зависании остановить VM снаружи. Не пытаться остановить её через GUI приложения.
- Создать снимок S0 до сборки. Собрать два чистых дерева на одном образе. A — [контроль PR 8](https://github.com/KontataGood/clickpilot/pull/8), B — [PR 16](https://github.com/KontataGood/clickpilot/actions/runs/52055911672). A уже поддерживает smoke. Исторический main f0433155b770b6ce953df5ee8ac233dee35d319b в smoke не запускать. Метка сборки и хеш файла не взаимозаменяемы.

## 2. Подготовка в госте

Из чистого локального клона в PowerShell 7. Все пути C:\Lab ниже принадлежат только гостю. Создать пустой каталог Lab с подготовленным wheels. При первой ошибке остановиться. Если объект Git или пакет недоступен, зафиксировать BLOCKED без замены версии.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$A = '76fde5f7e3715f174b3177f1a4899097de3ed7c9'
$B = '88ccb781380990e6329cb1a082dfa4ce479b5d24'
Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' |
  Select-Object DisplayVersion,CurrentBuild,UBR
git worktree add --detach C:\Lab\A $A
git worktree add --detach C:\Lab\B $B
py -3.12 -m venv C:\Lab\venv
$py = 'C:\Lab\venv\Scripts\python.exe'
Set-Location C:\Lab\B
& $py -VV
& $py -m pip install --no-index --find-links C:\Lab\wheels -r requirements-dev.txt -c docs/windows-ci-9.txt psutil==7.2.2
& $py -m pip check
& $py -m pip freeze | Set-Content C:\Lab\packages.txt
$env:PYTHONPATH = 'src'
& $py -m pytest -v
foreach ($label in 'A','B') {
  Set-Location "C:\Lab\$label"
  git rev-parse HEAD
  git status --short
  & $py -m PyInstaller --noconfirm --clean clickpilot.spec
  Get-FileHash dist\ClickPilot\ClickPilot.exe -Algorithm SHA256
  (Get-ChildItem dist\ClickPilot -Recurse -File | Measure-Object Length -Sum).Sum
}
Remove-Item Env:PYTHONPATH
```

Сверить оба HEAD, чистоту до сборки и версии. Держать весь каталог dist\ClickPilot каждой сборки отдельно. Создать S1 с выключенной VM, без запущенного ClickPilot и без каталога профиля. Перед каждым независимым испытанием восстанавливать S1. Сводки и обезличенные CSV переносить до восстановления через отдельный диск данных, отсоединяемый при выключенной VM. Без общих папок. Не переносить снимки экрана, дампы, необработанные журналы и пути пользователя.

## 3. F08 · подмена ввода

В каждой копии S1 указать A или B. Для обоих использовать одни и те же инструменты B с PYTHONPATH соответствующего дерева. Сверить [методику](benchmarks/README.md) и [предыдущие результаты](readiness.md). Не объединять серии с CI.

```powershell
Set-Location C:\Lab\B
$py = 'C:\Lab\venv\Scripts\python.exe'
$label = 'A'
$env:PYTHONPATH = "C:\Lab\$label\src"
$out = "C:\Lab\reports-$label"
New-Item -ItemType Directory $out
& $py tools/benchmark_clicker.py "$out/timer.csv" --duration-ms 60000
& $py tools/summarize_timer.py "$out/timer.csv" | Tee-Object "$out/timer.txt"
& $py tools/measure_session.py $out --full | Tee-Object "$out/session.txt"
Remove-Item Env:PYTHONPATH
```

Требовать 18 серий (10/50/500 мс × журнал вкл/выкл × 3 по 60 с). Считать по каждой комбинации p50/p95/max модуля dispatch_us − plan_us, пропуски и разброс повторов. В session.csv проверить idle 300 с и нагрузку 1800 с, CPU одного ядра = 100 × Δcpu_ns / Δelapsed_ns, максимум RSS по отсчётам. В cancel.csv проверить 100 строк с seed 7301, первый интервал 86 400 000 мс без первого действия, остальные 10 мс, сумма late = 0. Разность stopped_ns − request_ns измеряет синхронный stop подмены. Нельзя засчитывать её за аварийную остановку.

Для каждого из 10 парных стартов менять порядок AB/BA, перед каждым EXE загружать S1 с выключенного состояния. Выдержать 60 с после входа. Проверить отсутствие activity.log в каталоге профиля из раздела 4. Отметить Stopwatch до Start-Process с единственным аргументом --smoke-test, опрашивать новый activity.log каждые 10 мс до SMOKE_READY (тайм-аут 30 с), требовать код выхода 0 в следующие 5 с. Записать время до обнаружения маркера и медиану. Отдельно отметить возможное кэширование хостом. [CI PR 10](https://github.com/KontataGood/clickpilot/actions/runs/52021040499/job/160845646226) даёт только ориентир для свежего процесса. tools/probe_rollback.py предназначен исключительно для CI, переменную GITHUB_ACTIONS в VM не задавать.
