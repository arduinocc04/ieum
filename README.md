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

- Shortest-unique-suffix resolution for `[[...]]` links.
  An exact logical path or explicit alias wins first. Otherwise `[[ai]]`
  resolves to a unique page such as `blog/asdfasd/ai`, while
  `[[asdfasd/ai]]` can disambiguate a longer suffix.
  If multiple pages match a shorthand, emit a warning and fall back to the
  virtual page for the shorthand logical ID. When a real page later appears
  at a matching path, subsequent builds resolve there and stop generating the
  virtual page.

- Internationalized aliases for real and virtual pages.
  A localized target such as `[[인공지능]]` in Korean and `[[AI]]` in English
  should resolve to the same canonical logical ID, producing language-specific
  virtual pages such as `/ko/ai/` and `/en/ai/`.
  A `config/aliases.yaml` file can map canonical IDs to localized titles and
  aliases, while real page titles register themselves automatically.

  Optionally, a separate GitHub Actions workflow can scan unresolved wiki
  targets, ask an LLM to suggest localized alias mappings, validate them, and
  open a pull request updating `config/aliases.yaml`. The normal build and
  Pages deployment should remain deterministic and use only committed aliases.

## Section homepages

`article` and `project` sections automatically get a generated homepage.
A manual `<section>/home/<language>.md|html` file is optional and supplies
custom intro content for a hybrid page.

- `article` homepages show the latest 3 real posts by Git publication time and
  minimum-cover navigation.
  Recent posts remain part of the cover universe and do not count as
  preselected cover entries.
- `project` homepages group projects by `status`:
  `active`, `complete`, `thinking`, then `uncategorized`.
  Shared project settings live in `projects/<project>/config.yaml` with
  localized `tags` and `description`. Project cards show localized
  descriptions and tag chips; tag filtering UI is not included.
- Cover navigation is the exact minimum set cover where a page covers itself
  and its direct same-language inlinks. Virtual pages are cover candidates
  but are not required to be covered. Cover entries are sorted by coverage
  score first; real/virtual status does not affect ordering.
- Displayed inlinks are compressed by removing redundant edges while
  preserving transitive reachability. Virtual pages and cycles participate
  normally, so compression never hides a page or source. When a parent inlink
  represents compressed child inlinks, its displayed relation score sums the
  scores of those represented children.
- Manual homepages can place generated blocks with
  `<!-- ieum:recent-posts -->`, `<!-- ieum:cover-posts -->`, or
  `<!-- ieum:project-groups -->`; otherwise they are appended automatically.
- Templates receive `section_type`, `is_section_home`, `recent_posts`,
  `cover_posts`, `project_groups`, and `all_project_tags`.
- Generated pages expose `section_home_url` in template context.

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
