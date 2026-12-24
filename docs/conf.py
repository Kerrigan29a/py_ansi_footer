# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Build the manual from the repository guides, examples and public API."""

from pathlib import Path

from docutils import nodes
from sphinx.addnodes import pending_xref

import ansi_footer
from ansi_footer import estimators

project = "ansi-footer"
extensions = ["sphinx.ext.autodoc", "sphinx.ext.autosectionlabel", "myst_parser"]
autosectionlabel_prefix_document = True
# Changelog categories repeat under each version.
autosectionlabel_maxdepth = 2
myst_heading_anchors = 3
default_role = "code"
nitpicky = True
# Signature annotations without pages in the public API.
nitpick_ignore = [
    ("py:class", "ansi_footer._widget.WidgetT"),
    ("py:class", "collections.abc.Callable"),
    ("py:class", "collections.abc.Mapping"),
    ("py:class", "Self"),
]
autodoc_default_options = {
    "members": True,
    "inherited-members": "object, BaseException, Enum",
    "member-order": "bysource",
}
autodoc_preserve_defaults = True
autodoc_typehints_format = "short"
html_title = "ansi-footer"
html_theme = "furo"
html_theme_options = {
    "announcement": (
        'This manual tracks <a href="https://github.com/Kerrigan29a/py_ansi_footer/tree/main">main</a>'
        " and may include features not yet on PyPI."
    )
}
html_show_sourcelink = False


def _public_signature(app, what, name, obj, options, signature, return_annotation):
    """Show context manager and self types without private type variables."""
    if name == "ansi_footer.auto_refresh":
        return signature, "ContextManager[None]"
    if name == "ansi_footer.window_title":
        return signature, "ContextManager[Callable[[str], None]]"
    if name.endswith((".with_format", ".start")):
        return signature, "Self"
    return None


def _link_repository_files(app, tree):
    """Keep Markdown links local to the manual where possible."""
    root = Path(app.srcdir).parent
    for ref in tree.findall(pending_xref):
        if ref["reftype"] != "myst":
            continue
        target = ref["reftarget"]
        if target == "README.md":
            ref["refdomain"] = "std"
            ref["reftype"] = "doc"
            ref["reftarget"] = "index"
        elif target.startswith("examples/") and target.endswith(".py"):
            ref["refdomain"] = "std"
            ref["reftype"] = "ref"
        elif (
            target.startswith(("src/", "tests/", "scripts/", ".github/"))
            and (root / target).is_file()
        ):
            url = f"https://github.com/Kerrigan29a/py_ansi_footer/blob/main/{target}"
            ref.replace_self(nodes.reference("", "", *ref.children, refuri=url))


def _link_guide(app, tree):
    """Make the README's commands and API tables navigable in the manual."""
    if app.env.docname != "index":
        return
    for code in tree.findall(nodes.literal):
        text = code.astext()
        if text.startswith("python examples/") and text.endswith(".py"):
            domain, role, target = "std", "ref", text.removeprefix("python ")
        elif isinstance(code.parent.parent, nodes.entry):
            if text in ansi_footer.__all__:
                domain, role, target = "py", "obj", f"ansi_footer.{text}"
            elif text in estimators.__all__:
                domain, role, target = "py", "obj", f"ansi_footer.estimators.{text}"
            else:
                continue
        else:
            continue
        link = pending_xref(
            "",
            code.deepcopy(),
            refdomain=domain,
            reftype=role,
            reftarget=target,
            refexplicit=True,
        )
        code.replace_self(link)


def setup(app):
    app.connect("doctree-read", _link_repository_files)
    app.connect("doctree-read", _link_guide)
    app.connect("autodoc-process-signature", _public_signature)
