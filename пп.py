import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

# По умолчанию скрипт ищет проект начиная с папки, где лежит этот файл.
# Если нужно указать путь вручную, впишите его так:
# MANUAL_PROJECT_PATH = r"C:\Users\Имя\PycharmProjects\ИмяПроекта"
MANUAL_PROJECT_PATH: str | None = None

# Удалять ли также папки .git внутри вложенных подпапок проекта
DELETE_NESTED_GIT_FOLDERS = True

# Правила для .gitignore, чтобы .venv и .env не попадали в коммиты
GITIGNORE_RULES = [
    ".venv/",
    "venv/",
    ".env",
    ".env.*",
    "__pycache__/",
    "*.pyc",
    ".idea/",
]


def print_banner(title: str) -> None:
    line = "=" * 60
    print(f"\n{line}\n{title}\n{line}")


def resolve_target_folder() -> Path:
    if MANUAL_PROJECT_PATH:
        target = Path(MANUAL_PROJECT_PATH).expanduser().resolve()
    else:
        target = Path(__file__).resolve().parent

    # Если скрипт положили внутрь .venv или .idea, поднимаемся до корня проекта
    while target.name in {".venv", "venv", ".idea", "__pycache__", ".git"} and target.parent != target:
        target = target.parent

    # Если в текущей папке нет .git, но есть подпапка с .git — берём её
    if not (target / ".git").exists():
        for child in target.iterdir():
            if child.is_dir() and (child / ".git").exists():
                return child

    return target


def kill_git_processes() -> None:
    """Останавливает фоновые процессы git.exe, которые могут блокировать папку .git в Windows."""
    if os.name != "nt":
        return

    try:
        result = subprocess.run(
            ["taskkill", "/F", "/IM", "git.exe"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            print("[OK] Остановлены фоновые процессы git.exe, мешавшие удалению.")
            time.sleep(0.5)
        else:
            print("[INFO] Активных процессов git.exe не найдено.")
    except Exception as exc:
        print(f"[WARN] Не удалось проверить процессы git.exe: {exc}")


def handle_remove_readonly(func, path: str, exc_info) -> None:
    """Обработчик ошибок для shutil.rmtree: снимает защиту от записи и повторяет удаление."""
    del exc_info
    try:
        os.chmod(path, stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO)
        func(path)
    except Exception as retry_err:
        print(f"[WARN] Повторная попытка удаления не удалась для {path}: {retry_err}")


def force_unlock_tree(folder: Path) -> None:
    """Рекурсивно снимает атрибут read-only со всех файлов и папок внутри целевой директории."""
    for root, dirs, files in os.walk(folder):
        for name in dirs + files:
            full_path = Path(root) / name
            try:
                os.chmod(full_path, stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO)
            except OSError:
                pass


def find_git_folders(root_folder: Path, include_nested: bool) -> list[Path]:
    found: list[Path] = []
    direct_git = root_folder / ".git"
    if direct_git.exists():
        found.append(direct_git)

    if include_nested:
        for current_root, dirs, _ in os.walk(root_folder):
            current_path = Path(current_root)
            # Не заходим внутрь тяжёлых папок окружения и кэша
            dirs[:] = [d for d in dirs if d not in {".venv", "venv", "__pycache__", ".idea"}]
            if ".git" in dirs:
                candidate = current_path / ".git"
                if candidate not in found:
                    found.append(candidate)
                dirs.remove(".git")

    return found


def delete_folder_completely(folder: Path) -> bool:
    if not folder.exists():
        return True

    force_unlock_tree(folder)

    for attempt in range(1, 4):
        try:
            shutil.rmtree(folder, onerror=handle_remove_readonly)
            if not folder.exists():
                print(f"[OK] Полностью удалено: {folder}")
                return True
        except Exception as exc:
            print(f"[WARN] Попытка {attempt}/3 удалить {folder} вызвала ошибку: {exc}")
            time.sleep(0.5)

    # Запасной вариант через системную команду Windows rd /s /q
    if os.name == "nt" and folder.exists():
        cmd_result = subprocess.run(
            ["cmd", "/c", "rd", "/s", "/q", str(folder)],
            capture_output=True,
            text=True,
            check=False,
        )
        if not folder.exists():
            print(f"[OK] Удалено через системную команду Windows: {folder}")
            return True
        print(f"[ERROR] Не удалось удалить {folder}. Вывод Windows: {cmd_result.stderr.strip()}")
        return False

    return not folder.exists()


def write_gitignore(project_dir: Path, rules: list[str]) -> None:
    gitignore_path = project_dir / ".gitignore"
    existing_lines: list[str] = []

    if gitignore_path.exists():
        existing_lines = gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines()

    normalized_existing = {line.strip() for line in existing_lines}
    final_lines = list(existing_lines)

    added_count = 0
    for rule in rules:
        if rule.strip() not in normalized_existing:
            final_lines.append(rule)
            normalized_existing.add(rule.strip())
            added_count += 1

    content = "\n".join(final_lines).rstrip() + "\n"
    gitignore_path.write_text(content, encoding="utf-8")
    print(f"[OK] Файл .gitignore готов ({gitignore_path}), добавлено новых правил: {added_count}")


def main() -> int:
    print_banner("ПОЛНАЯ ОЧИСТКА GIT И ПОДГОТОВКА ПРОЕКТА")
    print(f"Python: {sys.version.split()[0]} | ОС: {os.name}")

    project_dir = resolve_target_folder()
    print(f"Целевая папка проекта: {project_dir}")

    if not project_dir.exists():
        print("[ERROR] Указанная папка проекта не существует.")
        return 1

    kill_git_processes()

    git_folders = find_git_folders(project_dir, include_nested=DELETE_NESTED_GIT_FOLDERS)
    if not git_folders:
        print("[INFO] Папки .git не найдены — возможно, они уже были удалены.")
    else:
        print(f"[INFO] Найдено папок .git для удаления: {len(git_folders)}")
        all_deleted = True
        for git_dir in git_folders:
            if not delete_folder_completely(git_dir):
                all_deleted = False

        if not all_deleted:
            print(
                "\n[ACTION REQUIRED] Часть файлов .git всё ещё занята системой.\n"
                "1. Закройте PyCharm.\n"
                "2. Запустите этот скрипт через обычный терминал / двойным кликом по .py.\n"
                "3. После этого откройте PyCharm заново."
            )
            return 2

    write_gitignore(project_dir, GITIGNORE_RULES)

    print_banner("ГОТОВО")
    print("1. Папка .git удалена — старый Git полностью сброшен.")
    print("2. Файл .gitignore сохранён — .venv и .env больше не будут попадать в Git.")
    print("3. В PyCharm нажмите сверху: VCS -> Share Project on GitHub (или Create Git Repository...)")
    print("4. В окне галочек снимите отметки с .venv и .env и нажмите Add.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())