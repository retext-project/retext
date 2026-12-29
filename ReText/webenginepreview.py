# vim: ts=4:sw=4:expandtab

# This file is part of ReText
# Copyright: 2017-2025 Dmitry Shachnev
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

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QUrl
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFontInfo,
    QGuiApplication,
    QPalette,
    QTextDocument,
)
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlScheme,
    qWebEngineVersion,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QLabel

from ReText import globalCache, globalSettings
from ReText.editor import getColor
from ReText.syncscroll import SyncScroll

# A non-local page URL, so that remote images load; local files are reached
# via <base>. Must be registered before QApplication is created.
PREVIEW_SCHEME = 'retext-preview'

_previewScheme = QWebEngineUrlScheme(PREVIEW_SCHEME.encode())
_previewScheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
_previewScheme.setFlags(QWebEngineUrlScheme.Flag.LocalAccessAllowed)
QWebEngineUrlScheme.registerScheme(_previewScheme)

# With <base>, anchor links would navigate away from the page; scroll instead.
SCROLL_TO_ANCHOR_SCRIPT = '''
document.addEventListener("click", function (event) {
    var link = event.target.closest("a[href]");
    if (!link || !link.hash || link.href.split("#")[0] !== document.baseURI.split("#")[0])
        return;
    var target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
    if (target) {
        target.scrollIntoView();
        event.preventDefault();
    }
});
'''


# Before Qt WebEngine 6.9.1, disabling LocalContentCanAccessFileUrls makes the
# renderer hang when a local HTML file in an iframe embeds another local file.
CAN_DISABLE_LOCAL_FILE_ACCESS = (
    tuple(int(part) for part in qWebEngineVersion().split('.')[:3]) >= (6, 9, 1))


class ReTextWebEngineUrlRequestInterceptor(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        if (info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeXhr
                and info.requestUrl().isLocalFile()):
            # For security reasons, disable XMLHttpRequests to local files
            info.block(True)


def str_rgba(color: QColor):
    """ Todo: More elegant use of QColor with alpha in stylesheet """
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"

class UrlPopup(QLabel):
    def __init__(self, window):
        super().__init__(window)
        self.window = window

        self.setStyleSheet('''
            border: 1px solid {:s};
            border-radius: 3px;
            background: {:s};
            '''.format(str_rgba(getColor('urlPopupBorder')),
                       str_rgba(getColor('urlPopupArea'))))
        self.fontHeight = self.fontMetrics().height()
        self.setVisible(False)

    def pop(self, url: str):
        """ Show link target on mouse hover

        QWebEnginePage emits signal 'linkHovered' which provides
        url: str -- target of link hovered (or empty on mouse-release)
        """
        if url:
            self.setText(url)
            windowBottom = self.window.rect().bottom()
            textWidth = self.fontMetrics().horizontalAdvance(url)
            self.setGeometry(-2, windowBottom-self.fontHeight-6,
                    textWidth+10, self.fontHeight+10)
            self.setVisible(True)
        else:
            self.setVisible(False)


class ReTextWebEnginePage(QWebEnginePage):
    def __init__(self, parent, tab):
        QWebEnginePage.__init__(self, parent)
        self.tab = tab
        self.interceptor = ReTextWebEngineUrlRequestInterceptor(self)
        self.setUrlRequestInterceptor(self.interceptor)
        script = QWebEngineScript()
        script.setSourceCode(SCROLL_TO_ANCHOR_SCRIPT)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        self.scripts().insert(script)
        self.urlPopup = UrlPopup(self.tab.p)
        self.linkHovered.connect(self.urlPopup.pop)

    def setScrollPosition(self, pos):
        self.runJavaScript(f"window.scrollTo({pos.x()}, {pos.y()});")

    def getPositionMap(self, callback):
        def resultCallback(result):
            if result:
                return callback({int(a): b for a, b in result.items()})

        script = """
        var result = {};
        if (document.body) {
            // contentsSizeChanged can fire before the page has a <body>
            // yet (e.g. right after a navigation starts); querying it
            // too early would throw instead of just finding no elements.
            var elements = document.querySelectorAll('[data-posmap]');
            var bodyTop = document.body.getBoundingClientRect().top;
            for (var i = 0; i < elements.length; ++i) {
                var element = elements[i];
                value = element.getAttribute('data-posmap');
                bottom = element.getBoundingClientRect().bottom - bodyTop;
                result[value] = bottom;
            }
        }
        result;
        """
        self.runJavaScript(script, resultCallback)

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceId):
        print(f"level={level!r} message={message!r} lineNumber={lineNumber!r} sourceId={sourceId!r}")

    def acceptNavigationRequest(self, url, type, isMainFrame):
        if not isMainFrame:
            # Before Qt WebEngine 6.9.1, local HTML files in frames could read other local files
            return CAN_DISABLE_LOCAL_FILE_ACCESS or not url.isLocalFile()
        if url.scheme() == "data":
            return True
        if url.isLocalFile():
            localFile = url.toLocalFile()
            if localFile == self.tab.fileName:
                self.tab.startPendingConversion()
                return False
            if self.tab.openSourceFile(localFile):
                return False
        if globalSettings.handleWebLinks:
            return True
        QDesktopServices.openUrl(url)
        return False


class ReTextWebEnginePreview(QWebEngineView):

    def __init__(self, tab,
                 editorPositionToSourceLineFunc,
                 sourceLineToEditorPositionFunc):

        QWebEngineView.__init__(self, parent=tab)
        webPage = ReTextWebEnginePage(self, tab)

        handCursor = QCursor(Qt.CursorShape.PointingHandCursor)
        arrowCursor = QCursor(Qt.CursorShape.ArrowCursor)
        webPage.linkHovered.connect(lambda value: self.setCursor(handCursor if value else arrowCursor))

        self.setPage(webPage)

        self.editBox = tab.editBox
        self.syncscroll = SyncScroll(
            webPage,
            editorPositionToSourceLineFunc,
            sourceLineToEditorPositionFunc,
            setEditorScrollValueFunc=self.editBox.verticalScrollBar().setValue,
        )

        settings = self.settings()
        settings.setDefaultTextEncoding('utf-8')
        if CAN_DISABLE_LOCAL_FILE_ACCESS:
            # Local HTML files, e.g. in iframes, must not be able to read other local files
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        # QGuiApplication.instance().styleHints().colorScheme() does not seem to
        # work properly on KDE Plasma, so let's re-use the same approach as our
        # editor uses.
        palette = QApplication.palette()
        windowColor = palette.color(QPalette.ColorRole.Window)
        if windowColor.lightness() <= 150:
            settings.setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, True)

        # Events relevant to sync scrolling
        self.editBox.cursorPositionChanged.connect(self._handleCursorPositionChanged)
        self.editBox.verticalScrollBar().valueChanged.connect(self.syncscroll.handleEditorScrolled)
        self.editBox.resized.connect(self._handleEditorResized)

        # When preview is scrolled, update the editor scroll accordingly
        webPage.scrollPositionChanged.connect(self.syncscroll.handlePreviewScrolled)

        # Scroll the preview when the mouse wheel is used to scroll
        # beyond the beginning/end of the editor
        self.editBox.scrollLimitReached.connect(self._handleWheelEvent)

    def setFont(self, font):
        settings = self.settings()
        settings.setFontFamily(QWebEngineSettings.FontFamily.StandardFont,
                               font.family())
        pixelSize = QFontInfo(font).pixelSize()
        settings.setFontSize(QWebEngineSettings.FontSize.DefaultFontSize, pixelSize)
        settings.setFontSize(QWebEngineSettings.FontSize.DefaultFixedFontSize, pixelSize)

    def setHtml(self, html, fileName):
        # as_uri() percent-encodes everything that would need escaping in HTML
        baseUrl = Path(fileName).as_uri()
        html = html.replace('<head>', f'<head>\n<base href="{baseUrl}">', 1)
        pageUrl = QUrl(baseUrl)
        pageUrl.setScheme(PREVIEW_SCHEME)
        # A hack to prevent WebEngine from stealing the focus
        self.setEnabled(False)
        super().setHtml(html, pageUrl)
        self.setEnabled(True)

    def _handleWheelEvent(self, event):
        # Only pass wheelEvents on to the preview if syncscroll is
        # controlling the position of the preview
        if self.syncscroll.isActive():
            QGuiApplication.sendEvent(self.focusProxy(), event)

    def event(self, event):
        # Work-around https://bugreports.qt.io/browse/QTBUG-43602
        if event.type() == QEvent.Type.ChildAdded:
            event.child().installEventFilter(self)
        elif event.type() == QEvent.Type.ChildRemoved:
            event.child().removeEventFilter(self)
        return super().event(event)

    def eventFilter(self, object, event):
        if event.type() == QEvent.Type.Wheel:
            if QGuiApplication.keyboardModifiers() == Qt.KeyboardModifier.ControlModifier:
                self.wheelEvent(event)
                return True
        return False

    def findText(self, text, flags):
        options = QWebEnginePage.FindFlag(0)
        if flags & QTextDocument.FindFlag.FindBackward:
            options |= QWebEnginePage.FindFlag.FindBackward
        if flags & QTextDocument.FindFlag.FindCaseSensitively:
            options |= QWebEnginePage.FindFlag.FindCaseSensitively
        super().findText(text, options)
        return True

    def disconnectExternalSignals(self):
        self.editBox.cursorPositionChanged.disconnect(self._handleCursorPositionChanged)
        self.editBox.verticalScrollBar().valueChanged.disconnect(self.syncscroll.handleEditorScrolled)
        self.editBox.resized.disconnect(self._handleEditorResized)

        self.editBox.scrollLimitReached.disconnect(self._handleWheelEvent)
        # Disconnect preview scroll synchronization
        self.page().scrollPositionChanged.disconnect(self.syncscroll.handlePreviewScrolled)
        # If this timer is still pending when the page is actually deleted
        # (a few event loop iterations after deleteLater()), it would fire
        # later and call back into the now-deleted page, raising
        # "RuntimeError: wrapped C/C++ object ... has been deleted".
        self.syncscroll.stabilityTimer.stop()

    def _handleCursorPositionChanged(self):
        editorCursorPosition = self.editBox.verticalScrollBar().value() + \
                       self.editBox.cursorRect().top()
        self.syncscroll.handleCursorPositionChanged(editorCursorPosition)

    def _handleEditorResized(self, rect):
        self.syncscroll.handleEditorResized(rect.height())

    def wheelEvent(self, event):
        if QGuiApplication.keyboardModifiers() == Qt.KeyboardModifier.ControlModifier:
            newZoomFactor = globalCache.webEngineZoomFactor * (1.001 ** event.angleDelta().y())
            # Valid values are within the range from 0.25 to 5.0.
            globalCache.webEngineZoomFactor = max(min(newZoomFactor, 5.0), 0.25)
            self.setZoomFactor(globalCache.webEngineZoomFactor)
        return super().wheelEvent(event)

    def showEvent(self, event):
        self.setZoomFactor(globalCache.webEngineZoomFactor)
        return super().showEvent(event)
