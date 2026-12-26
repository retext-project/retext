'''
Position Map Extension for Python-Markdown
==========================================

This extension adds data-posmap attributes to the generated HTML elements that
can be used to relate HTML elements to the corresponding lines in the markdown
input file.

Note: the line number stored in the data-posmap attribute corresponds to the
      empty line *after* the markdown block that the HTML was generated from.

Copyright 2016 [Maurice van der Pot](griffon26@kfk4ever.com)
          2017-2024 Dmitry Shachnev

License: [BSD](http://www.opensource.org/licenses/bsd-license.php)

'''

import re
from xml.etree.ElementTree import SubElement

from markdown.blockprocessors import BlockProcessor
from markdown.extensions import Extension
from markdown.extensions.codehilite import CodeHilite
from markdown.preprocessors import Preprocessor
from markdown.treeprocessors import Treeprocessor
from markdown.util import HTML_PLACEHOLDER_RE

try:
    from pymdownx.highlight import Highlight
except ImportError:
    Highlight = None


POSMAP_MARKER_RE = re.compile(r'__posmapmarker__\d+\n\n')


class PosMapExtension(Extension):
    """ Position Map Extension for Python-Markdown. """

    def extendMarkdown(self, md):
        """ Insert the PosMapExtension blockprocessor before any other
            extensions to make sure our own markers, inserted by the
            preprocessor, are removed before any other extensions get confused
            by them.
        """
        md.preprocessors.register(PosMapMarkPreprocessor(md), 'posmap_mark', 50)
        # Run between fenced_code_block (25) and html_block (20).
        md.preprocessors.register(PosMapFencePreprocessor(md), 'posmap_fences', 21)
        md.preprocessors.register(PosMapCleanPreprocessor(md), 'posmap_clean', 5)
        md.parser.blockprocessors.register(PosMapBlockProcessor(md.parser), 'posmap', 150)
        md.treeprocessors.register(PosMapEndProcessor(md), 'posmap_end', 25)


# Monkey patch CodeHilite constructor to remove the posmap markers from
# text before highlighting it. This is not done in extendMarkdown, because
# that method is called for every conversion and would add one more wrapper
# each time.
orig_codehilite_init = CodeHilite.__init__

def new_codehilite_init(self, src=None, *args, **kwargs):
    src = POSMAP_MARKER_RE.sub('', src)
    orig_codehilite_init(self, src=src, *args, **kwargs)

CodeHilite.__init__ = new_codehilite_init

# Same for PyMdown Extensions if it is available
if Highlight is not None:
    orig_highlight_highlight = Highlight.highlight

    def new_highlight_highlight(self, src, *args, **kwargs):
        src = POSMAP_MARKER_RE.sub('', src)
        return orig_highlight_highlight(self, src, *args, **kwargs)

    Highlight.highlight = new_highlight_highlight


class PosMapMarkPreprocessor(Preprocessor):
    """ PosMapMarkPreprocessor - insert __posmapmarker__linenr entries at each empty line """

    def run(self, lines):
        self.end_line = len(lines) - 1 if lines and not lines[-1] else len(lines)
        new_text = []
        for i, line in enumerate(lines):
            new_text.append(line)
            if line == '':
                # Do not insert markers in the middle of an indented block.
                if 0 < i < len(lines) - 1:
                    # Find the closest lines before and after this one that have
                    # non-whitespace characters, and check if they are indented.
                    i_prev = i - 1
                    while i_prev > 0 and lines[i_prev].strip() == "":
                        i_prev -= 1
                    i_next = i + 1
                    while i_next < len(lines) - 1 and lines[i_next].strip() == "":
                        i_next += 1
                    if lines[i_prev].startswith(" ") and lines[i_next].startswith(" "):
                        continue

                new_text.append(f'__posmapmarker__{i}')
                new_text.append('')
        return new_text


class PosMapFencePreprocessor(Preprocessor):
    """Remember where fenced code ends in the stash before literal HTML is added."""

    def run(self, lines):
        self.count = self.md.htmlStash.html_counter
        return lines


class PosMapCleanPreprocessor(Preprocessor):
    """ PosMapCleanPreprocessor - remove __posmapmarker__linenr entries that
        accidentally ended up in the htmlStash. This could have happened
        because they were inside html tags or a fenced code block.
    """

    def run(self, lines):

        # CodeHilite can add more code blocks later, during tree processing.
        first = self.md.preprocessors['posmap_fences'].count
        self.literal_html = range(first, self.md.htmlStash.html_counter)
        for i in range(self.md.htmlStash.html_counter):
            block = self.md.htmlStash.rawHtmlBlocks[i]
            block = re.sub(POSMAP_MARKER_RE, '', block)
            self.md.htmlStash.rawHtmlBlocks[i] = block

        return lines


class PosMapBlockProcessor(BlockProcessor):
    """ PosMapBlockProcessor - remove each marker and add a data-posmap
        attribute to the previous HTML element
    """

    def test(self, parent, block):
        return block.startswith('__posmapmarker__')

    def run(self, parent, blocks):
        block = blocks.pop(0)
        line_nr = block.split('__')[2]
        last_child = self.lastChild(parent)
        if last_child is not None:
            # Avoid setting the attribute on HTML placeholders, because it
            # would interfere with later replacement with literal HTML
            # fragments. In this case just add an empty <p> with the attribute.
            if last_child.text and re.match(HTML_PLACEHOLDER_RE, last_child.text):
                last_child = SubElement(parent, 'p')
            last_child.set('data-posmap', line_nr)


class PosMapEndProcessor(Treeprocessor):
    """Map final lists and code blocks without a following blank line."""

    def run(self, root):
        if len(root) == 0 or 'data-posmap' in root[-1].attrib:
            return
        last = root[-1]
        end_line = str(self.md.preprocessors['posmap_mark'].end_line)
        if last.tag in ('ol', 'ul'):
            last.set('data-posmap', end_line)
        elif last.tag == 'pre':
            last.set('data-posmap', end_line)
            last.set('data-posmap-eof', '')
        elif last.tag == 'p' and last.text:
            # Fenced and highlighted code is stashed as HTML. Leave literal
            # HTML alone and annotate the existing pre, not its placeholder.
            match = re.fullmatch(HTML_PLACEHOLDER_RE, last.text)
            if not match:
                return
            index = int(match.group(1))
            if index in self.md.preprocessors['posmap_clean'].literal_html:
                return
            blocks = self.md.htmlStash.rawHtmlBlocks
            block = blocks[index]
            # Pygments output from Markdown 3.0 and 3.1 has no inner <code>.
            legacy_hilite = 'hilite' in self.md.treeprocessors and block.startswith(
                '<div class="codehilite"><pre>')
            # SuperFences 6 also omits <code> in its default highlight wrapper.
            legacy_fence = (
                index < self.md.preprocessors['posmap_fences'].count
                and block.startswith('<div class="highlight"><pre>')
                and any(type(ext).__module__ == 'pymdownx.superfences'
                        for ext in self.md.registeredExtensions)
            )
            with_code = re.match(r'(?:<div\b[^>]*>\s*)?<pre\b', block) and '<code' in block
            if legacy_hilite or legacy_fence or with_code:
                marker = f'<pre data-posmap="{end_line}" data-posmap-eof=""'
                blocks[index] = block.replace('<pre', marker, 1)


def makeExtension(*args, **kwargs):
    return PosMapExtension(*args, **kwargs)

