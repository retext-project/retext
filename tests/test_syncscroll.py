# vim: ts=4:sw=4:expandtab

# This file is part of ReText
# Copyright: 2026 ReText project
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

import sys
import unittest

from PyQt6.QtCore import QObject, QPointF, QSizeF, pyqtSignal
from PyQt6.QtWidgets import QApplication

from ReText.syncscroll import SyncScroll

app = QApplication.instance() or QApplication(sys.argv)


class FakeFrame(QObject):
    contentsSizeChanged = pyqtSignal(QSizeF)
    loadStarted = pyqtSignal()
    loadFinished = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.scrollY = 0.0
        self.posmap = {}
        self.pendingCallbacks = []

    def scrollPosition(self):
        return QPointF(0, self.scrollY)

    def setScrollPosition(self, pos):
        self.scrollY = pos.y()

    def zoomFactor(self):
        return 1.0

    def getPositionMap(self, callback):
        # Like the WebEngine page, answer asynchronously.
        self.pendingCallbacks.append(callback)

    def answerPositionMap(self):
        callbacks, self.pendingCallbacks = self.pendingCallbacks, []
        for callback in callbacks:
            callback(dict(self.posmap))


class SyncScrollTest(unittest.TestCase):
    '''
    Editor and preview both use 10 pixels per source line, unless the
    preview's position map says otherwise.
    '''

    def setUp(self):
        self.frame = FakeFrame()
        self.editorScrollValues = []
        self.syncscroll = SyncScroll(
            self.frame,
            lambda editorPosition: int(editorPosition // 10),
            lambda sourceLine: sourceLine * 10,
            self.setEditorScrollValue,
        )
        self.syncscroll.handleEditorResized(100)
        self.frame.posmap = {line: line * 10 for line in range(0, 200, 5)}
        self.syncscroll._setPositionMap(dict(self.frame.posmap))

    def tearDown(self):
        self.syncscroll.stabilityTimer.stop()

    def setEditorScrollValue(self, value):
        self.editorScrollValues.append(value)
        # Like the real editor: its scrollbar emits valueChanged, which is
        # connected to handleEditorScrolled().
        self.syncscroll.handleEditorScrolled(value)

    def test_rejectedNavigationIsNotTreatedAsReload(self):
        # acceptNavigationRequest() returning False (link click, heading
        # toggle) still emits loadStarted and loadFinished(False).
        self.frame.loadStarted.emit()
        self.frame.loadFinished.emit(False)
        self.assertFalse(self.syncscroll.contentIsLoading)
        self.assertFalse(self.syncscroll.stabilityTimer.isActive())

    def test_editorOffsetIsRecordedWhenFollowingPreview(self):
        self.syncscroll.handlePreviewScrolled(QPointF(0, 800))
        self.assertEqual(self.editorScrollValues, [800])
        self.assertEqual(self.syncscroll.editorViewportOffset, 800)

    def test_previewDoesNotJumpBackWhenContentShrinks(self):
        # The user scrolled the preview (the editor follows)...
        self.syncscroll.handlePreviewScrolled(QPointF(0, 800))
        self.frame.scrollY = 800
        # ...then a section above the viewport is collapsed: everything
        # after source line 50 moves up by 300 pixels.
        self.frame.posmap = {line: line * 10 - (300 if line > 50 else 0)
                             for line in range(0, 200, 5)}
        self.frame.contentsSizeChanged.emit(QSizeF(600, 1700))
        # Nothing must happen before the new position map is known...
        self.assertEqual(self.frame.scrollY, 800)
        self.frame.answerPositionMap()
        # ...and then the same content (source line 80) stays in view.
        self.assertEqual(self.frame.scrollY, 500)


if __name__ == '__main__':
    unittest.main()
