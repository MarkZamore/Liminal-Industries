# Liminal Industries

Подготовка сборки 1.19.3 для LANMinecraft. [Авторский клиентский выпуск](https://www.curseforge.com/minecraft/modpacks/liminal-industries/files/7397248)

`tools/upstream-client-lock.json` фиксирует SHA256 и размер оригинального ZIP, ссылки на официальный источник, записи зависимостей и SHA256 файлов внутри авторских overrides. Minecraft и загрузчик взяты из оригинального манифеста. Java в `portable-pack.json` соответствует выбору текущего лаунчера для этой версии Minecraft и проверяется при запуске.

## Восстановление авторского клиента

Закреплённый авторский клиент CurseForge использует project ID 1276799 и file ID 7397248.
Для подготовки текущего кандидата из корня LANMinecraft запустите:

```powershell
$pack = 'LocalSources/Liminal-Industries'
python -B tools/PackData/CurseForge/release_overlay.py stage --locked --pack-source $pack --output $stage
$revision = git -C $pack rev-parse HEAD
python -B "$pack/tools/build_release.py" --launcher-source . --stage $stage --output $release --revision $revision
```

`tools/overlay.json` сохраняет политику открытия мира через Steam. Для нового авторского выпуска снимите отдельную квитанцию через `prepare.py --client-only` и проверьте её командой `release_overlay.py review-update`. При изменении защищённого входа пересмотрите рецепт и закрепите новые точные байты. После нативной проверки сохраните полный `tools/upstream-lock.json`. Сборщик этой
сборки проверяет авторский слой штатным инструментом, затем добавляет
пресет управления и закреплённый JAR локализации. `$stage` и `$release`
должны находиться в одном временном каталоге задачи.

## Предупреждение о сторонних серверах

Перед упаковкой `tools/build_release.py` переносит `skipMultiplayerWarning:true`
в `kubejs/config/defaultoptions.txt` свежего авторского слоя. Если автор убрал
строку или весь шаблон, сборщик создаёт недостающую запись. Остальные строки
шаблона сохраняются. Сборщик проверяет значение и SHA-256 файла внутри ZIP
поставки. Штатные сценарии публикации пресета и перевода также проверяют
настройку в публичной базовой ревизии.

KubeJS использует этот шаблон при создании первого `options.txt`. Существующий
личный файл остаётся под управлением игры. Ограничения аккаунта проверяются
обычным меню Minecraft до перехода к списку серверов.

## Публикация

Условия авторского источника — All Rights Reserved.

Пользователь подтвердил наличие разрешения на перезалив. Публикация следует после проверки полного состава и нативной приёмки.

## Пресет управления

[Раскладка, проверка конфликтов и публикация пресета](tools/keybinds/design.md).

## Русская локализация

В поставку включён клиентский мод [North_Cat 0.2.0](https://www.curseforge.com/minecraft/mc-mods/liminal-industries-russian-translation/files/9102252).
В Minecraft выберите русский язык. Перевод квестов применяется в памяти.
В интерфейсах сторонних модов встречаются английские строки.

Точный JAR, источник, разрешение на перезалив и проверка на Forge
зафиксированы в `tools/translation-lock.json`. В полном выпуске нужно
сохранить этот JAR в поставке и подтвердить его SHA-256.
Дельту к проверенному baseline публикует `.github/workflows/publish-translation.yml`.
