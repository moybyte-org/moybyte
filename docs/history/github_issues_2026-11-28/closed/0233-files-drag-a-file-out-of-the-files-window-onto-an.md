# #233 — Files: drag a file out of the Files window onto an editor window (copy-on-use)

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, area:wm, build:host
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/233

## Description

Split from #108. File management has shipped:
- the `files/<kind>/` store and the Files app (`runtime/files_app.py`, `system_carts/files.moy`)
- the shared picker (`runtime/file_widgets.py`)
- rename, duplicate and trash/restore (`runtime/moy_file_ops.py`)
- provenance stamps, and copy-on-use through USE, with the "USED IN" list and one-tap re-send

The one piece of #108 still unbuilt is the windowed-tier gesture. You drag a file out of the Files window and drop it on an editor window, and that drop is copy-on-use: the same copy that USE makes today, provenance stamp included. Picotron is the precedent. It is the desktop interaction above all others, and the natural next lesson for the windowed desk after windows, the taskbar and the wallpaper.

Where it lands:
- the drag source: the Files grid (`runtime/file_widgets.py`)
- the drag across windows: `runtime/wm_windowed.py`
- the copy and its stamp: `runtime/moy_file_ops.py`

Host-only work. The P4 tier runs the same windowed WM.
