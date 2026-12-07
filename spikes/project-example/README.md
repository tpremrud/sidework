# Change a team's Python support rule

A team deciding whether to investigate a Django 6 upgrade requires every candidate to support all of its Python minor versions. This December 6, 2026 local experiment pins two Django releases and freezes the evidence. A second decision can use the same sources after the team drops Python 3.11.

## Replay the decision

From the project root, run each command in an ordinary Python 3 environment.

```sh
python3 spikes/project-example/compare.py 3.11 3.12
python3 spikes/project-example/compare.py 3.12
python3 spikes/project-example/compare.py 3.15
```

| Team's required Python minors | Expected from the release notes | Observed eligible pins |
| --- | --- | --- |
| 3.11 and 3.12 | Django 6 drops 3.11 | 5.2.8 |
| 3.12 | Both document 3.12 | 5.2.8, 6.0 |
| 3.15 | Neither documents 3.15 | None |

Each run prints the evidence digest and a source link for every decision. The three runs agreed with the expectations above. They shared SHA-256 `984d10d0f54df33df3c119c750934f27616a172810849df6c8dca21ab8064433`. A Python audit hook observed zero `socket.connect`, `subprocess.Popen` and `os.system` events while running the script for the three policies.

## What supplied the facts

One free Exa hosted MCP search on the development machine returned the [Django 5.2 release notes](https://docs.djangoproject.com/en/6.1/releases/5.2/#python-compatibility), [Django 6.0 release notes](https://docs.djangoproject.com/en/6.1/releases/6.0/#python-compatibility), and [Django installation FAQ](https://docs.djangoproject.com/en/6.1/faq/install/#what-python-version-can-i-use-with-django). The query is in [observations.json](observations.json). The researcher checked the publishers' compatibility sections, manually normalized the two records, and checked the specific distributions' metadata on PyPI. The collection made one Exa tool call. It also required separate primary-source lookups. The policy replays used only the saved records. [Django 5.2.8 on PyPI](https://pypi.org/pypi/Django/5.2.8/json) · [Django 6.0 on PyPI](https://pypi.org/pypi/Django/6.0/json)

The rule uses the Python minor versions Django documents, assuming the latest micro release in each series. Django added Python 3.14 compatibility in 5.2.8. Both pins' distribution metadata specify a lower bound, which would also admit 3.15 if used alone. The third case demonstrates why documented support matters. The team requirements are illustrative. Selecting a patch to deploy would also require maintenance, security, dependency and application checks.

This is a local decision replay over two records. The script did not install or run Django. A later [Archil composition probe](../archil/live-composition.json) staged these frozen inputs and ran the two principal policies in a fresh worker. That decision returned on stdout. Scheduling a refresh, independently reopening a persisted decision in a terminal, and measuring reuse on a larger dataset remain open.
