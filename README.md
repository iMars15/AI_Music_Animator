# AI Music Animator

Windows-приложение на Vue 3, Electron и Python. Оно анализирует MP3/WAV, позволяет выбрать отрывок и собирает шесть процедурных вертикальных видео под музыку.

## Стили видео

В зависимости от трека можно получить разные визуальные направления: чат-историю, нарисованных героев, цветной коллаж, кинетическую типографику, пиксельный ритм или музыкальный постер.

![Примеры шести процедурных стилей AI Music Animator](docs/images/style-gallery.svg)

## Как работает генерация

![Этапы создания видео: трек, анализ, сценарий, анимация и MP4](docs/images/workflow.svg)

## Требования для разработки

- Windows 10/11 x64.
- Python 3.12 или 3.13 x64.
- Node.js 24 LTS с npm.
- FFmpeg для Windows.

Для разработки положи `ffmpeg.exe` сюда:

```text
.tools/ffmpeg-8.1.1-essentials_build/bin/ffmpeg.exe
```

Можно использовать готовую Windows-сборку с [официальной страницы FFmpeg](https://ffmpeg.org/download.html). Скрипт установщика также ищет `ffmpeg.exe` в `PATH`.

## Локальный запуск в VS Code

Открой терминал PowerShell в корне репозитория.

### 1. Создай окружение Python и установи backend

```powershell
py -3.13 -m venv .venv
\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Если установлен Python 3.12, замени первую команду на `py -3.12 -m venv .venv`.

### 2. Запусти API

В первом терминале, из корня проекта:

```powershell
\.venv\Scripts\Activate.ps1
python -m uvicorn backend.api:app --reload --reload-dir backend --host 127.0.0.1 --port 8000
```

Проверка API: `http://127.0.0.1:8000/api/health`. Документация: `http://127.0.0.1:8000/docs`.

### 3. Запусти Vue-интерфейс

Открой второй терминал VS Code:

```powershell
cd frontend
npm install
npm run dev
```

Открой `http://127.0.0.1:5173`.

Для запуска интерфейса в Electron во время разработки сначала подними окружение Python и установи frontend-зависимости, затем из `frontend` выполни:

```powershell
npm run desktop:dev
```

## Сборка Windows-установщика (скоро доведу до ума)

Запускай сборку на Windows x64. Она использует PyInstaller для упаковки Python backend и electron-builder с NSIS для создания установщика.

В корне проекта установи зависимости сборки:

```powershell
\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt
```

Затем в терминале:

```powershell
cd frontend
npm install
npm run installer:win
```

Готовый файл появится здесь:

```text
frontend/release/AI-Music-Animator-Setup-0.1.0.exe
```

Установленное приложение включает Electron, Python backend и FFmpeg; отдельно устанавливать Python или Node.js на целевом компьютере не нужно. Модель распознавания песен загружается при первом запуске функции распознавания и сохраняется в папке пользователя, поэтому для первого распознавания нужен интернет. Созданные ролики сохраняются в данных пользователя приложения.

Установщик пока не подписан цифровым сертификатом. Windows может показать стандартное предупреждение для неподписанного приложения.

## Возможности и ограничения

- Выбор автоматического или ручного фрагмента трека.
- Шесть вариантов процедурной анимации: переписка, персонажи, коллаж, типографика, пиксельная и постерная сцены.
- Синхронизация движения и переходов с ритмом; распознанные слова могут появляться в виде как элемент композиции.
- Видео собираются локально через FFmpeg.
- Внешняя видеогенеративная нейросеть пока не подключена.
