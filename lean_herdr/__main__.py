"""`python -m lean_herdr` -- the plugin handlers, as before the move to herdrplugin/."""

from lean_herdr.herdrplugin.main import main

if __name__ == "__main__":
    raise SystemExit(main())
