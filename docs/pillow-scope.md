# Pillow в комплекте A/B · Windows x64, CPython 3.12.10

**Решение по исходникам.** Сохранить [комплект](offline-kit.md) и requirements без изменений. Отсутствие Pillow само по себе не должно мешать импорту PyAutoGUI и обычному клику. Прямой импорт PyScreeze в чистом окружении без PIL упадёт. Успешный запуск приложения или EXE из этого вывода не следует.

## Что проверено

SHA-256 трёх wheel совпали с [реестром](lab-inputs.sha256). Прочитаны METADATA и исходники внутри ZIP, девять файлов Python разобраны через ast.parse без импорта. Номера строк ниже относятся к этим wheel. Маркеры Pillow у PyScreeze заканчиваются на Python 3.11, у MouseInfo на 3.7. PyAutoGUI напрямую Pillow не объявляет. Поэтому проверка зависимостей через pip может пройти при недоступном API изображений.

- PyScreeze 1.0.1, pyscreeze/__init__.py:17–21 безусловно импортирует из PIL Image, ImageOps, ImageDraw, __version__ и ImageGrab. Первый импорт без PIL вызывает ModuleNotFoundError, подкласс ImportError.
- PyAutoGUI 0.9.54, pyautogui/__init__.py:179–242 перехватывает ImportError и заменяет screenshot, pixel, pixelMatchesColor, locate* и center функцией _couldNotImportPyScreeze, которая возбуждает PyAutoGUIException. Даже наличие вызываемого атрибута screenshot не означает работоспособность. Импорт mouseinfo защищён отдельно на строках 245–264.
- MouseInfo 0.1.3, mouseinfo/__init__.py:40–81 перехватывает отсутствие PIL.Image, пропускает ImageGrab и оставляет _PILLOW_INSTALLED равным False. На Windows _winScreenshot без ImageGrab выдаст ImportError. Для MouseInfo отдельно нужен tkinter (281–292).
- В [A](https://github.com/KontataGood/clickpilot/blob/76fde5f7e3715f174b3177f1a4899097de3ed7c9/src/clickpilot/clicker.py#L117-L130) и [B](https://github.com/KontataGood/clickpilot/blob/88ccb781380990e6329cb1a082dfa4ce479b5d24/src/clickpilot/clicker.py#L117-L130) clicker.py:2 импортирует pyautogui. Координаты int или None (23–24, 77–89) передаются в click или doubleClick. В обеих версиях main.py:5,877 использует pyautogui.position(). Прямого импорта PIL или PyScreeze в этих путях нет.
- В pyautogui/__init__.py:642–705 числовые координаты и текущая позиция обходят поиск изображения. Строка требует locateOnScreen, прямоугольник из четырёх чисел требует center. Оба варианта исключить. В click (949–1001) параметр logScreenshot по умолчанию None, поэтому _logScreenshot возвращается на 720–721. Принудительную запись снимков исключить. Windows doubleClick делегирует click с двумя нажатиями (1129). В _pyautogui_win.py функции _position (335) и _click (432) работают через Windows без PIL.

## Будущая проверка импорта без ввода

Сейчас запрещена. Только после отдельного разрешения на перенос, подготовку среды и проверку импортов по [протоколу VM](windows-vm.md). Нужны чистый снимок, отключённая сеть, обычная тестовая учётная запись и уже подготовленный из проверенных wheel изолированный venv без системных пакетов. Запускать вне каталогов A/B в отдельном процессе. Импорт имеет побочные эффекты внутри процесса, включая SetProcessDPIAware, GetDC и чтение размеров экрана (mouseinfo:54–58, _pyautogui_win.py:17, pyautogui:2170). Не вызывать API ввода, снимков, позиции, GUI или слушателей.

1. Проверить хеш ZIP и его содержимое по протоколу. Встроенным в venv Python выполнить `python -I -B -m pip check` по абсолютному пути к интерпретатору. При ненулевом коде остановиться.
2. Тем же интерпретатором с ключами `-I -B` выполнить только следующий отдельный файл. Не импортировать ClickPilot.

```python
import sys
from importlib.metadata import version
from importlib.util import find_spec

assert sys.platform == "win32" and sys.version_info[:3] == (3, 12, 10)
assert sys.maxsize == 2**63 - 1 and sys.prefix != sys.base_prefix
assert find_spec("PIL") is None
assert [version(n) for n in ("PyAutoGUI", "MouseInfo", "PyScreeze")] == [
    "0.9.54", "0.1.3", "1.0.1"
]
import pyautogui as gui
assert all(callable(getattr(gui, n)) for n in ("click", "doubleClick", "position"))
assert gui.screenshot is gui._couldNotImportPyScreeze
assert gui.LOG_SCREENSHOTS is False
import mouseinfo
assert mouseinfo._PILLOW_INSTALLED is False
try:
    import pyscreeze
except ModuleNotFoundError as error:
    assert error.name == "PIL"
else:
    raise AssertionError("unexpected PyScreeze import")
print("IMPORT_ONLY_OK")
```

3. Требовать код 0 и IMPORT_ONLY_OK в пределах 30 секунд. При любом отклонении остановить проверку, записать этап, тип ошибки и имя отсутствующего модуля без путей профиля. Не доустанавливать пакеты. По протоколу откатить снимок. Успех подтверждает только импорты и ожидаемую деградацию. Перед Vision или прямой зависимостью от PyScreeze отдельно согласовать версию Pillow, проверку wheel и тест на синтетическом изображении.
