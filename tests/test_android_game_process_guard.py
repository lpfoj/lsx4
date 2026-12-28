"""Offline checks of the fail-closed game guard; no ADB or device changes."""
import subprocess
import types
import unittest
from unittest import mock

from tools.android_game_process_guard import assert_device_games_idle, assert_no_game_processes


class AndroidGameProcessGuard(unittest.TestCase):
    def test_idle_inventory_passes(self):
        assert_no_game_processes('NAME\nsystem_server\napp.lsx4.android\n')

    def test_game_from_any_package_blocks_probe(self):
        for name in ('app.lsx4.android:game', 'other.runtime:game',
                     'app.lsx4.android:ps5reference'):
            with self.subTest(name=name), self.assertRaises(AssertionError):
                assert_no_game_processes(('NAME\n' + name + '\n').encode())

    def test_only_explicit_owned_name_is_permitted(self):
        assert_no_game_processes('NAME\nowned:game\n', allowed=('owned:game',))
        with self.assertRaises(AssertionError):
            assert_no_game_processes('NAME\nowned:game\nother:game\n', allowed=('owned:game',))

    def test_missing_or_malformed_inventory_is_not_idle(self):
        for listing in ('', 'permission denied', 'PID NAME\n123 other:game', b'NAME\n\xff'):
            with self.subTest(listing=listing), self.assertRaises((AssertionError, UnicodeError)):
                assert_no_game_processes(listing)

    def test_failed_device_query_blocks_even_with_plausible_output(self):
        call = mock.Mock(return_value=subprocess.CompletedProcess([], 1, stdout=b'NAME\n'))
        with self.assertRaises(AssertionError):
            assert_device_games_idle(types.SimpleNamespace(call=call))
        call.assert_called_once_with('shell', 'ps', '-A', '-o', 'NAME', check=False)

    def test_device_wrapper_passes_owned_allowance_to_parser(self):
        call = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout=b'NAME\nowned:game\n'))
        assert_device_games_idle(types.SimpleNamespace(call=call), allowed=('owned:game',))
        with self.assertRaises(AssertionError):
            assert_device_games_idle(types.SimpleNamespace(call=call))


if __name__ == '__main__':
    unittest.main()
