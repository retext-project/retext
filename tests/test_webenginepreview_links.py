# vim: ts=4:sw=4:expandtab

# This file is part of ReText
# Copyright: 2026 Dmitry Shachnev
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
Tests that the WebEngine preview can load both relative and remote images,
follows local links and anchors, and blocks XHR access to local files.

Like test_webenginepreview_syncscroll.py, these tests start Chromium's
renderer and can be disabled with RETEXT_SKIP_WEBENGINE_RENDERING_TESTS=1.
"""

import base64
import functools
import http.server
import os
import sys
import tempfile
import threading
import unittest
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QWidget

from ReText.editor import ReTextEdit
from ReText.tab import ReTextWebEnginePreview

if ReTextWebEnginePreview:
    from ReText.webenginepreview import CAN_DISABLE_LOCAL_FILE_ACCESS

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
app = QApplication.instance() or QApplication(sys.argv)

SKIP_RENDERING_TESTS = os.environ.get("RETEXT_SKIP_WEBENGINE_RENDERING_TESTS") == "1"

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class FakeTab(QWidget):
    fileNameChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.p = None
        self.editBox = ReTextEdit(self)
        self.fileName = None
        self.openSourceFile = MagicMock(return_value=True)
        self.startPendingConversion = MagicMock()


@unittest.skipIf(ReTextWebEnginePreview is None, "QtWebEngine is not available")
@unittest.skipIf(
    SKIP_RENDERING_TESTS, "disabled via RETEXT_SKIP_WEBENGINE_RENDERING_TESTS=1"
)
class WebEnginePreviewLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A web server on another origin than the page, to stand in for
        # remote images without needing network access.
        cls.remoteDir = tempfile.TemporaryDirectory()
        Path(cls.remoteDir.name, "remote.png").write_bytes(PNG)
        handler = functools.partial(QuietHandler, directory=cls.remoteDir.name)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.remoteUrl = f"http://127.0.0.1:{cls.server.server_port}/remote.png"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.remoteDir.cleanup()

    def setUp(self):
        warnings.simplefilter("ignore", Warning)
        patch(
            "ReText.webenginepreview.globalSettings", MagicMock(handleWebLinks=False)
        ).start()
        self.desktopServices = patch("ReText.webenginepreview.QDesktopServices").start()
        tempDir = tempfile.TemporaryDirectory()
        self.addCleanup(tempDir.cleanup)
        self.dir = Path(tempDir.name)
        (self.dir / "local.png").write_bytes(PNG)
        (self.dir / "data.txt").write_text("secret")
        self.tab = FakeTab()
        self.tab.fileName = str(self.dir / "doc.md")
        self.preview = ReTextWebEnginePreview(self.tab, lambda pos: 0, lambda line: 0)
        self.preview.resize(400, 300)
        self.preview.show()

    def tearDown(self):
        self.preview.disconnectExternalSignals()
        self.preview.deleteLater()
        self.tab.deleteLater()
        for _ in range(10):
            app.processEvents()
            QTest.qWait(10)
        patch.stopall()

    def evalJs(self, script):
        """Run script in the page and return its result."""
        # runJavaScript() is asynchronous: the callback is called later
        # from the event loop, which QTest.qWait() runs.
        result = []
        self.preview.page().runJavaScript(script, result.append)
        for _ in range(100):
            if result:
                return result[0]
            QTest.qWait(10)
        self.fail(f"{script!r} did not return")

    def waitFor(self, script):
        """Wait until script evaluates to a value other than null."""
        for _ in range(100):
            value = self.evalJs(script)
            if value is not None:
                return value
            QTest.qWait(50)
        self.fail(f"{script!r} kept returning null")

    def load(self, body):
        html = f"<!doctype html>\n<html>\n<head>\n<title>t</title>\n</head>\n<body>{body}</body>\n</html>"
        spy = QSignalSpy(self.preview.loadFinished)
        self.preview.setHtml(html, self.tab.fileName)
        self.assertTrue(spy.wait(5000))
        self.assertTrue(spy[0][0])

    def clickLink(self, href):
        self.load(
            f'<a id="link" href="{href}">link</a>'
            '<div style="height: 5000px"></div><h1 id="sec">Section</h1>'
        )
        # Until the page settles, SyncScroll restores the scroll position
        # from before the load, which would undo scrolling to the anchor.
        for _ in range(200):
            if not self.preview.syncscroll.contentIsLoading:
                break
            QTest.qWait(10)
        self.preview.page().runJavaScript('document.getElementById("link").click()')
        for _ in range(50):
            app.processEvents()
            QTest.qWait(10)

    def imageLoaded(self, src):
        self.load(f'<img id="img" src="{src}">')
        return self.waitFor("""
            (function() {
                var img = document.getElementById("img");
                if (!img.complete) return null;
                return img.naturalWidth > 0;
            })()""")

    def test_relativeImage(self):
        self.assertTrue(self.imageLoaded("local.png"))

    def test_relativeImageWithSpecialCharactersInPath(self):
        subdir = self.dir / "a b&amp;#1%2 ñ"
        subdir.mkdir()
        (subdir / "local.png").write_bytes(PNG)
        self.tab.fileName = str(subdir / "doc.md")
        self.assertTrue(self.imageLoaded("local.png"))

    def test_remoteImage(self):
        self.assertTrue(self.imageLoaded(self.remoteUrl))

    def test_xhrToLocalFileIsBlocked(self):
        self.load("""<script>
            window.xhrResult = null;
            var xhr = new XMLHttpRequest();
            xhr.onload = function() { window.xhrResult = xhr.responseText; };
            xhr.onerror = function() { window.xhrResult = "blocked"; };
            xhr.open("GET", "data.txt");
            xhr.send();
            </script>""")
        self.assertEqual(self.waitFor("window.xhrResult"), "blocked")

    def test_fetchOfLocalFileIsBlocked(self):
        self.load("""<script>
            window.fetchResult = null;
            fetch("data.txt").then(r => r.text()).then(
                text => { window.fetchResult = text; },
                () => { window.fetchResult = "blocked"; });
            </script>""")
        self.assertEqual(self.waitFor("window.fetchResult"), "blocked")

    def test_localHtmlInIframeCannotReadLocalFiles(self):
        (self.dir / "evil.html").write_text("""<iframe id="f" src="data.txt"></iframe>
            <script>
            onload = () => {
                let data;
                try { data = document.getElementById("f").contentDocument.body.innerText; }
                catch (e) { data = "blocked"; }
                parent.postMessage(data, "*");
            };
            </script>""")
        self.load("""<iframe src="evil.html"></iframe>
            <script>
            window.received = null;
            addEventListener("message", event => { window.received = event.data; });
            </script>""")
        if CAN_DISABLE_LOCAL_FILE_ACCESS:
            self.assertEqual(self.waitFor("window.received"), "blocked")
        else:
            # Local files are not loaded in frames at all
            QTest.qWait(500)
            self.assertEqual(self.evalJs("String(window.received)"), "null")

    def test_anchorLinkScrolls(self):
        self.clickLink("#sec")
        self.assertGreater(self.waitFor("window.scrollY || null"), 0)
        self.tab.openSourceFile.assert_not_called()
        self.tab.startPendingConversion.assert_not_called()
        self.desktopServices.openUrl.assert_not_called()

    def test_anchorLinkWithFileNameScrolls(self):
        self.clickLink("doc.md#sec")
        self.assertGreater(self.waitFor("window.scrollY || null"), 0)
        self.tab.openSourceFile.assert_not_called()

    def test_relativeLinkOpensFile(self):
        self.clickLink("other.md")
        self.tab.openSourceFile.assert_called_once_with(str(self.dir / "other.md"))

    def test_relativeLinkWithAnchorOpensFile(self):
        self.clickLink("other.md#sec")
        self.tab.openSourceFile.assert_called_once_with(str(self.dir / "other.md"))


if __name__ == "__main__":
    unittest.main()
