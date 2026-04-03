"""Tests for configuration helpers."""

from __future__ import annotations

import unittest

import config


class ConfigHelperTestCase(unittest.TestCase):
    """Verify small config normalization helpers."""

    def test_gmail_app_password_spaces_are_removed(self) -> None:
        """Gmail app passwords copied with spaces should normalize cleanly."""
        self.assertEqual(
            config._normalize_gmail_app_password("abcd efgh ijkl mnop"),
            "abcdefghijklmnop",
        )


if __name__ == "__main__":
    unittest.main()
