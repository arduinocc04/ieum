# ieum
ieum(이음) is:
1. simple
2. blog-aware
3. link-capable
4. markdown and latex(with CJK) capable
5. internationalized
6. in python

## Planned features

- Automatic link generation from mentions of existing page titles or aliases.
  For example, if pages `otamaton` and `instrument` exist, writing:

  ```markdown
  otamaton is an instrument.
  ```

  renders as:

  ```markdown
  [[otamaton]] is an [[instrument]].
  ```

  When multiple existing pages are mentioned together in the same sentence,
  they also become linked as related pages. In this example, `otamaton` and
  `instrument` are associated with each other in both directions, even without
  an explicit `[[instrument]]` inside the `otamaton` page.

## Server

Build the site once at startup and serve the generated files:

```sh
python -m ieum.server --source ~/Documents/GitHub/my-page
```

Options:

- `--host` defaults to `127.0.0.1`.
- `--port` defaults to `8000`.
- `--source` defaults to the current directory.

## Building

```sh
python -m ieum.generator SOURCE OUTPUT
```

Pass `--static-i18n-redirects` to emit static root-language and
missing-language redirect pages for hosts without server-side redirects,
such as GitHub Pages.
