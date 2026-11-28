"""Media Downloader Pro - punto de entrada."""
from core.paths import ensure_app_dirs
from ui.app import App


def main() -> None:
    ensure_app_dirs()
    App().mainloop()


if __name__ == "__main__":
    main()
