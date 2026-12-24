import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import config


class TestFreshClone(unittest.TestCase):
    def test_tests_use_the_example_config_and_a_throwaway_data_folder(self):
        self.assertEqual(config.config_path().name, "config.toml.example")
        self.assertTrue(str(config.DATA_DIR).startswith(tempfile.gettempdir()))

    def test_without_override_the_users_own_config_is_read(self):
        with patch.dict(os.environ, {"WG_CONFIG_FILE": ""}):
            self.assertEqual(config.config_path(), Path(config.ROOT_DIR) / "config.toml")


if __name__ == "__main__":
    unittest.main()
