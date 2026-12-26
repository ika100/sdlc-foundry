{% set doc = description | wordwrap(90) %}"""{{ doc }}{% if "\n" in doc %}
{% endif %}"""

from importlib.metadata import version

__version__ = version("{{ project_name }}")  # the git tag's version (pyproject.toml: hatch-vcs)
