# The Handbook is presented by the shell as a system app (the app API,
# docs/app_api_v1.md; runtime/apps/handbook_app.py). This small cart body is
# the recovery fallback for an older shell that does not know that app yet.


def _draw():
    cls(col("white"))
    spr(1, 20, 20, 0, 2)
    print("HANDBOOK", 44, 24, col("black"))
    print("UPDATE MOYBYTE TO OPEN", 20, 48, col("dark_grey"))
