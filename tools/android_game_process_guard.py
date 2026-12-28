"""Keep isolated device probes away from an already running game."""


def assert_no_game_processes(listing, *, allowed=()):
    if isinstance(listing, bytes):
        listing = listing.decode('utf-8', errors='strict')
    rows = listing.splitlines()
    assert rows and rows[0].strip() == 'NAME', 'Missing Android process inventory'
    permitted = frozenset(allowed)
    active = [row.strip() for row in rows[1:]
              if row.strip().endswith((':game', ':ps5reference'))
              and row.strip() not in permitted]
    assert not active, 'A game is already running: ' + ', '.join(active)


def assert_device_games_idle(device, *, allowed=()):
    result = device.call('shell', 'ps', '-A', '-o', 'NAME', check=False)
    assert result.returncode == 0, 'Cannot verify device process inventory'
    assert_no_game_processes(result.stdout, allowed=allowed)
