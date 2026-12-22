# Security policy

## Reporting a vulnerability

Report a security problem by opening an issue in this repository with the **Security report** form
([new issue](https://github.com/IHP-GmbH/davinci_IHP_PDK/issues/new/choose)). Include what you found, the deck version
(`davinci-drc-ihp --version`) or commit, and the steps or input (a layout, a `--drc_json` file, a command) that show
it. The maintainers answer in the issue. A problem in the Davinci engine itself goes to the
[engine's issues](https://github.com/IHP-GmbH/davinci/issues/new/choose).

## What is in scope

| area | examples |
|---|---|
| the runner | a layout or `--drc_json` file that crashes the run in a way that is not a clean exit status, or makes it read or write outside what was asked |
| the reports | a report or log written outside the `--run_dir` it was given |
| the installed command | `davinci-drc-ihp` doing anything beyond running this deck's `run_drc.py` |
| CI | anything that lets an outside pull request run code on the project's CI machines |

The rule tables are Python code and run with your permissions: run decks you trust, as you would any script.

## Supported versions

Security fixes go into the latest release.
