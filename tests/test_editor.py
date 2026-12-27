# vim: ts=4:sw=4:expandtab

# This file is part of ReText
# Copyright: 2014-2025 Dmitry Shachnev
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
from unittest.mock import patch

from markups import MarkdownMarkup, ReStructuredTextMarkup
from PyQt6.QtCore import QEvent, QMimeData, Qt
from PyQt6.QtGui import QImage, QKeyEvent, QTextCursor, QTextDocument
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from ReText.editor import ReTextEdit, documentIndentLess, documentIndentMore

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
# Keep a reference so it is not garbage collected
app = QApplication.instance() or QApplication(sys.argv)

class SettingsMock:
    tabWidth = 4
    tabInsertsSpaces = True

class TestIndentation(unittest.TestCase):
    def setUp(self):
        self.document = QTextDocument()
        self.document.setPlainText('foo\nbar\nbaz')
        self.settings = SettingsMock()

    def test_indentMore(self):
        cursor = QTextCursor(self.document)
        cursor.setPosition(4)
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('foo\n    bar\nbaz',
                         self.document.toPlainText())
        cursor.setPosition(3)
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('foo \n    bar\nbaz',
                         self.document.toPlainText())

    def test_indentMoreWithTabs(self):
        cursor = QTextCursor(self.document)
        self.settings.tabInsertsSpaces = False
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('\tfoo\nbar\nbaz', self.document.toPlainText())

    def test_indentMoreWithSelection(self):
        cursor = QTextCursor(self.document)
        cursor.setPosition(1)
        cursor.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
        self.assertEqual('oo\u2029ba', # \u2029 is paragraph separator
                         cursor.selectedText())
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('    foo\n    bar\nbaz',
                         self.document.toPlainText())

    def test_indentMoreWithSelectionEndingAtLineStart(self):
        cursor = QTextCursor(self.document)
        cursor.setPosition(0)
        cursor.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
        self.assertEqual('foo\u2029bar\u2029', cursor.selectedText())
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('    foo\n    bar\nbaz',
                         self.document.toPlainText())

    def test_indentMoreInList(self):
        self.document.setPlainText('- one\n- ')
        cursor = QTextCursor(self.document)
        cursor.setPosition(8)
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('- one\n    - ', self.document.toPlainText())

        self.document.setPlainText('- one\n- ')
        cursor.setPosition(5)
        documentIndentMore(self.document, cursor, self.settings)
        self.assertEqual('- one   \n- ', self.document.toPlainText())

    def test_indentLess(self):
        self.document.setPlainText('        foo')
        cursor = QTextCursor(self.document)
        cursor.setPosition(10)
        documentIndentLess(self.document, cursor, self.settings)
        self.assertEqual('    foo', self.document.toPlainText())
        documentIndentLess(self.document, cursor, self.settings)
        self.assertEqual('foo', self.document.toPlainText())

    def test_indentLessWithSelection(self):
        self.document.setPlainText('    foo\n    bar\nbaz')
        cursor = QTextCursor(self.document)
        cursor.setPosition(5)
        cursor.setPosition(11, QTextCursor.MoveMode.KeepAnchor)
        documentIndentLess(self.document, cursor, self.settings)
        self.assertEqual('foo\nbar\nbaz', self.document.toPlainText())


    def test_indentLessWithSelectionEndingAtLineStart(self):
        self.document.setPlainText('    foo\n    bar\n    baz')
        cursor = QTextCursor(self.document)
        cursor.setPosition(0)
        cursor.setPosition(16, QTextCursor.MoveMode.KeepAnchor)
        documentIndentLess(self.document, cursor, self.settings)
        self.assertEqual('foo\nbar\n    baz', self.document.toPlainText())

class TestClipboardHandling(unittest.TestCase):
    class DummyReTextTab:
        def __init__(self):
            self.markupClass = None

        def getActiveMarkupClass(self):
            return self.markupClass

    def setUp(self):
        self.p = self
        self.editor = ReTextEdit(self)
        self.dummytab = self.DummyReTextTab()
        self.editor.tab = self.dummytab

    def _create_image(self):
        image = QImage(80, 60, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.green)
        return image

    def test_pasteText(self):
        mimeData = QMimeData()
        mimeData.setText('pasted text')
        self.editor.insertFromMimeData(mimeData)
        self.assertTrue('pasted text' in self.editor.toPlainText())

    def test_pasteHtmlConvertedToMarkdown(self):
        mimeData = QMimeData()
        mimeData.setText('plain text fallback')
        mimeData.setHtml('<p>Hello <strong>world</strong></p>')
        self.dummytab.markupClass = MarkdownMarkup
        self.editor.insertFromMimeData(mimeData)
        pasted = self.editor.toPlainText()
        self.assertIn('Hello **world**', pasted)

    def test_pasteHtmlConvertedToMarkdown_lists(self):
        mimeData = QMimeData()
        mimeData.setHtml(
            '<ul>'
            '<li>Item 1</li>'
            '<li><ul><li>Item 1.1</li></ul></li>'
            '<li>Item 2</li>'
            '</ul>'
        )
        self.dummytab.markupClass = MarkdownMarkup
        self.editor.insertFromMimeData(mimeData)
        self.assertEqual(
            self.editor.toPlainText(),
            '- Item 1\n'
            '    - Item 1.1\n'
            '- Item 2',
        )

    @patch.object(ReTextEdit, 'getImageFilename', return_value='/tmp/myimage.jpg')
    @patch.object(QImage, 'save')
    def test_pasteImage_Markdown(self, _mock_image, _mock_editor):
        mimeData = QMimeData()
        mimeData.setImageData(self._create_image())
        app.clipboard().setMimeData(mimeData)
        self.dummytab.markupClass = MarkdownMarkup
        self.dummytab.fileName = '/tmp/foo.md'

        self.editor.pasteImage()
        self.assertTrue('![myimage](myimage.jpg)' in self.editor.toPlainText())

    @patch.object(ReTextEdit, 'getImageFilename', return_value='/tmp/myimage.jpg')
    @patch.object(QImage, 'save')
    def test_pasteImage_RestructuredText(self, _mock_image, _mock_editor):
        mimeData = QMimeData()
        mimeData.setImageData(self._create_image())
        app.clipboard().setMimeData(mimeData)
        self.dummytab.markupClass = ReStructuredTextMarkup
        self.dummytab.fileName = '/tmp/foo.rst'

        self.editor.pasteImage()
        self.assertTrue('.. image:: myimage.jpg' in self.editor.toPlainText())

    def test_getImageMarkup_RestructuredText_escapesPath(self):
        self.dummytab.markupClass = ReStructuredTextMarkup
        self.dummytab.fileName = None

        self.assertEqual(self.editor.getImageMarkup('my image.jpg'),
                         '.. image:: my\\ image.jpg')
        self.assertEqual(self.editor.getImageMarkup('images\\my.jpg'),
                         '.. image:: images\\\\my.jpg')


class TestSurround(unittest.TestCase):

    def setUp(self):
        self.p = self
        self.editor = ReTextEdit(self)
        self.document = QTextDocument()
        self.document.setPlainText('foo bar baz qux corge grault')
        self.cursor = QTextCursor(self.document)

    def getText(self, key):
        if key == Qt.Key.Key_ParenLeft:
            return '('
        if key == Qt.Key.Key_BracketLeft:
            return '['
        if key == Qt.Key.Key_Underscore:
            return '_'
        if key == Qt.Key.Key_Asterisk:
            return '*'
        if key == Qt.Key.Key_QuoteDbl:
            return '"'
        if key == Qt.Key.Key_Apostrophe:
            return '\''

    def getEvent(self, key):
        return QKeyEvent(
            QEvent.Type.KeyPress,
            key,
            Qt.KeyboardModifier.NoModifier,
            text=self.getText(key),
        )

    def test_isSurroundKey(self):
        # close keys should not start a surrounding
        self.assertFalse(self.editor.isSurroundKey(Qt.Key.Key_ParenRight))
        self.assertFalse(self.editor.isSurroundKey(Qt.Key.Key_BracketRight))

        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_ParenLeft))
        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_BracketLeft))
        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_Underscore))
        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_Asterisk))
        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_QuoteDbl))
        self.assertTrue(self.editor.isSurroundKey(Qt.Key.Key_Apostrophe))

    def test_getCloseKey(self):
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_Underscore), Qt.Key.Key_Underscore),
            '_',
        )
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_Asterisk), Qt.Key.Key_Asterisk),
            '*',
        )
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_QuoteDbl), Qt.Key.Key_QuoteDbl),
            '"',
        )
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_Apostrophe), Qt.Key.Key_Apostrophe),
            '\'',
        )
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_ParenLeft), Qt.Key.Key_ParenLeft),
            ')',
        )
        self.assertEqual(
            self.editor.getCloseKey(self.getEvent(Qt.Key.Key_BracketLeft), Qt.Key.Key_BracketLeft),
            ']',
        )

    def changeCursor(self, posI, posF):
        self.cursor.setPosition(posI)
        self.cursor.setPosition(posF, QTextCursor.MoveMode.KeepAnchor)

    def test_surroundText(self):

        self.changeCursor(0, 3)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_Underscore),
            Qt.Key.Key_Underscore,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ bar baz qux corge grault')

        self.changeCursor(6, 9)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_Asterisk),
            Qt.Key.Key_Asterisk,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ *bar* baz qux corge grault')

        self.changeCursor(12, 15)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_QuoteDbl),
            Qt.Key.Key_QuoteDbl,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ *bar* "baz" qux corge grault')

        self.changeCursor(18, 21)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_Apostrophe),
            Qt.Key.Key_Apostrophe,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ *bar* "baz" \'qux\' corge grault')

        self.changeCursor(24, 29)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_ParenLeft),
            Qt.Key.Key_ParenLeft,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ *bar* "baz" \'qux\' (corge) grault')

        self.changeCursor(32, 38)
        self.editor.surroundText(
            self.cursor,
            self.getEvent(Qt.Key.Key_BracketLeft),
            Qt.Key.Key_BracketLeft,
        )
        self.assertEqual(self.document.toPlainText(), '_foo_ *bar* "baz" \'qux\' (corge) [grault]')

class TestOrderedListMode(unittest.TestCase):

    class DummyReTextTab:
        def __init__(self):
            self.markupClass = None

        def getActiveMarkupClass(self):
            return self.markupClass

    def setUp(self):
        self.p = self

    def test_increment(self):
        editor = ReTextEdit(self)
        editor.tab = self.DummyReTextTab()
        QTest.keyClicks(editor, '1. Hello')
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, 'World')
        self.assertEqual(editor.document().toPlainText(), '1. Hello\n2. World')

    def test_repeat(self):
        class TestSettings:
            orderedListMode = 'repeat'
            useFakeVim = False
        editor = ReTextEdit(self, settings=TestSettings())
        editor.tab = self.DummyReTextTab()
        QTest.keyClicks(editor, '1. Hello')
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, 'World')
        self.assertEqual(editor.document().toPlainText(), '1. Hello\n1. World')

class TestTableEditing(unittest.TestCase):
    def getActiveMarkupClass(self):
        return self.markupClass

    def tableEditor(self, markupClass, table):
        self.p = self
        self.markupClass = markupClass
        editor = ReTextEdit(self)
        editor.setPlainText(table)
        editor.enableTableMode(True)
        return editor

    def deleteFromTable(self, markupClass, table, text):
        editor = self.tableEditor(markupClass, table)
        editor.setTextCursor(editor.document().find(text))
        QTest.keyClick(editor, Qt.Key.Key_Backspace)
        return editor

    def test_shrinkMarkdownColumnPreservesPadding(self):
        before = (
            'foo  | bar  | baz\n'
            '---- | ---- | ----\n'
            'test | test | test')
        editor = self.deleteFromTable(MarkdownMarkup, before, 'test')

        expected = (
            'foo | bar  | baz\n'
            '--- | ---- | ----\n'
            '    | test | test')
        self.assertEqual(editor.toPlainText(), expected)
        self.assertEqual(editor.textCursor().positionInBlock(), 0)

    def test_wideMarkdownCells(self):
        before = '| abc | def |\n|-----|-----|\n| x   | y   |'
        editor = self.tableEditor(MarkdownMarkup, before)
        editor.setTextCursor(editor.document().find('x'))
        editor.insertPlainText('你好')
        expanded = '| abc | def |\n|-----|-----|\n| 你好| y   |'
        self.assertEqual(editor.toPlainText(), expanded)
        self.assertEqual(editor.textCursor().positionInBlock(), 4)
        editor.undo()
        self.assertEqual(editor.toPlainText(), before)
        editor.redo()
        self.assertEqual(editor.toPlainText(), expanded)
        editor.insertPlainText('！')
        self.assertEqual(editor.toPlainText(),
                         '| abc   | def |\n|-------|-----|\n| 你好！| y   |')
        QTest.keyClick(editor, Qt.Key.Key_Backspace)
        self.assertEqual(editor.toPlainText(), expanded)

    def test_replaceWideCharacterInMarkdown(self):
        editor = self.tableEditor(MarkdownMarkup, '| abc | def |\n|-----|-----|\n| 你好| y   |')
        editor.setTextCursor(editor.document().find('好'))
        editor.insertPlainText('a')
        self.assertEqual(editor.toPlainText(), '| abc | def |\n|-----|-----|\n| 你a | y   |')

    def test_editAfterWideCharacterInGrid(self):
        before = '+-----+-----+\n| 你好| abc |\n+-----+-----+'
        editor = self.tableEditor(ReStructuredTextMarkup, before)
        cursor = editor.document().find('abc')
        cursor.clearSelection()
        editor.setTextCursor(cursor)
        editor.insertPlainText('中文')
        self.assertEqual(editor.toPlainText(), '+-----+--------+\n| 你好| abc中文|\n+-----+--------+')

    def test_shrinkGridColumnPreservesPadding(self):
        before = (
            '  +------+------------+-----+\n'
            '  | Name | heading 2  | End |\n'
            '  +======+============+=====+\n'
            '  | item | line 1     | 200 |\n'
            '  +------+------------+-----+')
        editor = self.deleteFromTable(ReStructuredTextMarkup, before, ' 1')

        expected = (
            '  +------+-----------+-----+\n'
            '  | Name | heading 2 | End |\n'
            '  +======+===========+=====+\n'
            '  | item | line      | 200 |\n'
            '  +------+-----------+-----+')
        self.assertEqual(editor.toPlainText(), expected)
        self.assertEqual(editor.textCursor().position(), expected.index('line') + len('line'))

    def pressReturn(self, editor, after, key=Qt.Key.Key_Return, modifiers=Qt.KeyboardModifier.NoModifier):
        cursor = editor.document().find(after)
        cursor.clearSelection()
        editor.setTextCursor(cursor)
        QTest.keyClick(editor, key, modifiers)

    def test_returnSplitsOnlyCurrentGridCell(self):
        before = (
            '+----------+--------+--------+\n'
            '| .. key:: | line 1 |        |\n'
            '|    :arg: | line 2 | keep   |\n'
            '|    :val: | line 3 |        |\n'
            '+----------+--------+--------+\n'
            '| next     | row    | 200    |\n'
            '+----------+--------+--------+')
        for prefix, suffix in [('li', 'ne 1'), ('line 1', '')]:
            with self.subTest(prefix=prefix):
                editor = self.tableEditor(ReStructuredTextMarkup, before)
                self.pressReturn(editor, prefix)

                expected = (
                    '+----------+--------+--------+\n'
                    f'| .. key:: | {prefix:6} |        |\n'
                    f'|    :arg: | {suffix:6} | keep   |\n'
                    '|    :val: | line 2 |        |\n'
                    '|          | line 3 |        |\n'
                    '+----------+--------+--------+\n'
                    '| next     | row    | 200    |\n'
                    '+----------+--------+--------+')
                self.assertEqual(editor.toPlainText(), expected)
                self.assertEqual(editor.textCursor().blockNumber(), 2)
                self.assertEqual(editor.textCursor().positionInBlock(), 13)
                editor.undo()
                self.assertEqual(editor.toPlainText(), before)

    def test_returnReusesBlankGridCellLine(self):
        before = (
            '  +-----+------+\n'
            '  | a+b | a\U0001d11ebc |\n'
            '  | \U0001d11e   |      |\n'
            '  +=====+======+')
        editor = self.tableEditor(ReStructuredTextMarkup, before)
        self.pressReturn(editor, 'a\U0001d11e', Qt.Key.Key_Enter)

        expected = (
            '  +-----+------+\n'
            '  | a+b | a\U0001d11e   |\n'
            '  | \U0001d11e   | bc   |\n'
            '  +=====+======+')
        self.assertEqual(editor.toPlainText(), expected)
        self.assertEqual(editor.textCursor().position(), editor.document().find('bc').selectionStart())

    def test_returnAfterWideMarkdownCell(self):
        before = '| 中文 | a\u0301b |\n| ---- | -- |'
        editor = self.tableEditor(MarkdownMarkup, before)
        self.pressReturn(editor, 'a\u0301b')
        self.assertEqual(editor.toPlainText(), '| 中文 | a\u0301b |\n|      |    |\n| ---- | -- |')
        self.assertEqual(editor.textCursor().positionInBlock(), 11)

    def test_returnAddsMarkdownRow(self):
        before = (
            '| abc | def |\n'
            '| --- | --- |')
        expected = (
            '| abc | def |\n'
            '|     |     |\n'
            '| --- | --- |')
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            with self.subTest(key=key):
                editor = self.tableEditor(MarkdownMarkup, before)
                self.pressReturn(editor, 'ab', key)
                self.assertEqual(editor.toPlainText(), expected)

    def test_shiftReturnAddsGridRow(self):
        before = (
            '| abc | def |\n'
            '+-----+-----+')
        editor = self.tableEditor(ReStructuredTextMarkup, before)
        self.pressReturn(editor, 'ab', modifiers=Qt.KeyboardModifier.ShiftModifier)
        expected = (
            '| abc | def |\n'
            '+-----+-----+\n'
            '|     |     |\n'
            '+-----+-----+')
        self.assertEqual(editor.toPlainText(), expected)

class TestMoveLine(unittest.TestCase):
    def setUp(self):
        self.p = self
        self.editor = ReTextEdit(self)

    def test_moveLastLineUp(self):
        for text, expected in (
            ('one\ntwo', 'two\none'),
            ('one\ntwo\nthree', 'one\nthree\ntwo'),
            ('one\ntwo\n', 'one\n\ntwo'),
            ('one\n\U0001f98atwo', '\U0001f98atwo\none'),
        ):
            with self.subTest(text=text):
                self.editor.setPlainText(text)
                cursor = self.editor.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.editor.setTextCursor(cursor)
                self.editor.moveLineUp()
                self.assertEqual(self.editor.toPlainText(), expected)
                self.editor.undo()
                self.assertEqual(self.editor.toPlainText(), text)

    def test_moveLineDownToEnd(self):
        for text, expected in (
            ('one\ntwo', 'two\none'),
            ('one\ntwo\nthree', 'one\nthree\ntwo'),
            ('one\ntwo\n', 'one\n\ntwo'),
            ('one\n\U0001f98atwo', '\U0001f98atwo\none'),
        ):
            with self.subTest(text=text):
                self.editor.setPlainText(text)
                cursor = self.editor.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.movePosition(QTextCursor.MoveOperation.PreviousBlock)
                self.editor.setTextCursor(cursor)
                self.editor.moveLineDown()
                self.assertEqual(self.editor.toPlainText(), expected)
                self.editor.undo()
                self.assertEqual(self.editor.toPlainText(), text)

    def test_moveInteriorLine(self):
        for method, expected in (
            (self.editor.moveLineUp, 'two\none\nthree\nfour'),
            (self.editor.moveLineDown, 'one\nthree\ntwo\nfour'),
        ):
            with self.subTest(method=method):
                self.editor.setPlainText('one\ntwo\nthree\nfour')
                cursor = self.editor.textCursor()
                cursor.setPosition(self.editor.document().findBlockByNumber(1).position())
                self.editor.setTextCursor(cursor)
                method()
                self.assertEqual(self.editor.toPlainText(), expected)

    def test_movePastDocumentBoundary(self):
        for text in ('', 'one', 'one\ntwo'):
            with self.subTest(text=text):
                self.editor.setPlainText(text)
                self.editor.moveLineUp()
                self.assertEqual(self.editor.toPlainText(), text)
                cursor = self.editor.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.editor.setTextCursor(cursor)
                self.editor.moveLineDown()
                self.assertEqual(self.editor.toPlainText(), text)


if __name__ == '__main__':
    unittest.main()
