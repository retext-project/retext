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


class TestMain(unittest.TestCase):

    def test_keepsRunningAfterUnhandledException(self):
        # An abort would also end the test run, so use a separate process
        process = subprocess.run(
            [sys.executable, '-m', 'tests.raise_in_slot', '--new-window'],
            cwd=os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
            stderr=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            text=True,
            timeout=60,
        )
        self.assertIn('RuntimeError: raised in a slot', process.stderr)
        self.assertEqual(process.returncode, 42, process.stderr)
