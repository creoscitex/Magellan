# mm.gen Modifications (MagellanBuilder)

Этот файл фиксирует локальные изменения в `mm.gen`, которые используются проектом.

## Что изменено

### 1) Базовый фон карты через данные карты (а не только рендер устройства)

Файл:
- `ThirdSoft/mm.gen-master/mm/mm.gen/src/main/java/mm/gen/db/GenGroupFile.java`

Суть:
- Добавлена генерация фонового полигона на весь bbox карты.
- Полигон записывается через существующий механизм дробления (`areaShredder`), чтобы корректно попадать в ячейки.
- Это позволяет принудительно формировать подложку карты в данных `.imi`.

Добавленные методы:
- `createBackgroundMultiWay()`
- `writeBackgroundArea(...)`

Интеграция:
- вызов `writeBackgroundArea(writers)` добавлен в начале `genGroup()`.

### 2) Палитра/слои в 00map.ini

Файл:
- `ThirdSoft/mm.gen-master/mm/mm.gen/src/main/resources/mm/gen/config/inst/00map.ini`

Суть:
- Обновлены значения `LAY_COLOR` и `MYCOLORS`.
- Настроены цветовые слои (`00_Parks`, `00_FOREST`, `00_Farm`) для лучшей читаемости.

## Изменение сборки Maven (совместимость с Maven 3.9+)

Файл:
- `ThirdSoft/mm.gen-master/mm/mm.gen/pom.xml`

Суть:
- Цель `maven-assembly-plugin` заменена:
  - было: `<goal>attached</goal>`
  - стало: `<goal>single</goal>`

Причина:
- С `attached` сборка падает на новых версиях Maven (`MojoNotFoundException`).

## Как пересобрать mm.gen.jar

Предпосылки:
- JDK 8+
- Maven 3.x

Команды (PowerShell):

```powershell
$env:JAVA_HOME='C:\Program Files\Java\jdk1.8.0_491'
$env:Path="$env:JAVA_HOME\bin;D:\Misc\MyProgs\Magellan\tools\apache-maven-3.9.9\bin;$env:Path"

Set-Location 'D:\Misc\MyProgs\Magellan\ThirdSoft\mm.gen-master\mm'
mvn -pl mm.gen -am clean package -DskipTests
```

Результат сборки:
- `ThirdSoft/mm.gen-master/mm.gen.jar`

Обновление runtime jar проекта:

```powershell
Copy-Item 'D:\Misc\MyProgs\Magellan\ThirdSoft\mm.gen-master\mm.gen.jar' `
          'D:\Misc\MyProgs\Magellan\tools\mm.gen.jar' -Force
```

## Проверка, что нужный код попал в jar

```powershell
$env:JAVA_HOME='C:\Program Files\Java\jdk1.8.0_491'
$env:Path="$env:JAVA_HOME\bin;$env:Path"

javap -classpath "D:\Misc\MyProgs\Magellan\tools\mm.gen.jar" mm.gen.db.GenGroupFile |
  Select-String "createBackgroundMultiWay|writeBackgroundArea"
```

Ожидается вывод с обоими методами.

## Важно для релиза

- Для запуска EXE Maven не нужен.
- Для запуска нужны runtime-инструменты в `tools/`:
  - `mm.gen.jar`
  - `osmfilter.exe`
  - один из `osmconvert*.exe`
- Если публикуете бинарники, убедитесь, что это допускается лицензиями сторонних инструментов.
