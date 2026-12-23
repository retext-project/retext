# This file is part of ReText
# Copyright: 2026 Demirci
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

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import QApplication

from ReText.editor import getColor
from ReText.highlighter import ReTextHighlighter

QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
app = QApplication.instance() or QApplication(sys.argv)


class TestFencedCode(unittest.TestCase):
    def getLineTypes(self, *lines):
        """Returns F for each line highlighted as a fence, C for each line
        highlighted as code, and a dot for any other line."""
        document = QTextDocument()
        highlighter = ReTextHighlighter(document)
        highlighter.docType = 'Markdown'
        document.setPlainText('\n'.join(lines))
        highlighter.rehighlight()
        result = ''
        block = document.begin()
        while block.isValid():
            formats = block.layout().formats()
            color = formats[0].format.foreground().color() if formats else None
            if color == getColor('codeSpans'):
                result += 'F'
            elif color == getColor('codeBlock'):
                result += 'C'
            else:
                result += '.'
            block = block.next()
        return result

    def test_openingFences(self):
        for fence in ('```', '~~~', '````', '``` python', '```c++', '```objective-c', '~~~.python',
                      '```{.python #id}', '~~~ python title="A title" linenums="1"'):
            with self.subTest(fence=fence):
                closingFence = fence[0] * (len(fence) - len(fence.lstrip(fence[0])))
                self.assertEqual(self.getLineTypes('text', fence, 'code', closingFence, 'text'), '.FCF.')

    def test_otherFencesDoNotCloseBlock(self):
        lineTypes = self.getLineTypes('````', '```', 'code', '```', '~~~~', '````', 'text')
        self.assertEqual(lineTypes, 'FCCCCF.')
        lineTypes = self.getLineTypes('~~~', '```', 'code', '~~~~', '~~~', 'text')
        self.assertEqual(lineTypes, 'FCCCF.')

    def test_textIsNotFence(self):
        for text in ('``', '~~struck~~', '```code```', '``` code ``` in text'):
            with self.subTest(text=text):
                self.assertEqual(self.getLineTypes(text, 'text')[1], '.')


if __name__ == '__main__':
    unittest.main()
