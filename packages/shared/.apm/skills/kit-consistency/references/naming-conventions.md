# Naming conventions across files, classes, modules and tests

Consistent names are a contract: tools import modules by file name, test
runners collect by prefix, serializers map field names, and humans search by
the words they expect. Choose one convention per *kind of name*, write it down
([naming policy worksheet](../assets/naming-policy.md.template)), and check it
mechanically where a tool can.

## A convention per kind of name

| Kind | Convention | Why | Example |
| --- | --- | --- | --- |
| Python module | short lowercase, underscores where readable | PEP 8 and the project's module style | `invoice_repository.py` |
| Python import package | short lowercase, following project underscore policy | PEP 8 discourages unnecessary package-name underscores | `billing`, or `agent_kit` by project convention |
| Python class | `CapWords` | PEP 8; distinguishes types from functions | `InvoiceRepository` |
| Function, method, variable | `snake_case` | PEP 8 | `list_open_invoices` |
| Constant | `UPPER_SNAKE` (`_UPPER` when private) | PEP 8 | `DEFAULT_TIMEOUT` |
| Type variable / alias | `CapWords`, short for type vars | PEP 8, PEP 695 | `type InvoiceId = str` |
| Test module | `test_<subject>.py` | default pytest discovery | `test_invoice_repository.py` |
| Test function | `test_<behavior>_<outcome>` | collected and readable in reports | `test_paid_invoice_cannot_be_voided` |
| Non-Python directory (docs, assets, config) | `kebab-case` | URL- and shell-friendly, no import rules | `getting-started/` |
| CLI flag | `--kebab-case` | POSIX/GNU style | `--max-public-classes` |
| Environment variable | `UPPER_SNAKE` with an app prefix | shells and containers | `APP_DATABASE` |
| JSON/YAML keys | one style per API, stated in the schema | wire compatibility | `invoice_id` or `invoiceId` |
| Branches, tags, artifacts | `kebab-case` | URL-safe | `fix-duplicate-charge` |

Language-neutral principles that apply beyond Python:

- **Match responsibility before class count.** A module name should explain
  its cohesive contents. Class/file matching is a project convention where
  adopted, not a Python requirement; use the
  [layout decisions](module-layout.md) before splitting or nesting files.
- **Name by meaning, not by type or layer**: `open_invoices`, not
  `invoice_list` or `invoice_dto_array`. Use meaningful roles such as
  `Repository`, `Gateway` or `Client`; avoid generic `Port`, `Adapter` and
  `Impl` suffixes when the package already identifies the architectural role.
  For example, `chat.core.ChatClient` and
  `chat.infrastructure.litellm.LiteLLMChatClient` describe the contract and
  technology without repeating the layer. This is a local readability
  convention, not a requirement of Python or Hexagonal Architecture.
- **One word per concept.** If the domain says "customer", do not mix in
  "client", "account" and "user" for the same thing. Record synonyms that are
  *not* the same concept.
- **Same concept, same spelling across boundaries**: a field called
  `payment_reference` in the domain should not become `paymentRef` in storage
  and `reference_id` in the API without a documented mapping.
- **Abbreviations**: use only well-known ones (`id`, `url`, `http`) and spell
  them consistently. In `CapWords` follow the language's style guide: Python
  (PEP 8) keeps acronyms uppercase (`HTTPClient`); TypeScript, Java and C# guides
  treat them as words (`HttpClient`).
- **Booleans** read as predicates: `is_payable`, `has_reference`, `allow_extra`.

Architectural folders should reflect real ownership, not exist only to shorten
a name. A small contract can remain in `chat/core.py`; use `core/ports/` only
when a larger package benefits from that grouping. Detect ports through their
`Protocol` contracts and dependency direction, not a name ending in `Port`.
Preserve established public imports or provide an explicit migration when
renaming them; do not rename unrelated contracts as collateral cleanup.

## Names that tools depend on

- A Python file with a hyphen, a leading digit or a keyword name cannot be
  imported normally. A module named like a standard-library module
  (`logging.py`, `email.py`) in a directory on `sys.path` shadows the real one.
- pytest collects `test_*.py` or `*_test.py`, functions prefixed `test`, and
  classes prefixed `Test` without an `__init__`. Two test modules with the same
  basename in directories without `__init__.py` collide under the default
  import mode (see the test-hygiene checker in the test-first skill).
- Case-insensitive file systems treat `Invoice.py` and `invoice.py` as one file;
  never rely on case alone to distinguish names.

## Checking file and directory names

[`check_naming.py`](../assets/check_naming.py) scans a tree without reading
file contents:

```text
python check_naming.py .                               # Python names only
python check_naming.py . --kebab-root docs --kebab-root assets
python check_naming.py . --packages-only --forbid-stdlib-shadow
python check_naming.py . --ignore "legacy/*" --exclude generated
python check_naming.py --self-test
```

- Every `.py` file stem must be `snake_case` (dunder modules exempt) and not a
  keyword.
- Directories containing Python files must be `snake_case`
  (`--packages-only` narrows this to directories with `__init__.py`).
- Directories below each `--kebab-root` that contain no Python files must be
  `kebab-case`; use `--kebab-root .` for the whole tree.
- `--forbid-stdlib-shadow` reports modules outside any package that reuse a
  standard-library name.
- Dot-directories are skipped by name; build, cache and virtual-environment
  folders are excluded by default.

## Rolling out a convention in an existing codebase

1. Run the checker and count findings per directory.
2. Decide per directory: rename now, exempt with a dated `--ignore`, or change
   the convention. Renames of public modules need re-export shims or a
   deprecation window.
3. Rename with the editor's rename refactoring so imports update with the
   file, one package per change, and run the full test suite.
4. Add the checker to the gate only after the baseline is clean, so new code
   cannot regress.

## Sources

- [PEP 8: Style Guide for Python Code, naming conventions](https://peps.python.org/pep-0008/#naming-conventions)
- Python tutorial, [Modules and packages](https://docs.python.org/3/tutorial/modules.html)
- Python documentation, [sys.stdlib_module_names](https://docs.python.org/3/library/sys.html#sys.stdlib_module_names)
  and [keyword](https://docs.python.org/3/library/keyword.html)
- pytest, [Conventions for Python test discovery](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery)
- [PEP 695: Type Parameter Syntax](https://peps.python.org/pep-0695/)
