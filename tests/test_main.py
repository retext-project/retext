# vim: ts=4:sw=4:expandtab

# This file is part of ReText
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

import os
import subprocess
import sys
import unittest

import ReText

# Runs main() with a slot that raises an exception. The exit code is only set
# if the event loop is still running after that.
SCRIPT_RAISING_IN_SLOT = '''
from unittest.mock import MagicMock, patch
from PyQt6.QtCore import QCoreApplication, QTimer
from ReText.__main__ import main

def slot():
    QTimer.singleShot(0, lambda: QCoreApplication.exit(42))
    raise RuntimeError('raised in a slot')

def createWindow():
    QTimer.singleShot(0, slot)
    return MagicMock()

with patch('ReText.__main__.ReTextWindow', createWindow):
    main()
'''


class TestMain(unittest.TestCase):

    def test_keepsRunningAfterUnhandledException(self):
        # An abort would also end the test run, so use a separate process
        process = subprocess.run(
            [sys.executable, '-c', SCRIPT_RAISING_IN_SLOT, '--new-window'],
            cwd=os.path.dirname(ReText.packageDir),
            stderr=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            text=True,
            timeout=60,
        )
        self.assertIn('RuntimeError: raised in a slot', process.stderr)
        self.assertEqual(process.returncode, 42, process.stderr)
