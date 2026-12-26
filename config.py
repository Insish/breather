import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

config_file = Path.home() / ".config" / "breather" / "settings.json"
default_settings = {
    "work_minutes": 40,
    "break_minutes": 3,
    "idle_seconds": 2,
    "dim_percent": 60,
}
limits = {
    "work_minutes": (1, 180),
    "break_minutes": (1, 60),
    "idle_seconds": (1, 60),
    "dim_percent": (0, 100),
}


def save_settings(settings):
    config_file.parent.mkdir(parents=True, exist_ok=True)
    # Replace the file only after the complete JSON has been written.
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=config_file.parent, delete=False
    )
    path = Path(temporary.name)
    try:
        with temporary as file:
            json.dump(settings, file, indent=4)
            file.write("\n")
        path.replace(config_file)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def load_settings():
    settings = default_settings.copy()
    try:
        with config_file.open(encoding="utf-8") as file:
            content = json.load(file)
    except FileNotFoundError:
        return settings
    except (OSError, ValueError) as error:
        print(f"Cannot load breather settings: {error}", file=sys.stderr)
        return settings

    if isinstance(content, dict):
        for key, (minimum, maximum) in limits.items():
            value = content.get(key)
            if type(value) is int and minimum <= value <= maximum:
                settings[key] = value
    return settings
