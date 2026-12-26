# vim: ts=4:sw=4:expandtab

# This file is part of ReText
# Copyright: 2018-2024 Dmitry Shachnev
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
from itertools import product
from textwrap import dedent
from unittest import TestCase, skipIf
from unittest.mock import patch

from markdown import Markdown, markdown
from markdown.extensions.codehilite import CodeHilite, CodeHiliteExtension
from markdown.extensions.fenced_code import FencedCodeExtension

from ReText.mdx_posmap import PosMapExtension

try:
    from pymdownx.superfences import SuperFencesCodeExtension
except ImportError:
    SuperFencesCodeExtension = None


class PosMapTest(TestCase):
    maxDiff = None
    extensionsPosMap = [
        CodeHiliteExtension(),
        FencedCodeExtension(),
        PosMapExtension()
    ]
    extensionsNoPosMap = [
        CodeHiliteExtension(),
        FencedCodeExtension()
    ]

    def test_normalUse(self):
        text = dedent("""\
        # line 1

        - line 3
        - line 4
        - line 5

        line 7
        line 8

            code block, line 10
        """)
        html = markdown(text, extensions=[PosMapExtension()])
        self.assertIn('<h1 data-posmap="1">line 1</h1>', html)
        self.assertIn('<ul data-posmap="5">', html)
        self.assertIn('<p data-posmap="8">', html)
        self.assertIn('<pre data-posmap="10"><code>code block, line 10', html)
        self.assertNotIn("posmapmarker", html)

    def test_listEnd(self):
        for marker, tag in [('1.', 'ol'), ('-', 'ul')]:
            for ending in ['', '\n']:
                with self.subTest(marker=marker, ending=ending):
                    text = f'{marker} first\n{marker} second{ending}'
                    html = markdown(text, extensions=[PosMapExtension()])
                    self.assertIn(f'<{tag} data-posmap="2">', html)

    def test_codeBlockEnd(self):
        blocks = ['    first\n    second', '~~~\nfirst\nsecond\n~~~']
        cases = product(blocks, ['\n', '\r\n'], ['', '\n', '\n\n'], [False, True])
        for block, newline, ending, highlighted in cases:
            text = (block + ending).replace('\n', newline)
            with self.subTest(text=text, highlighted=highlighted):
                extensions = [FencedCodeExtension(), PosMapExtension()]
                if highlighted:
                    extensions.append(CodeHiliteExtension())
                html = markdown(text, extensions=extensions)
                self.assertEqual(html.count('data-posmap='), 1)
                self.assertIn(f'data-posmap="{len(text.splitlines())}"', html)

    def test_codeBlockAfterList(self):
        text = 'Intro\n\n- item\n\n~~~\nexample\n~~~'
        html = markdown(text, extensions=[FencedCodeExtension(), PosMapExtension()])
        self.assertIn('<p data-posmap="1">Intro</p>', html)
        self.assertIn('<ul data-posmap="3">', html)
        self.assertIn('<pre data-posmap="7" data-posmap-eof="">', html)

    def test_nonCodeEnd(self):
        for text in ['Last paragraph', '<div>Last block</div>', '<pre><code>literal</code></pre>']:
            self.assertEqual(markdown(text, extensions=[PosMapExtension()]), markdown(text))

    def test_literalCodeIsNotAnEndMarker(self):
        blocks = [
            '<div>\n    <pre><code>alpha</code></pre>\n    <p>omega</p></div>',
            '<pre><code>alpha\n    omega</code></pre>',
            '<div class="codehilite"><pre><span></span><code>alpha\n    omega</code></pre></div>',
        ]
        for block in blocks:
            with self.subTest(block=block):
                self.assertEqual(markdown(block, extensions=self.extensionsPosMap), markdown(block))

    def test_literalAndGeneratedCode(self):
        literal = '<div>\n    <pre><code>alpha</code></pre>\n    <p>omega</p></div>'
        for code in ['~~~\nexample\n~~~', '    example']:
            with self.subTest(code=code):
                html = markdown(code + '\n\n' + literal, extensions=self.extensionsPosMap)
                self.assertNotIn('data-posmap-eof', html)
                self.assertTrue(html.endswith(literal))
                html = markdown(literal + '\n\n' + code, extensions=self.extensionsPosMap)
                self.assertTrue(html.startswith(literal))
                self.assertEqual(html.count('data-posmap-eof'), 1)

    def assertHighlightedBlock(self, text, html, expected):
        marker = f'<pre data-posmap="{len(text.splitlines())}" data-posmap-eof="">'
        self.assertMultiLineEqual(html, expected.replace('<pre>', marker, 1))

    def test_legacyCodeHilite(self):
        # Markdown 3.0 and 3.1 omit the code element with Pygments.
        block = '<div class="codehilite"><pre><span></span>alpha\nomega\n</pre></div>'
        with patch.object(CodeHilite, 'hilite', return_value=block):
            for text in ['    alpha\n    omega', '~~~\nalpha\nomega\n~~~']:
                with self.subTest(text=text):
                    html = markdown(text, extensions=self.extensionsPosMap)
                    self.assertHighlightedBlock(text, html, block)
        self.assertEqual(markdown(block, extensions=self.extensionsPosMap), block)

    def test_highlightC(self):
        text = dedent("""\
        ```c
        #include <stdio.h>

        int main(int argc, char **argv)
        {
            printf("Hello, world!\\n");
        }
        ```""")
        html = markdown(text, extensions=self.extensionsPosMap)
        expected = markdown(text, extensions=self.extensionsNoPosMap)
        self.assertIn('<div class="codehilite">', html)
        self.assertHighlightedBlock(text, html, expected)

    def test_highlightEmptyC(self):
        text = dedent("""\
        ```c

        ```""")
        html = markdown(text, extensions=self.extensionsPosMap)
        expected = markdown(text, extensions=self.extensionsNoPosMap)
        self.assertIn('<div class="codehilite">', html)
        self.assertHighlightedBlock(text, html, expected)

    def test_highlightPython(self):
        text = dedent("""\
        ```python
        if __name__ == "__main__":
            print("Hello, world!")
        ```""")
        html = markdown(text, extensions=self.extensionsPosMap)
        expected = markdown(text, extensions=self.extensionsNoPosMap)
        self.assertIn('<div class="codehilite">', html)
        self.assertHighlightedBlock(text, html, expected)

    def test_highlightEmptyPython(self):
        text = dedent("""\
        ```python

        ```""")
        html = markdown(text, extensions=self.extensionsPosMap)
        expected = markdown(text, extensions=self.extensionsNoPosMap)
        self.assertIn('<div class="codehilite">', html)
        self.assertHighlightedBlock(text, html, expected)

    def test_traditionalCodeBlock(self):
        text = dedent("""\
            :::python
            if __name__ == "__main__":
                print("Hello, world!")

        a paragraph following the code block, line 5
        """)
        extensions = [CodeHiliteExtension(), PosMapExtension()]
        html = markdown(text, extensions=extensions)
        self.assertNotIn('posmapmarker', html)
        self.assertIn('<div class="codehilite">', html)
        self.assertIn('<p data-posmap="5">', html)

    def checkManyConversions(self, codeExtensions):
        text = "```python\nimport sys\n```"
        expected = markdown(text, extensions=codeExtensions)
        # Every update of the preview creates a new Markdown object, and all
        # updates of a tab happen in the same process.
        for _ in range(sys.getrecursionlimit()):
            md = Markdown(extensions=[*codeExtensions, PosMapExtension()])
        self.assertHighlightedBlock(text, md.convert(text), expected)

    def test_manyConversions(self):
        self.checkManyConversions([CodeHiliteExtension(), FencedCodeExtension()])

    @skipIf(SuperFencesCodeExtension is None,
            "pymdownx module is not available")
    def test_legacySuperFences(self):
        block = '<div class="highlight"><pre><span></span>alpha\nomega\n</pre></div>'
        text = '~~~text\nalpha\nomega\n~~~'
        with patch('pymdownx.highlight.Highlight.highlight', return_value=block):
            html = markdown(text, extensions=[SuperFencesCodeExtension(), PosMapExtension()])
            self.assertHighlightedBlock(text, html, block)
        html = markdown(block, extensions=[SuperFencesCodeExtension(), PosMapExtension()])
        self.assertEqual(html, block)

    @skipIf(SuperFencesCodeExtension is None,
            "pymdownx module is not available")
    def test_manyConversionsSuperFences(self):
        self.checkManyConversions([SuperFencesCodeExtension()])

    @skipIf(SuperFencesCodeExtension is None,
            "pymdownx module is not available")
    def test_superFences(self):
        text = dedent("""\
        ```bash
        tee ~/test << EOF
        A

        B

        C
        EOF
        ```""")
        extensions = [SuperFencesCodeExtension(), PosMapExtension()]
        html = markdown(text, extensions=extensions)
        self.assertNotIn("posmapmarker", html)
        expected = markdown(text, extensions=[SuperFencesCodeExtension()])
        self.assertHighlightedBlock(text, html, expected)

    @skipIf(SuperFencesCodeExtension is None,
            "pymdownx module is not available")
    def test_superFencesInList(self):
        text = dedent("""\
        1.  List item 1

            ```python
            import sys

            sys.stdout.write("Hello, world!")


            sys.stdout.write("One more call.")
            ```

        2.  List item 2
        """)
        extensions = [SuperFencesCodeExtension(), PosMapExtension()]
        html = markdown(text, extensions=extensions)
        self.assertIn('<ol data-posmap="12">', html)
        html = html.replace(' data-posmap="12"', "")
        self.assertNotIn("posmapmarker", html)
        expected = markdown(text, extensions=[SuperFencesCodeExtension()])
        self.assertMultiLineEqual(html, expected)
