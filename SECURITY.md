# Security policy

## Supported versions

The latest release on PyPI receives fixes. Older releases are not maintained.

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## Reporting a vulnerability

Do not open a public issue for a security problem. Report it privately through
[GitHub security advisories](https://github.com/Xinzhe99/liquid-glass-pyqt6/security/advisories/new)
(or by e-mail to the maintainer listed on the repository profile). You can expect an
acknowledgement within a week, and a fix or an explanation of the decision before any
public disclosure.

Please include what you were doing, the version, the platform and, if possible, a small
reproduction.

## Scope

This library draws UI and loads no network resources; the things worth reporting are
memory-safety issues in the ctypes OpenGL layer, crashes on malformed input sizes or
rectangles, and file handling in the packaging.
