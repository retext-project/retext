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

"""
Runs main() with a slot that raises an exception. The exit code is only set
if the event loop is still running after that.

This is not a test itself, test_main.py runs it in a separate process.
"""

from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QCoreApplication, QTimer

from ReText.__main__ import main


def slot():
    QTimer.singleShot(0, lambda: QCoreApplication.exit(42))
    raise RuntimeError('raised in a slot')

def createWindow():
    QTimer.singleShot(0, slot)
    return MagicMock()

if __name__ == '__main__':
    with patch('ReText.__main__.ReTextWindow', createWindow):
        main()
