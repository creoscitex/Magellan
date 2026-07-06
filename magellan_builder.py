from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
 
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

from remove_empty_tags import remove_empty_tags_from_osm

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


 
APP_SETTINGS_FILENAME = "app_settings.json"
REGION_PRESETS_DIRNAME = "region_presets"


TRANSLITERATION_CHAR_MAP: dict[str, str] = {
    "А": "A", "а": "a", "Б": "B", "б": "b", "В": "V", "в": "v", "Г": "G", "г": "g",
    "Ґ": "G", "ґ": "g", "Д": "D", "д": "d", "Е": "E", "е": "e", "Є": "Ye", "є": "ie",
    "Ё": "Yo", "ё": "yo", "Ж": "Zh", "ж": "zh", "З": "Z", "з": "z", "И": "I", "и": "i",
    "І": "I", "і": "i", "Ї": "Yi", "ї": "i", "Й": "Y", "й": "i", "К": "K", "к": "k",
    "Л": "L", "л": "l", "М": "M", "м": "m", "Н": "N", "н": "n", "О": "O", "о": "o",
    "П": "P", "п": "p", "Р": "R", "р": "r", "С": "S", "с": "s", "Т": "T", "т": "t",
    "У": "U", "у": "u", "Ф": "F", "ф": "f", "Х": "Kh", "х": "kh", "Ц": "Ts", "ц": "ts",
    "Ч": "Ch", "ч": "ch", "Ш": "Sh", "ш": "sh", "Щ": "Shch", "щ": "shch", "Ъ": "", "ъ": "",
    "Ы": "Y", "ы": "y", "Ь": "", "ь": "", "Э": "E", "э": "e", "Ю": "Yu", "ю": "yu",
    "Я": "Ya", "я": "ya", "Ў": "U", "ў": "u", "Қ": "Q", "қ": "q", "Ҳ": "H", "ҳ": "h",
    "Ş": "S", "ş": "s", "Ç": "C", "ç": "c", "Ğ": "G", "ğ": "g", "Ñ": "N", "ñ": "n",
    "Ø": "O", "ø": "o", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe", "ß": "ss",
    "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "Þ": "Th", "þ": "th", "İ": "I", "ı": "i",
}

TRANSLITERATED_TAG_KEYS = {
    "name",
    "official_name",
    "short_name",
    "old_name",
    "alt_name",
    "loc_name",
    "nat_name",
    "int_name",
    "sorting_name",
    "destination",
    "destination:forward",
    "destination:backward",
    "from",
    "to",
    "via",
    "brand",
    "operator",
    "network",
    "addr:street",
    "addr:place",
    "addr:city",
    "addr:suburb",
    "addr:district",
}

CLEANUP_PROFILE_ARGS: dict[str, list[str]] = {
    "none": [],
    "metadata": [
        "--drop-author",
        "--drop-version",
    ],
    "roads-nature-poi": [
        "--keep=highway= or railway= or waterway= or natural=water or natural=coastline or natural=wood or natural=scrub or natural=heath or natural=grassland or natural=wetland or natural=beach or natural=sand or natural=shingle or natural=bare_rock or natural=scree or natural=mud or natural=fell or landuse=forest or landuse=meadow or landuse=grass or landuse=farmland or leisure=park or leisure=garden or place= or boundary=administrative or admin_level= or amenity= or tourism= or shop= or historic=",
        "--drop-author",
        "--drop-version",
    ],
    "custom": [
        "--drop-author",
        "--drop-version",
    ],
}

CLEANUP_PROFILE_LABELS: dict[str, str] = {
    "none": "No cleanup",
    "metadata": "Metadata only",
    "roads-nature-poi": "Roads, nature & POI",
    "custom": "Custom...",
}

CLEANUP_GROUP_EXPRESSIONS: dict[str, str] = {
    "roads": "highway=",
    "railways": "railway=",
    "water": "waterway= or natural=water or natural=coastline",
    "places": "place= or boundary=administrative or admin_level=",
    "green": "natural=wood or natural=scrub or natural=heath or natural=grassland or natural=wetland or landuse=forest or landuse=meadow or landuse=grass or leisure=park or leisure=garden",
    "surfaces": "natural=beach or natural=sand or natural=shingle or natural=bare_rock or natural=scree or natural=mud or natural=fell",
    "farmland": "landuse=farmland",
    "poi": "amenity= or tourism= or shop= or historic=",
    "buildings": "building=",
    "power": "power=",
    "man_made": "man_made=",
    "parking": "amenity=parking",
    "service_roads": "highway=service",
    "short_ways": "--drop-ways-if-len=3",
}

CLEANUP_GROUP_LABELS: dict[str, str] = {
    "roads": "Roads and streets",
    "railways": "Railways",
    "water": "Water and coastlines",
    "places": "Settlements and boundaries",
    "green": "Forests and green zones",
    "surfaces": "Natural surfaces",
    "farmland": "Fields and farmland",
    "poi": "POI",
    "buildings": "Buildings",
    "power": "Power objects",
    "man_made": "Man-made objects",
    "parking": "Parking",
    "service_roads": "Service roads",
    "short_ways": "Short ways (≤3 nodes)",
}

DEFAULT_CUSTOM_CLEANUP_GROUPS = (
    "roads",
    "railways",
    "water",
    "places",
    "green",
    "surfaces",
    "poi",
)

@dataclass
class BuildOptions:
    script_root: Path
    input_path: Path | None = None
    preset_scope: str | None = None
    clip_bbox: str | None = None
    cleanup_profile: str = "none"
    cleanup_groups: tuple[str, ...] = DEFAULT_CUSTOM_CLEANUP_GROUPS
    transliterate_labels: bool = True
    output_name: str | None = None
    output_dir: Path = Path("output")
    work_dir: Path = Path("work")
    tools_dir: Path = Path("tools")
    java: str | None = None
    osmconvert: Path | None = None
    mm_gen_jar: Path | None = None
    osmfilter: Path | None = None
    remove_empty_tags: bool = False


def normalize_options(options: BuildOptions) -> BuildOptions:
    output_dir = ensure_directory(resolve_under(options.script_root, options.output_dir).resolve())
    work_dir = ensure_directory(resolve_under(options.script_root, options.work_dir).resolve())
    tools_dir = ensure_directory(resolve_under(options.script_root, options.tools_dir).resolve())
    input_path = options.input_path.expanduser().resolve() if options.input_path else None
    osmconvert = options.osmconvert.expanduser().resolve() if options.osmconvert else None
    mm_gen_jar = options.mm_gen_jar.expanduser().resolve() if options.mm_gen_jar else None
    java = str(Path(options.java).expanduser().resolve()) if options.java else None
    osmfilter = options.osmfilter.expanduser().resolve() if options.osmfilter else None
    return BuildOptions(
        script_root=options.script_root,
        input_path=input_path,
        preset_scope=options.preset_scope.strip() if options.preset_scope else None,
        clip_bbox=options.clip_bbox.strip() if options.clip_bbox else None,
        cleanup_profile=normalize_cleanup_profile(options.cleanup_profile),
        cleanup_groups=normalize_cleanup_groups(options.cleanup_groups),
        transliterate_labels=options.transliterate_labels,
        output_name=options.output_name,
        output_dir=output_dir,
        work_dir=work_dir,
        tools_dir=tools_dir,
        java=java,
        osmconvert=osmconvert,
        mm_gen_jar=mm_gen_jar,
        osmfilter=osmfilter,
        remove_empty_tags=options.remove_empty_tags,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a Magellan eXplorist 310 .imi map from a local OSM file.",
    )
    parser.add_argument("--input", type=Path, help="Path to a local .osm, .pbf, or .o5m file.")
    parser.add_argument(
        "--output-name",
        help="Output .imi file name. Defaults to the input file stem with .imi extension.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for the generated .imi file and mm.gen side files.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path("work"),
        help="Directory for converted intermediate files.",
    )
    parser.add_argument(
        "--tools-dir",
        type=Path,
        default=Path("tools"),
        help="Directory where external tools are stored.",
    )
    parser.add_argument("--java", help="Path to java.exe if Java is not on PATH.")
    parser.add_argument("--osmconvert", type=Path, help="Path to osmconvert executable.")
    parser.add_argument("--mm-gen-jar", type=Path, help="Path to mm.gen.jar.")
    parser.add_argument("--osmfilter", type=Path, help="Path to osmfilter.exe.")
    parser.add_argument("--clip-bbox", help="Bounding box for clipping.")
    parser.add_argument(
        "--cleanup-profile",
        choices=list(CLEANUP_PROFILE_ARGS),
        default="none",
        help="Cleanup profile for osmfilter: none, metadata, or roads-nature-poi.",
    )
    parser.add_argument(
        "--cleanup-groups",
        help="Comma-separated cleanup groups for the constructor profile, e.g. roads,water,poi.",
    )
    parser.add_argument(
        "--no-transliterate",
        action="store_true",
        help="Disable transliteration of non-Latin map labels.",
    )
    # Downloading by URL is disabled in offline-only mode.
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Open the graphical interface instead of running in command-line mode.",
    )
    return parser


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_under(base_dir: Path, path: Path) -> Path:
    return path if path.is_absolute() else base_dir / path


def print_step(message: str) -> None:
    print(f"[magellan] {message}")


def normalize_cleanup_profile(value: str | None) -> str:
    profile = (value or "none").strip().lower()
    return profile if profile in CLEANUP_PROFILE_ARGS else "none"


def normalize_cleanup_groups(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        raw_groups = [item.strip().lower() for item in value.split(",")]
    elif isinstance(value, (list, tuple, set)):
        raw_groups = [str(item).strip().lower() for item in value]
    else:
        raw_groups = list(DEFAULT_CUSTOM_CLEANUP_GROUPS)

    groups: list[str] = []
    for group in raw_groups:
        if group in CLEANUP_GROUP_EXPRESSIONS and group not in groups:
            groups.append(group)
    return tuple(groups or DEFAULT_CUSTOM_CLEANUP_GROUPS)


def build_cleanup_keep_expression(groups: tuple[str, ...]) -> str:
    return " or ".join(CLEANUP_GROUP_EXPRESSIONS[group] for group in groups)


def cleanup_profile_to_display(profile: str | None) -> str:
    normalized = normalize_cleanup_profile(profile)
    return CLEANUP_PROFILE_LABELS[normalized]


def cleanup_profile_from_display(value: str | None) -> str:
    if not value:
        return "none"
    stripped = value.strip()
    for profile, label in CLEANUP_PROFILE_LABELS.items():
        if stripped == label:
            return profile
    return normalize_cleanup_profile(stripped)


def settings_file_path(script_root: Path) -> Path:
    return script_root / APP_SETTINGS_FILENAME


def region_presets_dir_path(script_root: Path) -> Path:
    return script_root / REGION_PRESETS_DIRNAME


def scope_region_presets_file_path(script_root: Path, scope: str) -> Path:
    return region_presets_dir_path(script_root) / f"{normalize_scope_name(scope)}.json"


def default_settings_config() -> dict[str, object]:
    return {
        "input_path": "",
        "preset_scope": "default",
        "selected_region": "",
        "clip_bbox": "",
        "cleanup_profile": "none",
        "cleanup_groups": list(DEFAULT_CUSTOM_CLEANUP_GROUPS),
        "transliterate_labels": True,
        "output_name": "",
        "output_dir": "output",
        "work_dir": "work",
        "tools_dir": "tools",
        "java": "",
        "osmconvert": "",
        "mm_gen_jar": "",
    }


def save_settings_config(script_root: Path, config: dict[str, object]) -> None:
    path = settings_file_path(script_root)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)


def save_region_presets_config(script_root: Path, config: dict[str, object]) -> None:
    presets_dir = ensure_directory(region_presets_dir_path(script_root))
    scopes = config.get("scopes", {})
    if not isinstance(scopes, dict):
        scopes = {}

    existing_files = {path.name for path in presets_dir.glob("*.json")}
    expected_files: set[str] = set()
    for scope_name, scope_regions in scopes.items():
        if not isinstance(scope_regions, dict):
            continue
        scope = normalize_scope_name(str(scope_name))
        path = scope_region_presets_file_path(script_root, scope)
        expected_files.add(path.name)
        with path.open("w", encoding="utf-8") as handle:
            json.dump({str(k): str(v) for k, v in sorted(scope_regions.items())}, handle, ensure_ascii=False, indent=2)

    for file_name in existing_files - expected_files:
        (presets_dir / file_name).unlink()


def load_json_object(path: Path) -> dict[str, object] | None:
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as handle:
        loaded = json.load(handle)
    return loaded if isinstance(loaded, dict) else None


def load_scope_region_presets(path: Path) -> dict[str, str] | None:
    loaded = load_json_object(path)
    if loaded is None:
        return None
    return {str(k): str(v) for k, v in loaded.items()}


def load_settings_config(script_root: Path) -> dict[str, object]:
    loaded = load_json_object(settings_file_path(script_root))
    config = default_settings_config()
    if loaded:
        config.update(loaded)
    else:
        save_settings_config(script_root, config)
    return config


def load_region_presets_config(script_root: Path) -> dict[str, object]:
    scopes: dict[str, dict[str, str]] = {}
    presets_dir = ensure_directory(region_presets_dir_path(script_root))
    for preset_file in presets_dir.glob("*.json"):
        scope_regions = load_scope_region_presets(preset_file)
        if scope_regions is not None:
            scopes[preset_file.stem] = scope_regions
    return {"scopes": scopes}


def ensure_scope_region_presets_file(script_root: Path, scope: str) -> Path:
    path = scope_region_presets_file_path(script_root, scope)
    ensure_directory(path.parent)
    if not path.exists():
        with path.open("w", encoding="utf-8") as handle:
            json.dump({}, handle, ensure_ascii=False, indent=2)
    return path


def normalize_scope_name(value: str | None) -> str:
    if not value:
        return "default"
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "default"


def infer_scope_from_source(input_path: Path | None) -> str:
    source_name = ""
    if input_path:
        source_name = input_path.name
    if not source_name:
        return "default"

    source_name = source_name.lower()
    source_name = re.sub(r"\.(osm\.)?(o5m|pbf|xml)(\.(gz|bz2))?$", "", source_name)
    source_name = re.sub(r"\.(osm|o5m|xml)$", "", source_name)
    source_name = re.sub(r"[-_.]latest$", "", source_name)
    source_name = re.sub(r"[-_.]\d{6,8}$", "", source_name)
    source_name = re.sub(r"[-_.]20\d{2}[-_.]?\d{2}[-_.]?\d{2}$", "", source_name)
    source_name = re.sub(r"[-_.](map|extract|region)$", "", source_name)
    if "ukraine" in source_name:
        return "ukraine"
    return normalize_scope_name(source_name)


def should_transliterate_tag(key: str) -> bool:
    if key in TRANSLITERATED_TAG_KEYS:
        return True
    if key.startswith("name:") or key.endswith(":name"):
        return True
    return False


def transliterate_text(text: str) -> str:
    if not any(ord(char) > 127 for char in text):
        return text

    mapped = "".join(TRANSLITERATION_CHAR_MAP.get(char, char) for char in text)
    normalized = unicodedata.normalize("NFKD", mapped)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    ascii_text = re.sub(r"\s+", " ", ascii_text).strip()
    return ascii_text or text


def transliterate_osm_xml(input_file: Path, output_file: Path, log=print_step) -> int:
    log(f"Transliterating map labels: {input_file.name}")
    changed = 0
    root_tag = ""
    root_attrs = ""
    stack: list[ET.Element] = []

    try:
        with input_file.open("rb") as source, output_file.open("w", encoding="utf-8", newline="\n") as target:
            target.write('<?xml version="1.0" encoding="UTF-8"?>\n')
            context = ET.iterparse(source, events=("start", "end"))

            for event, element in context:
                if event == "start":
                    stack.append(element)
                    if len(stack) == 1:
                        root_tag = element.tag
                        root_attrs = " ".join(f"{name}={quoteattr(value)}" for name, value in element.attrib.items())
                        target.write(f"<{root_tag}")
                        if root_attrs:
                            target.write(f" {root_attrs}")
                        target.write(">\n")
                    continue

                if len(stack) == 2:
                    for tag in element.iter("tag"):
                        key = tag.attrib.get("k", "")
                        value = tag.attrib.get("v")
                        if not value or not should_transliterate_tag(key):
                            continue
                        transliterated = transliterate_text(value)
                        if transliterated != value:
                            tag.set("v", transliterated)
                            changed += 1

                    target.write(ET.tostring(element, encoding="unicode"))
                    target.write("\n")
                    element.clear()

                stack.pop()

            if root_tag:
                target.write(f"</{root_tag}>\n")
    except Exception as exc:
        # Если XML повреждён или произошла другая ошибка при разборе — логируем и возвращаем код,
        # означающий отказ от транслитерации. Это покрывает ET.ParseError и ExpatError и другие ошибки парсинга.
        log(f"Transliteration skipped: XML parse error in {input_file.name}: {exc}")
        return -1

    log(f"Transliteration finished, tags changed: {changed}")
    return changed


def transliterate_map_labels(osmconvert_path: Path, input_file: Path, work_dir: Path, log=print_step) -> Path:
    osm_xml_file = work_dir / f"{input_file.stem}_labels.osm"
    transliterated_xml_file = work_dir / f"{input_file.stem}_labels_translit.osm"
    transliterated_o5m_file = work_dir / f"{input_file.stem}_labels_translit.o5m"
    run_command([str(osmconvert_path), str(input_file), f"-o={osm_xml_file}"], log=log)
    result = transliterate_osm_xml(osm_xml_file, transliterated_xml_file, log)
    if result == -1:
        # Transliteraton failed due to parse error — skip and return original o5m
        log("Transliteration skipped due to XML parse error; continuing with original .o5m")
        return input_file
    run_command([str(osmconvert_path), str(transliterated_xml_file), f"-o={transliterated_o5m_file}"], log=log)
    return transliterated_o5m_file.resolve()


# Network/download support removed — offline-only mode


def ensure_downloaded_tool(explicit_path: Path | None, tools_dir: Path, filename: str, url: str, log=print_step) -> Path:
    if explicit_path:
        resolved = explicit_path.expanduser().resolve()
        if not resolved.exists():
            if filename.lower().startswith("osmconvert"):
                raise FileNotFoundError(
                    f"Tool not found: {resolved}\n\nA local file {filename} is required (with large file support). "
                    f"See the 'Работа с инструментами' section in README.md for recommended sources."
                )
            else:
                raise FileNotFoundError(
                    f"Tool not found: {resolved}\n\nA local file {filename} is required. "
                    f"See the 'Работа с инструментами' section in README.md for recommended sources."
                )
        return resolved

    # Automatic download is disabled — manual selection only
    tool_path = tools_dir / filename
    if not tool_path.exists():
        if filename.lower().startswith("osmconvert"):
            raise FileNotFoundError(
                f"Tool not found: {tool_path}\n\nA local file {filename} is required (with large file support). "
                f"See the 'Работа с инструментами' section in README.md for recommended sources."
            )
        else:
            raise FileNotFoundError(
                f"Tool not found: {tool_path}\n\nA local file {filename} is required. "
                f"See the 'Работа с инструментами' section in README.md for recommended sources."
            )
    return tool_path.resolve()


def find_optional_tool(filename: str, *directories: Path) -> Path | None:
    for directory in directories:
        candidate = directory / filename
        if candidate.exists():
            return candidate.resolve()
    return None


def resolve_java(java_override: str | None) -> str:
    if java_override:
        java_path = Path(java_override).expanduser().resolve()
        if not java_path.exists():
            raise FileNotFoundError(f"Java executable not found: {java_path}")
        return str(java_path)

    java_on_path = shutil.which("java")
    if java_on_path:
        return java_on_path

    raise RuntimeError(
        "Java 8+ was not found. Install Java and ensure 'java' is on PATH, or pass --java C:/path/to/java.exe"
    )


 


def resolve_input_file(options: BuildOptions, log=print_step) -> Path:
    if options.input_path:
        input_path = options.input_path.expanduser().resolve()
        if not input_path.exists():
            raise FileNotFoundError(f"Input file not found: {input_path}")
        return input_path

    # Offline-only mode: downloading by URL is disabled.
    raise ValueError("A local input file is required; downloading by URL is disabled in offline-only mode.")


def run_command(command: list[str], cwd: Path | None = None, log=print_step) -> str:
    import os
    log("Running: " + " ".join(str(part) for part in command))
    log(f"Current working directory: {os.getcwd()}")
    log(f"Command[0] (osmconvert path): {command[0]}")
    if len(command) > 1:
        log(f"Command[1] (input file): {command[1]}")
    startupinfo = None
    creationflags = 0
    if sys.platform.startswith("win") and getattr(sys, 'frozen', False):
        # Suppress console window in PyInstaller binary
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        creationflags = subprocess.CREATE_NO_WINDOW
    # Всегда использовать cwd=script_root (корень проекта), если не задано явно
    # import sys удалён, используется глобальный импорт
    if cwd is None:
        # Определяем корень проекта так же, как в main()
        if getattr(sys, 'frozen', False):
            script_root = Path(sys.executable).resolve().parent
        else:
            script_root = Path(__file__).resolve().parent
        cwd = script_root
    completed = subprocess.run(
        command,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
        startupinfo=startupinfo,
        creationflags=creationflags,
    )
    if completed.stdout:
        log(completed.stdout.rstrip())
        # Логировать вывод в файл при запуске из EXE для диагностики
        if getattr(sys, 'frozen', False):
            try:
                with open('osmconvert_output.log', 'w', encoding='utf-8', errors='ignore') as f:
                    f.write(completed.stdout)
            except Exception as e:
                pass
    # Дополнительное логирование: существование и размер выходного файла
    # Если команда содержит -o= или --out-o5m, логируем размер выходного файла
    import re, os
    for part in command:
        m = re.match(r"-o=(.+)", part)
        if m:
            out_path = m.group(1)
            if os.path.exists(out_path):
                try:
                    size = os.path.getsize(out_path)
                    log(f"Output file exists: {out_path}, size: {size} bytes")
                except Exception:
                    log(f"Output file exists: {out_path}, but size is unavailable")
            else:
                log(f"Output file does NOT exist: {out_path}")
        m2 = re.match(r"--out-o5m", part)
        if m2:
            # Следующий аргумент после --out-o5m может быть -o=...
            idx = command.index(part)
            if idx + 1 < len(command):
                next_part = command[idx + 1]
                m = re.match(r"-o=(.+)", next_part)
                if m:
                    out_path = m.group(1)
                    if os.path.exists(out_path):
                        try:
                            size = os.path.getsize(out_path)
                            log(f"Output file exists: {out_path}, size: {size} bytes")
                        except Exception:
                            log(f"Output file exists: {out_path}, but size is unavailable")
                    else:
                        log(f"Output file does NOT exist: {out_path}")
    if completed.returncode != 0:
        message = f"Command failed with exit code {completed.returncode}"
        if completed.stdout:
            message = f"{message}: {completed.stdout.strip().splitlines()[-1]}"
        raise RuntimeError(message)
    return completed.stdout


def parse_statistics_bbox(stats_output: str) -> tuple[str, str, str, str]:
    patterns = {
        "lon_min": r"lon min:\s*([-+]?\d+(?:\.\d+)?)",
        "lon_max": r"lon max:\s*([-+]?\d+(?:\.\d+)?)",
        "lat_min": r"lat min:\s*([-+]?\d+(?:\.\d+)?)",
        "lat_max": r"lat max:\s*([-+]?\d+(?:\.\d+)?)",
    }
    values: dict[str, str] = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, stats_output)
        if not match:
            raise ValueError(f"Could not find {key} in osmconvert statistics output.")
        values[key] = match.group(1)
    return values["lat_min"], values["lon_min"], values["lat_max"], values["lon_max"]


def parse_clip_bbox(clip_bbox: str) -> tuple[str, str, str, str]:
    parts = [part.strip() for part in clip_bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("Координаты области должны быть в формате minLon,minLat,maxLon,maxLat.")

    try:
        min_lon, min_lat, max_lon, max_lat = (float(part) for part in parts)
    except ValueError as exc:
        raise ValueError("Координаты области должны быть числами.") from exc

    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
        raise ValueError("Долгота должна быть в диапазоне от -180 до 180.")
    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        raise ValueError("Широта должна быть в диапазоне от -90 до 90.")
    if min_lon >= max_lon or min_lat >= max_lat:
        raise ValueError("Координаты области должны удовлетворять условию min < max.")

    return parts[0], parts[1], parts[2], parts[3]


def bbox_intersects(
    map_bbox: tuple[str, str, str, str],
    clip_bbox: tuple[str, str, str, str],
) -> bool:
    map_min_lat, map_min_lon, map_max_lat, map_max_lon = (float(value) for value in map_bbox)
    clip_min_lon, clip_min_lat, clip_max_lon, clip_max_lat = (float(value) for value in clip_bbox)

    return not (
        clip_max_lon < map_min_lon
        or clip_min_lon > map_max_lon
        or clip_max_lat < map_min_lat
        or clip_min_lat > map_max_lat
    )


def compute_bbox(osmconvert_path: Path, input_file: Path, log=print_step) -> tuple[str, str, str, str]:
    output = run_command([str(osmconvert_path), str(input_file), "--out-statistics"], log=log)
    bbox = parse_statistics_bbox(output)
    log(f"Bounding box: minLat={bbox[0]}, minLon={bbox[1]}, maxLat={bbox[2]}, maxLon={bbox[3]}")
    return bbox


def clip_region_to_o5m(
    osmconvert_path: Path,
    input_file: Path,
    work_dir: Path,
    clip_bbox: tuple[str, str, str, str],
    log=print_step,
) -> Path:
    bbox_arg = ",".join(clip_bbox)
    clipped_file = work_dir / f"{input_file.stem}_region.o5m"
    run_command(
        [
            str(osmconvert_path),
            str(input_file),
            f"-b={bbox_arg}",
            "--complete-ways",
            "--complete-multipolygons",
            "--complete-boundaries",
            f"-o={clipped_file}",
        ],
        log=log,
    )
    return clipped_file.resolve()


def convert_to_o5m(osmconvert_path: Path, input_file: Path, work_dir: Path, log=print_step) -> Path:
    if input_file.suffix.lower() == ".o5m":
        log("Input is already .o5m, conversion skipped")
        return input_file

    o5m_file = work_dir / f"{input_file.stem}.o5m"
    run_command([str(osmconvert_path), str(input_file), f"-o={o5m_file}"], log=log)
    return o5m_file.resolve()


def cleanup_o5m_file(
    osmconvert_path: Path,
    input_file: Path,
    work_dir: Path,
    tools_dir: Path,
    cleanup_profile: str,
    cleanup_groups: tuple[str, ...],
    log=print_step,
) -> Path:
    profile = normalize_cleanup_profile(cleanup_profile)
    if profile == "none":
        return input_file
    # Использовать пользовательский путь, если задан, иначе автозагрузка
    import inspect
    normalized = None
    for frame in inspect.stack():
        if 'normalized' in frame.frame.f_locals:
            normalized = frame.frame.f_locals['normalized']
            break
    user_osmfilter = None
    if normalized and getattr(normalized, 'osmfilter', None):
        user_osmfilter = normalized.osmfilter
    osmfilter_path = ensure_downloaded_tool(
        user_osmfilter, tools_dir, "osmfilter.exe", log
    )
    output_file = work_dir / f"{input_file.stem}_{profile}.o5m"
    args = [str(osmfilter_path), str(input_file)]
    if profile == "custom":
        groups = normalize_cleanup_groups(cleanup_groups)
        # Разделить фильтры на --keep=... и специальные (drop-ways-if-len)
        keep_parts = []
        extra_args = []
        for group in groups:
            expr = CLEANUP_GROUP_EXPRESSIONS[group]
            if expr.startswith("--drop-ways-if-len"):
                extra_args.append(expr)
            elif expr.startswith("--"):
                extra_args.append(expr)
            else:
                keep_parts.append(expr)
        if keep_parts:
            args.append(f"--keep={' or '.join(keep_parts)}")
        args.extend(extra_args)
    args.extend(CLEANUP_PROFILE_ARGS[profile])
    args.extend(["--out-o5m", f"-o={output_file}"])
    log(f"Применяю профиль очистки через osmfilter: {CLEANUP_PROFILE_LABELS[profile]}")
    if profile == "custom":
        selected = ", ".join(CLEANUP_GROUP_LABELS[group] for group in normalize_cleanup_groups(cleanup_groups))
        log(f"Группы конструктора: {selected}")
    run_command(args, log=log)
    return output_file.resolve()


def build_output_name(input_file: Path, output_name: str | None) -> str:
    if output_name:
        return output_name if output_name.lower().endswith(".imi") else f"{output_name}.imi"
    return f"{input_file.stem}.imi"


def cleanup_output_directory(output_dir: Path, log=print_step) -> None:
    removed_files = 0
    removed_dirs = 0
    for item in output_dir.iterdir():
        if item.is_file() and item.suffix.lower() == ".imi":
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
            removed_dirs += 1
            continue
        if item.exists():
            item.unlink(missing_ok=True)
            removed_files += 1

    if removed_files or removed_dirs:
        log(
            f"Очистка output завершена: удалено файлов {removed_files}, папок {removed_dirs}. "
            "Оставлены только .imi файлы."
        )


def run_mm_gen(
    java_executable: str,
    mm_gen_jar: Path,
    o5m_file: Path,
    output_dir: Path,
    output_name: str,
    bbox: tuple[str, str, str, str],
    log=print_step,
) -> Path:
    ensure_directory(output_dir)
    cleanup_output_directory(output_dir, log)
    bbox_arg = ",".join(bbox)
    try:
        run_command(
            [
                java_executable,
                "-jar",
                str(mm_gen_jar),
                "-i",
                str(o5m_file),
                "-o",
                output_name,
                "-t",
                str(output_dir),
                "-b",
                bbox_arg,
            ],
            cwd=output_dir,
            log=log,
        )
    except RuntimeError as exc:
        if output_dir.exists():
            contents = ", ".join(sorted(item.name for item in output_dir.iterdir()))
            if contents:
                raise RuntimeError(f"{exc}\nmm.gen output directory contents: {contents}") from exc
        raise
    output_file = output_dir / output_name
    if not output_file.exists():
        raise RuntimeError(
            f"mm.gen finished without creating the expected output file: {output_file}"
        )
    cleanup_output_directory(output_dir, log)
    return output_file.resolve()



# New build_map with progress status
def build_map(options: BuildOptions, log=print_step) -> Path:
    normalized = normalize_options(options)
    log("Checking tools...")
    osmconvert_path = ensure_downloaded_tool(
        normalized.osmconvert,
        normalized.tools_dir,
        "osmconvert64.exe",
        log,
    )
    mm_gen_jar = ensure_downloaded_tool(
        normalized.mm_gen_jar,
        normalized.tools_dir,
        "mm.gen.jar",
        log,
    )
    log("Checking Java...")
    java_executable = resolve_java(normalized.java)
    log("Resolving input file...")
    input_file = resolve_input_file(normalized, log)
    if normalized.clip_bbox:
        log("Parsing and checking region bbox...")
        clip_bbox = parse_clip_bbox(normalized.clip_bbox)
        log("Computing map bounding box...")
        source_bbox = compute_bbox(osmconvert_path, input_file, log)
        if not bbox_intersects(source_bbox, clip_bbox):
            raise ValueError(
                "Selected region does not intersect with the map. Check preset or clear region selection."
            )
        log(
            f"Clipping region: minLon={clip_bbox[0]}, minLat={clip_bbox[1]}, maxLon={clip_bbox[2]}, maxLat={clip_bbox[3]}"
        )
        log("Clipping region in OSM file...")
        o5m_file = clip_region_to_o5m(osmconvert_path, input_file, normalized.work_dir, clip_bbox, log)
    else:
        log("Converting input to .o5m format if needed...")
        o5m_file = convert_to_o5m(osmconvert_path, input_file, normalized.work_dir, log)
    log("Filtering map data (cleanup)...")
    # Если профиль не 'none', обычная фильтрация
    if normalized.cleanup_profile != "none":
        o5m_file = cleanup_o5m_file(
            osmconvert_path,
            o5m_file,
            normalized.work_dir,
            normalized.tools_dir,
            normalized.cleanup_profile,
            normalized.cleanup_groups,
            log,
        )
    # Если remove_empty_tags включён — всегда выполняем очистку пустых тегов
    if normalized.remove_empty_tags:
        log("Removing empty tags from OSM XML...")
        osm_file = o5m_file.with_suffix('.filtered.osm')
        o5m_clean = o5m_file.with_suffix('.clean.o5m')
        # o5m -> osm
        run_opts = {}
        if sys.platform.startswith("win") and getattr(sys, 'frozen', False):
            import subprocess as _subp
            si = _subp.STARTUPINFO()
            si.dwFlags |= _subp.STARTF_USESHOWWINDOW
            run_opts["startupinfo"] = si
            run_opts["creationflags"] = _subp.CREATE_NO_WINDOW
        from subprocess import run
        run([str(osmconvert_path), str(o5m_file), f'-o={osm_file}'], check=True, **run_opts)
        # Вызов фильтрации напрямую через импортируемую функцию
        remove_empty_tags_from_osm(osm_file, osm_file)
        # osm -> o5m
        run([str(osmconvert_path), str(osm_file), f'-o={o5m_clean}'], check=True, **run_opts)
        o5m_file = o5m_clean
    if normalized.transliterate_labels:
        log("Transliterating map labels...")
        o5m_file = transliterate_map_labels(osmconvert_path, o5m_file, normalized.work_dir, log)
    log("Computing bounding box for output...")
    bbox = compute_bbox(osmconvert_path, o5m_file, log)
    output_name = build_output_name(input_file, normalized.output_name)
    log("Generating IMI file...")
    result = run_mm_gen(
        java_executable,
        mm_gen_jar,
        o5m_file,
        normalized.output_dir,
        output_name,
        bbox,
        log,
    )
    log("Done! IMI file generated.")
    return result


class MagellanBuilderApp:
    def __init__(self, root: tk.Tk, script_root: Path) -> None:
        self.root = root
        self.script_root = script_root
        self.worker: threading.Thread | None = None
        self.region_editor: tk.Toplevel | None = None
        self.settings_config = load_settings_config(script_root)
        self.region_presets_config = load_region_presets_config(script_root)
        self.active_scope = "default"
        self.region_presets: dict[str, str] = {}
        self._suspend_source_tracking = True
        self._mousewheel_bound = False

        self.root.title("IMI Map Builder for Magellan eXplorist 310")
        self.root.geometry("780x700")
        self.root.minsize(700, 620)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # source selection removed: app is offline-only and accepts local files only
        self.input_var = tk.StringVar()
        self.preset_scope_var = tk.StringVar(value="default")
        self.selected_region_var = tk.StringVar()
        self.clip_bbox_var = tk.StringVar()
        self.cleanup_profile_var = tk.StringVar(value="none")
        self.cleanup_group_vars = {key: tk.BooleanVar(value=key in DEFAULT_CUSTOM_CLEANUP_GROUPS) for key in CLEANUP_GROUP_LABELS}
        self.transliterate_var = tk.BooleanVar(value=True)
        self.remove_empty_tags_var = tk.BooleanVar(value=False)
        self.output_name_var = tk.StringVar()
        self.output_dir_var = tk.StringVar(value=str(script_root / "output"))
        self.work_dir_var = tk.StringVar(value=str(script_root / "work"))
        self.tools_dir_var = tk.StringVar(value=str(script_root / "tools"))
        self.java_var = tk.StringVar()
        self.osmconvert_var = tk.StringVar()
        self.mm_gen_var = tk.StringVar()
        self.osmfilter_var = tk.StringVar()
        # keep_download_var removed for strict offline mode
        self.status_var = tk.StringVar(value="Готово")
        self.scope_file_hint_var = tk.StringVar()
        self.advanced_tools_toggle_var = tk.StringVar(value="Show tools and paths")
        self.log_toggle_var = tk.StringVar(value="Show log")
        self.advanced_tools_visible = False
        self.log_visible = False

        self._build_ui()
        self._load_settings_into_form()
        self.input_var.trace_add("write", self._on_source_fields_changed)
        self._suspend_source_tracking = False
        self._sync_scope_from_source()

        # Timer for status bar
        self._timer_running = False
        self._timer_start = None
        self._timer_job = None
        self._toggle_source_mode()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        container = ttk.Frame(self.root)
        container.grid(sticky="nsew")
        container.columnconfigure(0, weight=1)
        container.rowconfigure(0, weight=1)

        self.main_canvas = tk.Canvas(container, highlightthickness=0)
        self.main_canvas.grid(row=0, column=0, sticky="nsew")
        main_scrollbar = ttk.Scrollbar(container, orient="vertical", command=self.main_canvas.yview)
        main_scrollbar.grid(row=0, column=1, sticky="ns")
        self.main_canvas.configure(yscrollcommand=main_scrollbar.set)

        frame = ttk.Frame(self.main_canvas, padding=16)
        frame.columnconfigure(1, weight=1)
        self.main_canvas_window = self.main_canvas.create_window((0, 0), window=frame, anchor="nw")
        frame.bind("<Configure>", self._on_main_frame_configure)
        self.main_canvas.bind("<Configure>", self._on_main_canvas_configure)
        self.main_canvas.bind("<Enter>", self._bind_main_mousewheel)
        self.main_canvas.bind("<Leave>", self._unbind_main_mousewheel)

        ttk.Label(
            frame,
            text="IMI Map Builder for Magellan eXplorist 310",
            font=("Segoe UI", 15, "bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))

        source_frame = ttk.LabelFrame(frame, text="Map Source", padding=12)
        source_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
        source_frame.columnconfigure(1, weight=1)

        ttk.Label(source_frame, text="Supported input types: .osm, .pbf, .o5m").grid(row=0, column=0, sticky="w")
        ttk.Entry(source_frame, textvariable=self.input_var, width=44).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(source_frame, text="Browse...", command=self._browse_input_file).grid(row=1, column=2, padx=(8, 0), pady=(6, 0))

        # Download by URL has been disabled in offline-only mode.


        self.main_notebook = ttk.Notebook(frame)
        self.main_notebook.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.main_notebook.bind("<<NotebookTabChanged>>", lambda e: self._update_notebook_height())

        self.regions_tab = ttk.Frame(self.main_notebook, padding=12)
        self.regions_tab.columnconfigure(0, weight=1)
        self.cleanup_tab = ttk.Frame(self.main_notebook, padding=12)
        self.cleanup_tab.columnconfigure(1, weight=1)
        self.main_notebook.add(self.regions_tab, text="Regions")
        self.main_notebook.add(self.cleanup_tab, text="Cleanup")

        region_frame = ttk.LabelFrame(self.regions_tab, text="Preset Regions", padding=10)
        region_frame.grid(row=0, column=0, sticky="ew")
        region_frame.columnconfigure(0, weight=0)
        region_frame.columnconfigure(1, weight=1)
        region_frame.columnconfigure(2, weight=0)

        # Первая строка: набор пресетов
        ttk.Label(region_frame, text="Preset set").grid(row=0, column=0, sticky="w")
        self.scope_entry = ttk.Entry(region_frame, textvariable=self.preset_scope_var, width=30)
        self.scope_entry.grid(row=0, column=1, sticky="ew")
        self.preset_scope_var.trace_add("write", self._on_scope_changed)
        self.scope_entry.bind("<Return>", lambda event: self._apply_scope_change())
        self.scope_entry.bind("<FocusOut>", lambda event: self._apply_scope_change())
        ttk.Label(region_frame, text="Press Enter or leave field.").grid(row=0, column=2, sticky="w", padx=(8, 0))

        # Вторая строка: файл набора
        ttk.Label(region_frame, textvariable=self.scope_file_hint_var, wraplength=600).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # Третья строка: область и редактор
        ttk.Label(region_frame, text="Region").grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.region_combo = ttk.Combobox(region_frame, textvariable=self.selected_region_var, state="readonly", width=30)
        self.region_combo.grid(row=2, column=1, sticky="ew", pady=(10, 0))
        self.region_combo.bind("<<ComboboxSelected>>", self._apply_selected_region)
        ttk.Button(region_frame, text="Region editor...", command=self._open_region_editor).grid(row=2, column=2, padx=(8, 0), pady=(10, 0))

        # Четвёртая строка: подсказка
        ttk.Label(region_frame, text="Selection from the list is applied immediately.", wraplength=600).grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        ttk.Checkbutton(
            self.cleanup_tab,
            text="Transliterate non-Latin labels to Latin",
            variable=self.transliterate_var,
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        # ...existing code...
        ttk.Label(self.cleanup_tab, text="Cleanup profile").grid(row=1, column=0, sticky="w", pady=(8, 0))
        cleanup_combo = ttk.Combobox(
            self.cleanup_tab,
            textvariable=self.cleanup_profile_var,
            state="readonly",
            width=32,
            values=list(CLEANUP_PROFILE_LABELS.values()),
        )
        cleanup_combo.grid(row=1, column=1, sticky="ew", pady=(8, 0))
        cleanup_combo.bind("<<ComboboxSelected>>", lambda event: [self._toggle_cleanup_constructor(), self._update_notebook_height()])

        ttk.Label(
            self.cleanup_tab,
            text="Select a ready-made profile or enable only the required object groups.",
            wraplength=520,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

        self.cleanup_constructor_frame = ttk.LabelFrame(self.cleanup_tab, text="Cleanup constructor", padding=10)
        for col in range(3):
            self.cleanup_constructor_frame.columnconfigure(col, weight=1)
        num_cols = 3
        for index, (group, label) in enumerate(CLEANUP_GROUP_LABELS.items()):
            row = index // num_cols
            column = index % num_cols
            ttk.Checkbutton(
                self.cleanup_constructor_frame,
                text=label,
                variable=self.cleanup_group_vars[group],
            ).grid(row=row, column=column, sticky="w", padx=(0, 12), pady=(2, 2))
        # Поясняющая надпись — отдельной строкой под чекбоксами
        last_row = (len(CLEANUP_GROUP_LABELS) + num_cols - 1) // num_cols
        ttk.Label(
            self.cleanup_constructor_frame,
            text="Checked groups are combined into a single osmfilter filter.",
            wraplength=420,
        ).grid(row=last_row, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # ...existing code...

        # Чекбокс удаления пустых тегов — в самом низу вкладки Cleanup
        ttk.Checkbutton(
            self.cleanup_tab,
            text="Remove empty tags after filtering",
            variable=self.remove_empty_tags_var,
        ).grid(row=99, column=0, columnspan=2, sticky="w", pady=(16, 0))


        output_frame = ttk.LabelFrame(frame, text="Result and working folders", padding=12)
        output_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        output_frame.columnconfigure(1, weight=1)
        # Имя выходного файла
        ttk.Label(output_frame, text="Output .imi name").grid(row=0, column=0, sticky="w", pady=(0, 0))
        output_name_entry = ttk.Entry(output_frame, textvariable=self.output_name_var)
        output_name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 0), pady=(0, 0))
        # Папка результата
        ttk.Label(output_frame, text="Output folder").grid(row=1, column=0, sticky="w", pady=(8, 0))
        output_dir_entry = ttk.Entry(output_frame, textvariable=self.output_dir_var)
        output_dir_entry.grid(row=1, column=1, sticky="ew", padx=(0, 0), pady=(8, 0))
        ttk.Button(output_frame, text="Browse...", command=self._browse_output_dir).grid(row=1, column=2, padx=(8, 0), pady=(8, 0))
        # Рабочая папка
        ttk.Label(output_frame, text="Working folder").grid(row=2, column=0, sticky="w", pady=(8, 0))
        work_dir_entry = ttk.Entry(output_frame, textvariable=self.work_dir_var)
        work_dir_entry.grid(row=2, column=1, sticky="ew", padx=(0, 0), pady=(8, 0))
        ttk.Button(output_frame, text="Browse...", command=self._browse_work_dir).grid(row=2, column=2, padx=(8, 0), pady=(8, 0))
        # Удалено: неэффективное вычисление и установка ширины entry. Используйте sticky="ew" и columnconfigure для адаптивной ширины.

        ttk.Button(frame, textvariable=self.advanced_tools_toggle_var, command=self._toggle_advanced_tools).grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 0))

        self.advanced_tools_frame = ttk.LabelFrame(frame, text="Tools and paths", padding=12)
        self.advanced_tools_frame.columnconfigure(1, weight=1)
        self._add_path_row(self.advanced_tools_frame, 0, "Tools folder", self.tools_dir_var, self._browse_tools_dir, is_dir=True)
        ttk.Label(
            self.advanced_tools_frame,
            text="Autodetect: osmfilter.exe, and if the fields below are empty — also osmconvert and mm.gen.",
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self._add_path_row(self.advanced_tools_frame, 2, "Path to java.exe", self.java_var, self._browse_java)
        self._add_path_row(self.advanced_tools_frame, 3, "osmconvert.exe", self.osmconvert_var, self._browse_osmconvert)
        self._add_path_row(self.advanced_tools_frame, 4, "mm.gen.jar", self.mm_gen_var, self._browse_mmgen)


        self._add_path_row(self.advanced_tools_frame, 5, "osmfilter.exe", self.osmfilter_var, self._browse_osmfilter)

        # --- Перемещено ниже блока output_frame ---
        action_frame = ttk.Frame(frame)
        action_frame.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(16, 10))
        action_frame.columnconfigure(0, weight=1)
        self.start_button = ttk.Button(action_frame, text="Build map", command=self._start_build)
        self.start_button.grid(row=0, column=0, sticky="w")

        # Статус-бар внизу окна (через grid)
        self.statusbar = ttk.Label(frame, textvariable=self.status_var, anchor="w", relief="sunken", padding=(8, 2))
        self.statusbar.grid(row=99, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        frame.rowconfigure(99, weight=0)


        log_controls_frame = ttk.Frame(frame)
        log_controls_frame.grid(row=7, column=0, columnspan=3, sticky="w")
        ttk.Button(log_controls_frame, textvariable=self.log_toggle_var, command=self._toggle_log_panel).pack(side="left")
        ttk.Label(log_controls_frame, text="Log height:").pack(side="left", padx=(10, 0))
        self.log_height_var = tk.IntVar(value=6)
        log_height_spin = ttk.Spinbox(log_controls_frame, from_=4, to=30, width=3, textvariable=self.log_height_var, command=self._on_log_height_change)
        log_height_spin.pack(side="left")

        self.log_frame = ttk.LabelFrame(frame, text="Log", padding=10)
        self.log_frame.columnconfigure(0, weight=1)
        self.log_frame.rowconfigure(0, weight=1)
        self.log_text = tk.Text(self.log_frame, wrap="word", height=self.log_height_var.get(), state="disabled")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(self.log_frame, orient="vertical", command=self.log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)

    def _on_log_height_change(self):
        # Меняет высоту log_text при изменении Spinbox
        new_height = self.log_height_var.get()
        self.log_text.config(height=new_height)



    def _browse_osmfilter(self) -> None:
        self._browse_file(self.osmfilter_var, "Select osmfilter.exe", [("Programs", "*.exe"), ("All files", "*.*")])

    def _load_settings_into_form(self) -> None:
        self._suspend_source_tracking = True
        try:
            settings = self.settings_config
            # source_mode removed in offline-only mode
            self.input_var.set(str(settings.get("input_path", "")))
            self.preset_scope_var.set(str(settings.get("preset_scope", "default")))
            self.selected_region_var.set(str(settings.get("selected_region", "")))
            self.clip_bbox_var.set(str(settings.get("clip_bbox", "")))
            self.cleanup_profile_var.set(cleanup_profile_to_display(str(settings.get("cleanup_profile", "none"))))
            self.transliterate_var.set(bool(settings.get("transliterate_labels", True)))
            self.output_name_var.set(str(settings.get("output_name", "")))
            self.output_dir_var.set(str(resolve_under(self.script_root, Path(str(settings.get("output_dir", "output"))))))
            self.work_dir_var.set(str(resolve_under(self.script_root, Path(str(settings.get("work_dir", "work"))))))
            self.tools_dir_var.set(str(resolve_under(self.script_root, Path(str(settings.get("tools_dir", "tools"))))))
            self.java_var.set(str(settings.get("java", "")))
            self.osmconvert_var.set(str(settings.get("osmconvert", "")))
            self.mm_gen_var.set(str(settings.get("mm_gen_jar", "")))
            self.osmfilter_var.set(str(settings.get("osmfilter", "")))
            # keep_existing_download removed in strict offline mode
            cleanup_groups = normalize_cleanup_groups(settings.get("cleanup_groups", list(DEFAULT_CUSTOM_CLEANUP_GROUPS)))
            for group, variable in self.cleanup_group_vars.items():
                variable.set(group in cleanup_groups)
            self._toggle_cleanup_constructor()
        finally:
            self._suspend_source_tracking = False

    def _get_scope_presets(self, scope: str) -> dict[str, str]:
        scopes = self.region_presets_config.get("scopes", {})
        if not isinstance(scopes, dict):
            return {}
        scope_presets = scopes.get(scope, {})
        return dict(scope_presets) if isinstance(scope_presets, dict) else {}

    def _set_scope_presets(self, scope: str, presets: dict[str, str]) -> None:
        scopes = self.region_presets_config.setdefault("scopes", {})
        assert isinstance(scopes, dict)
        scopes[scope] = dict(sorted(presets.items()))

    def _current_source_scope(self) -> str:
        input_path = Path(self.input_var.get().strip()) if self.input_var.get().strip() else None
        return infer_scope_from_source(input_path)

    def _sync_scope_from_source(self) -> None:
        inferred = self._current_source_scope()
        self.preset_scope_var.set(inferred)
        self._apply_scope_change()

    def _toggle_advanced_tools(self) -> None:
        self.advanced_tools_visible = not self.advanced_tools_visible
        if self.advanced_tools_visible:
            self.advanced_tools_frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            self.advanced_tools_toggle_var.set("Hide tools and paths")
        else:
            self.advanced_tools_frame.grid_remove()
            self.advanced_tools_toggle_var.set("Show tools and paths")


    def _toggle_cleanup_constructor(self) -> None:
        profile = cleanup_profile_from_display(self.cleanup_profile_var.get())
        if profile == "custom":
            self.cleanup_constructor_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        else:
            self.cleanup_constructor_frame.grid_remove()

    def _update_notebook_height(self):
        # Dynamically set notebook height to fit current tab only
        current_tab = self.main_notebook.select()
        tab_widget = self.root.nametowidget(current_tab)
        tab_widget.update_idletasks()
        req_height = tab_widget.winfo_reqheight()
        self.main_notebook.configure(height=req_height)

    def _toggle_log_panel(self) -> None:
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.log_frame.grid(row=8, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
            self.log_toggle_var.set("Hide log")
        else:
            self.log_frame.grid_remove()
            self.log_toggle_var.set("Show log")

    def _on_main_frame_configure(self, event: tk.Event) -> None:
        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))

    def _on_main_canvas_configure(self, event: tk.Event) -> None:
        self.main_canvas.itemconfigure(self.main_canvas_window, width=event.width)

    def _bind_main_mousewheel(self, _event: tk.Event) -> None:
        if self._mousewheel_bound:
            return
        self.root.bind_all("<MouseWheel>", self._on_main_mousewheel)
        self.root.bind_all("<Button-4>", self._on_main_mousewheel)
        self.root.bind_all("<Button-5>", self._on_main_mousewheel)
        self._mousewheel_bound = True

    def _unbind_main_mousewheel(self, _event: tk.Event) -> None:
        if not self._mousewheel_bound:
            return
        self.root.unbind_all("<MouseWheel>")
        self.root.unbind_all("<Button-4>")
        self.root.unbind_all("<Button-5>")
        self._mousewheel_bound = False

    def _on_main_mousewheel(self, event: tk.Event) -> None:
        if getattr(event, "delta", 0):
            self.main_canvas.yview_scroll(int(-event.delta / 120), "units")
            return
        if getattr(event, "num", None) == 4:
            self.main_canvas.yview_scroll(-1, "units")
        elif getattr(event, "num", None) == 5:
            self.main_canvas.yview_scroll(1, "units")

    def _update_scope_file_hint(self) -> None:
        scope = normalize_scope_name(self.preset_scope_var.get())
        preset_path = scope_region_presets_file_path(self.script_root, scope)
        try:
            hint_path = preset_path.relative_to(self.script_root)
        except ValueError:
            hint_path = preset_path
        self.scope_file_hint_var.set(f"Preset file: {hint_path}")

    def _handle_source_change(self, previous_scope: str, source_description: str) -> None:
        self._sync_scope_from_source()
        if previous_scope != self.active_scope:
            self._log(
                f"[magellan] Map source changed: {source_description}. "
                f"Preset set switched to '{self.active_scope}', selected region cleared."
            )

    def _apply_scope_change(self) -> None:
        scope = normalize_scope_name(self.preset_scope_var.get())
        previous_scope = self.active_scope
        self.active_scope = scope
        self.preset_scope_var.set(scope)
        self._update_scope_file_hint()
        self.region_presets = self._get_scope_presets(scope)
        if previous_scope != scope and self.selected_region_var.get().strip() not in self.region_presets:
            self.selected_region_var.set("")
            self.clip_bbox_var.set("")
        self._refresh_region_list()

    def _on_scope_changed(self, *args) -> None:
        if getattr(self, '_suspend_source_tracking', False):
            return
        scope = normalize_scope_name(self.preset_scope_var.get())
        self._update_scope_file_hint()
        if scope != self.active_scope:
            preview_presets = self._get_scope_presets(scope)
            self.region_presets = preview_presets
            self._refresh_region_list()

    def _on_source_fields_changed(self, *args) -> None:
        if getattr(self, '_suspend_source_tracking', False):
            return
        previous_scope = self.active_scope
        source_description = self.input_var.get().strip()
        # Блокируем трейс, чтобы не зацикливать preset_scope_var
        self._suspend_source_tracking = True
        self._sync_scope_from_source()
        self._suspend_source_tracking = False
        if previous_scope != self.active_scope:
            self._log(f"[magellan] Map source changed. Set switched to '{self.active_scope}'")

    def _refresh_region_list(self) -> None:
        names = [""] + sorted(self.region_presets)
        self.region_combo["values"] = names
        if self.selected_region_var.get() and self.selected_region_var.get() not in self.region_presets:
            self.selected_region_var.set("")

    def _make_settings_payload(self) -> dict[str, object]:
        return {
            # source_mode removed in offline-only mode
            "input_path": self.input_var.get().strip(),
            "preset_scope": normalize_scope_name(self.preset_scope_var.get()),
            "selected_region": self.selected_region_var.get().strip(),
            "clip_bbox": self.clip_bbox_var.get().strip(),
            "cleanup_profile": cleanup_profile_from_display(self.cleanup_profile_var.get()),
            "cleanup_groups": [group for group, variable in self.cleanup_group_vars.items() if variable.get()],
            "transliterate_labels": self.transliterate_var.get(),
            "output_name": self.output_name_var.get().strip(),
            "output_dir": self.output_dir_var.get().strip(),
            "work_dir": self.work_dir_var.get().strip(),
            "tools_dir": self.tools_dir_var.get().strip(),
            "java": self.java_var.get().strip(),
            "osmconvert": self.osmconvert_var.get().strip(),
            "mm_gen_jar": self.mm_gen_var.get().strip(),
            "osmfilter": self.osmfilter_var.get().strip(),
            "remove_empty_tags": self.remove_empty_tags_var.get(),
        }

    def _save_config(self) -> None:
        self.settings_config = self._make_settings_payload()
        self._set_scope_presets(self.active_scope, self.region_presets)
        save_settings_config(self.script_root, self.settings_config)
        save_region_presets_config(self.script_root, self.region_presets_config)

    def _apply_selected_region(self, event=None) -> None:
        region_name = self.selected_region_var.get().strip()
        if not region_name:
            self.clip_bbox_var.set("")
            return
        bbox = self.region_presets.get(region_name)
        if bbox:
            self.clip_bbox_var.set(bbox)


    def _open_region_editor(self) -> None:
        if self.region_editor and self.region_editor.winfo_exists():
            self.region_editor.lift()
            self.region_editor.focus_force()
            return

        # Transactional: work on a deep copy
        import copy
        working_presets = copy.deepcopy(self.region_presets)
        original_selected = self.selected_region_var.get().strip()
        original_clip_bbox = self.clip_bbox_var.get().strip()

        editor = tk.Toplevel(self.root)
        editor.title("Region Editor")
        editor.geometry("760x420")
        editor.minsize(720, 380)
        editor.transient(self.root)
        self.region_editor = editor

        frame = ttk.Frame(editor, padding=12)
        frame.grid(sticky="nsew")
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=2)
        frame.rowconfigure(1, weight=1)

        ttk.Label(frame, text="Region list", font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(frame, text="Parameters", font=("Segoe UI", 10, "bold")).grid(row=0, column=1, sticky="w", padx=(12, 0))

        list_frame = ttk.Frame(frame)
        list_frame.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        region_list = tk.Listbox(list_frame, exportselection=False)
        region_list.grid(row=0, column=0, sticky="nsew")
        region_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=region_list.yview)
        region_scroll.grid(row=0, column=1, sticky="ns")
        region_list.configure(yscrollcommand=region_scroll.set)

        form = ttk.Frame(frame)
        form.grid(row=1, column=1, sticky="nsew", padx=(12, 0), pady=(8, 0))
        form.columnconfigure(1, weight=1)

        name_var = tk.StringVar()
        bbox_var = tk.StringVar()

        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="w")
        ttk.Entry(form, textvariable=name_var).grid(row=0, column=1, sticky="ew")
        ttk.Label(form, text="BBox").grid(row=1, column=0, sticky="w", pady=(10, 0))
        ttk.Entry(form, textvariable=bbox_var).grid(row=1, column=1, sticky="ew", pady=(10, 0))
        ttk.Label(form, text="Format: minLon,minLat,maxLon,maxLat").grid(row=2, column=1, sticky="w", pady=(4, 0))

        button_row = ttk.Frame(form)
        button_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))

        def refresh_list(select_name: str | None = None) -> None:
            region_list.delete(0, "end")
            names = sorted(working_presets)
            for item in names:
                region_list.insert("end", item)
            if select_name and select_name in names:
                index = names.index(select_name)
                region_list.selection_clear(0, "end")
                region_list.selection_set(index)
                region_list.see(index)

        def on_select(event=None) -> None:
            selection = region_list.curselection()
            if not selection:
                return
            region_name = region_list.get(selection[0])
            name_var.set(region_name)
            bbox_var.set(working_presets.get(region_name, ""))


        def save_region() -> None:
            region_name = name_var.get().strip()
            bbox = bbox_var.get().strip()
            if not region_name:
                messagebox.showerror("Region Editor", "Enter region name.", parent=editor)
                return
            try:
                parse_clip_bbox(bbox)
            except Exception as e:
                messagebox.showerror("Region Editor", f"Invalid BBox: {e}", parent=editor)
                return
            working_presets[region_name] = bbox
            refresh_list(region_name)

        def delete_region() -> None:
            region_name = name_var.get().strip()
            if not region_name or region_name not in working_presets:
                messagebox.showerror("Region Editor", "Select a region to delete.", parent=editor)
                return
            del working_presets[region_name]
            if self.selected_region_var.get().strip() == region_name:
                self.selected_region_var.set("")
            name_var.set("")
            bbox_var.set("")
            refresh_list()

        def use_region() -> None:
            region_name = name_var.get().strip()
            bbox = bbox_var.get().strip()
            if region_name and bbox:
                self.selected_region_var.set(region_name)
                self.clip_bbox_var.set(bbox)



        def commit_and_close():
            # Сохраняет изменения и закрывает редактор
            self.region_presets = working_presets.copy()
            self._refresh_region_list()
            self._save_config()
            editor.destroy()
            self.region_editor = None

        def cancel_and_close():
            # Отменяет изменения и закрывает редактор
            self.selected_region_var.set(original_selected)
            self.clip_bbox_var.set(original_clip_bbox)
            editor.destroy()
            self.region_editor = None

        def add_region() -> None:
            # Очищает поля для добавления нового региона
            name_var.set("")
            bbox_var.set("")
            region_list.selection_clear(0, "end")


        # Кнопки: Ok | New Region | Save Region | Delete Region | Open JSON | Cancel
        button_style = {"width": 14}
        ttk.Button(button_row, text="OK", command=commit_and_close, **button_style).grid(row=0, column=0, padx=(0, 6), pady=2)
        ttk.Button(button_row, text="New Region", command=add_region, **button_style).grid(row=0, column=1, padx=(0, 6), pady=2)
        ttk.Button(button_row, text="Save Region", command=save_region, **button_style).grid(row=0, column=2, padx=(0, 6), pady=2)
        ttk.Button(button_row, text="Delete Region", command=delete_region, **button_style).grid(row=0, column=3, padx=(0, 6), pady=2)
        ttk.Button(button_row, text="Open JSON", command=self._open_region_presets_file, **button_style).grid(row=0, column=4, padx=(0, 6), pady=2)
        ttk.Button(button_row, text="Cancel", command=cancel_and_close, **button_style).grid(row=0, column=5, padx=(0, 0), pady=2)

        editor.protocol("WM_DELETE_WINDOW", cancel_and_close)

        region_list.bind("<<ListboxSelect>>", on_select)
        refresh_list(self.selected_region_var.get().strip() or None)
        if self.selected_region_var.get().strip() in working_presets:
            name_var.set(self.selected_region_var.get().strip())
            bbox_var.set(working_presets[self.selected_region_var.get().strip()])

        editor.protocol("WM_DELETE_WINDOW", cancel_and_close)

    def _save_region_preset(self) -> None:
        region_name = self.selected_region_var.get().strip()
        bbox = self.clip_bbox_var.get().strip()
        if not region_name:
            messagebox.showerror("IMI Map Builder", "Enter or select a region name.", parent=self.root)
            return
        parse_clip_bbox(bbox)
        self.region_presets[region_name] = bbox
        self._refresh_region_list()
        self.selected_region_var.set(region_name)
        self._save_config()
        messagebox.showinfo("IMI Map Builder", f"Region saved: {region_name}", parent=self.root)

    def _delete_region_preset(self) -> None:
        region_name = self.selected_region_var.get().strip()
        if not region_name:
            messagebox.showerror("IMI Map Builder", "Select a region to delete.", parent=self.root)
            return
        if region_name not in self.region_presets:
            messagebox.showerror("IMI Map Builder", "No such region in the list.", parent=self.root)
            return
        del self.region_presets[region_name]
        self.selected_region_var.set("")
        self._refresh_region_list()
        self._save_config()


    def _open_file_cross_platform(self, path: str) -> None:
        """Open a file with the default application, cross-platform."""
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform.startswith("darwin"):
            subprocess.run(["open", path], check=False)
        else:
            subprocess.run(["xdg-open", path], check=False)

    def _open_region_presets_file(self) -> None:
        self._save_config()
        self._open_file_cross_platform(ensure_scope_region_presets_file(self.script_root, self.active_scope))


    def _open_settings_file(self) -> None:
        self._save_config()
        self._open_file_cross_platform(settings_file_path(self.script_root))

    def _on_close(self) -> None:
        self._save_config()
        self.root.destroy()

    def _add_path_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        command=None,
        is_dir: bool = False,
        button_text: str | None = "Browse...",
    ) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(parent, textvariable=variable, width=44).grid(row=row, column=1, sticky="ew", pady=(8, 0))
        if button_text:
            ttk.Button(parent, text=button_text, command=command).grid(row=row, column=2, padx=(8, 0), pady=(8, 0))

    def _browse_input_file(self) -> None:
        previous_scope = self.active_scope
        path = filedialog.askopenfilename(
            title="Select OSM map file",
            filetypes=[("OSM maps", "*.pbf *.osm *.o5m"), ("All files", "*.*")],
        )
        if path:
            self.input_var.set(path)
            self._handle_source_change(previous_scope, Path(path).name)

    def _browse_output_dir(self) -> None:
        self._browse_directory(self.output_dir_var, "Select output folder")

    def _browse_work_dir(self) -> None:
        self._browse_directory(self.work_dir_var, "Select working folder")

    def _browse_tools_dir(self) -> None:
        self._browse_directory(self.tools_dir_var, "Select tools folder")

    def _browse_directory(self, variable: tk.StringVar, title: str) -> None:
        path = filedialog.askdirectory(title=title, initialdir=variable.get() or str(self.script_root))
        if path:
            variable.set(path)

    def _browse_java(self) -> None:
        self._browse_file(self.java_var, "Select java.exe", [("Java", "java.exe"), ("Programs", "*.exe"), ("All files", "*.*")])

    def _browse_osmconvert(self) -> None:
        self._browse_file(self.osmconvert_var, "Select osmconvert.exe", [("Programs", "*.exe"), ("All files", "*.*")])

    def _browse_mmgen(self) -> None:
        self._browse_file(self.mm_gen_var, "Select mm.gen.jar", [("Java archive", "*.jar"), ("All files", "*.*")])

    def _browse_file(self, variable: tk.StringVar, title: str, filetypes: list[tuple[str, str]]) -> None:
        path = filedialog.askopenfilename(title=title, filetypes=filetypes)
        if path:
            variable.set(path)

    def _toggle_source_mode(self) -> None:
        # Source mode selection removed — always allow editing the input field
        self._set_entry_state(self.input_var, "normal")

    def _set_entry_state(self, variable: tk.StringVar, state: str) -> None:
        for widget in self.root.winfo_children():
            self._set_entry_state_recursive(widget, variable, state)

    def _set_entry_state_recursive(self, widget: tk.Widget, variable: tk.StringVar, state: str) -> None:
        if isinstance(widget, ttk.Entry) and str(widget.cget("textvariable")) == str(variable):
            widget.configure(state=state)
        for child in widget.winfo_children():
            self._set_entry_state_recursive(child, variable, state)

    def _log(self, message: str) -> None:
        self.root.after(0, self._append_log, message)

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_status(self, message: str) -> None:
        self.root.after(0, self.status_var.set, message)

    def _start_status_timer(self, prefix: str = "") -> None:
        import time
        self._timer_running = True
        self._timer_start = time.time()
        def update():
            if not self._timer_running:
                return
            elapsed = int(time.time() - self._timer_start)
            mins, secs = divmod(elapsed, 60)
            timer_str = f"{prefix} [{mins:02}:{secs:02}]"
            self.status_var.set(timer_str)
            self._timer_job = self.root.after(1000, update)
        update()

    def _stop_status_timer(self, final_message: str = None) -> None:
        self._timer_running = False
        if self._timer_job:
            self.root.after_cancel(self._timer_job)
            self._timer_job = None
        if final_message is not None:
            self.status_var.set(final_message)

    def _collect_options(self) -> BuildOptions:
        return BuildOptions(
            script_root=self.script_root,
            input_path=Path(self.input_var.get().strip()) if self.input_var.get().strip() else None,
            preset_scope=self.preset_scope_var.get().strip() or None,
            clip_bbox=self.clip_bbox_var.get().strip() or None,
            cleanup_profile=cleanup_profile_from_display(self.cleanup_profile_var.get()),
            cleanup_groups=tuple(group for group, var in self.cleanup_group_vars.items() if var.get()),
            transliterate_labels=self.transliterate_var.get(),
            output_name=self.output_name_var.get().strip() or None,
            output_dir=Path(self.output_dir_var.get().strip() or "output"),
            work_dir=Path(self.work_dir_var.get().strip() or "work"),
            tools_dir=Path(self.tools_dir_var.get().strip() or "tools"),
            java=self.java_var.get().strip() or None,
            osmconvert=Path(self.osmconvert_var.get().strip()) if self.osmconvert_var.get().strip() else None,
            mm_gen_jar=Path(self.mm_gen_var.get().strip()) if self.mm_gen_var.get().strip() else None,
            osmfilter=Path(self.osmfilter_var.get().strip()) if self.osmfilter_var.get().strip() else None,
            remove_empty_tags=self.remove_empty_tags_var.get(),
        )

    def _start_build(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        try:
            options = self._collect_options()
        except Exception as exc:
            messagebox.showerror("Сборка карт Magellan", str(exc), parent=self.root)
            return

        self._save_config()

        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self._start_status_timer("Building...")

        def worker() -> None:
            try:
                result = build_map(options, self._log)
            except Exception as exc:
                error_message = str(exc)
                self._log(f"[magellan] ERROR: {error_message}")
                self.root.after(0, lambda error_message=error_message: self._finish_build(error=error_message))
                return
            self.root.after(0, lambda: self._finish_build(result=result))

        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()

    def _finish_build(self, result: Path | None = None, error: str | None = None) -> None:
        self.start_button.configure(state="normal")
        if error:
            self._stop_status_timer("Error")
            messagebox.showerror("IMI Map Builder", error, parent=self.root)
            return
        assert result is not None
        self._stop_status_timer("Готово")
        messagebox.showinfo("IMI Map Builder", f"Карта успешно создана:\n{result}", parent=self.root)


def launch_gui(script_root: Path) -> int:
    root = tk.Tk()
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    MagellanBuilderApp(root, script_root)
    root.mainloop()
    return 0


def parse_cli_options(args: argparse.Namespace, script_root: Path) -> BuildOptions:
    return BuildOptions(
        script_root=script_root,
        input_path=args.input,
        clip_bbox=args.clip_bbox,
        cleanup_profile=args.cleanup_profile,
        cleanup_groups=normalize_cleanup_groups(args.cleanup_groups),
        transliterate_labels=not args.no_transliterate,
        output_name=args.output_name,
        output_dir=args.output_dir,
        work_dir=args.work_dir,
        tools_dir=args.tools_dir,
        java=args.java,
        osmconvert=args.osmconvert,
        mm_gen_jar=args.mm_gen_jar,
        osmfilter=args.osmfilter,
        remove_empty_tags=getattr(args, 'remove_empty_tags', False),
    )


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Для PyInstaller: брать путь к EXE, иначе к .py
    if getattr(sys, 'frozen', False):
        script_root = Path(sys.executable).resolve().parent
    else:
        script_root = Path(__file__).resolve().parent

    # Гарантировать создание app_settings.json при запуске из EXE (CLI-режим)
    settings_path = settings_file_path(script_root)
    if not settings_path.exists():
        save_settings_config(script_root, default_settings_config())

    if args.gui or len(sys.argv) == 1:
        return launch_gui(script_root)

    if not args.input:
        parser.error("argument --input is required unless you launch the GUI")

    try:
        result = build_map(parse_cli_options(args, script_root))
    except Exception as exc:
        print_step(f"ERROR: {exc}")
        return 1

    print_step(f"Done: {result}")
    print_step("Copy the generated .imi file to the Magellan device storage as you normally would.")
    return 0


if __name__ == "__main__":
    sys.exit(main())