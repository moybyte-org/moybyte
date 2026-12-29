"""The Waveshare P4's own checks."""

from glass.test_services import the_console_starts_in_the_app_picked


def test_the_console_starts_in_the_app_picked(board, tmp_path):
    the_console_starts_in_the_app_picked(board, tmp_path)
