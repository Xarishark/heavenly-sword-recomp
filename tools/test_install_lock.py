"""Exercise install.sh's lock: one install at a time, and none left behind by a kill."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


class InstallLockTests(unittest.TestCase):
    def test_lock_refuses_a_second_install_and_goes_with_a_kill(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tool_dir = root / 'tools'
            tool_dir.mkdir()
            for name in ('install.sh', 'env.sh'):
                shutil.copy(Path(__file__).parent / name, tool_dir / name)
            # the first program install.sh asks for once it has the lock:
            # says so, stays a while, then ends the install
            fake = root / 'bin'
            fake.mkdir()
            probe = fake / 'xcode-select'
            probe.write_text('#!/bin/sh\ntouch "$HS_ROOT/ready"\nsleep 4\nexit 1\n')
            probe.chmod(0o755)
            # what an install killed before this lock left: a number that
            # belongs to a running program
            state = root / 'cache' / 'install'
            state.mkdir(parents=True)
            (state / 'pid').write_text(str(os.getpid()))
            env = {k: v for k, v in os.environ.items() if not k.startswith('HS_')}
            env.update(HS_ROOT=str(root), HS_NEED_GB='0', PATH=f'{fake}:{env["PATH"]}')
            command = ['zsh', str(tool_dir / 'install.sh')]
            ready = root / 'ready'
            for attempt in range(2):
                ready.unlink(missing_ok=True)
                first = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
                try:
                    deadline = time.monotonic() + 3
                    while not ready.exists() and first.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(ready.exists(), 'the install did not start')
                    other = subprocess.run(command, env=env, capture_output=True, text=True,
                                           timeout=3)
                    self.assertEqual(other.returncode, 1)
                    self.assertIn('another install is already running', other.stderr)
                finally:
                    first.kill()
                    first.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
