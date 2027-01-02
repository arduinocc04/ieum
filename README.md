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

- LLM-assisted alias suggestions. A separate GitHub Actions workflow can scan
  unresolved wiki targets, ask an LLM to suggest localized alias mappings,
  validate them, and open a pull request updating `config/aliases.yaml`. The
  normal build and Pages deployment remain deterministic and use only
  committed aliases.

## Links

`[[...]]` links use exact logical paths first and then
shortest-unique-suffix resolution. For example, `[[ai]]` can resolve to
`blog/asdfasd/ai`, while `[[asdfasd/ai]]` disambiguates a longer suffix.
Ambiguous shorthands emit a warning and fall back to a virtual page.
When a real page later appears at a matching path, subsequent builds resolve
there and stop generating the virtual page.

## Virtual page aliases

With i18n enabled, `config/aliases.yaml` maps canonical logical IDs to
localized display titles and aliases:

```yaml
ai:
  ko: [인공지능, AI]
  en: [AI, artificial intelligence]
```

The first item for each language is the virtual page title; every item is
recognized as an alias. The canonical ID `ai` is also an implicit alias.
For example, `[[인공지능]]` in Korean and `[[AI]]` in English both resolve to
logical ID `ai`, producing language variants at `/ko/ai/` and `/en/ai/`.

Real pages always win over aliases. If a real page with logical ID `ai`
appears later, the aliases link to it and the virtual page disappears. An
ambiguous alias emits a warning and falls back to a language-local virtual
page using the raw target.

## YouTube embeds

Bare YouTube URLs in Markdown are automatically converted to responsive
iframes. Supported forms include:

```text
https://www.youtube.com/watch?v=VIDEO_ID
https://youtu.be/VIDEO_ID
https://youtube.com/shorts/VIDEO_ID
https://www.youtube.com/embed/VIDEO_ID
```

`t` / `start` timestamps are preserved. URLs inside code, math, or explicit
Markdown links are left untouched.

## Furigana (ruby)

Markdown supports a short ruby syntax. Write:

```markdown
{漢字|かんじ}
```

It renders as:

```html
<ruby>漢字<rt>かんじ</rt></ruby>
```

Use `{漢字\|かんじ}` inside Markdown pipe tables so the separator is not
treated as a table column. Raw HTML `<ruby>` tags continue to work as well.
The base text is used for the plain `title`, heading text and anchors, and
inlink sentence contexts. The rendered title markup is available as
`title_html` in templates, allowing ruby to appear inside the visible `<h1>`:

```html
<h1>{{ title_html }}</h1>
```

## Writing mode

Pages default to horizontal left-to-right text. Set `writing_mode` in
metadata to choose vertical right-to-left writing:

```yaml
writing_mode: vertical-rl
```

Supported values are `horizontal-lr` (the default) and `vertical-rl`.
The built-in HTML wrapper applies the corresponding CSS writing mode, and
templates receive `writing_mode` directly and as `metadata.writing_mode`.

## Section homepages

`article` and `project` sections with at least one post automatically get a
generated homepage for every configured language. A manual
`<section>/home/<language>.md|html` file is optional and supplies custom intro
content for a hybrid page; missing homepages are still generated for the
other configured languages.

- Homepage entries treat language variants as one logical post. For each
  requested language, ieum selects the requested variant, then the site
  default language, then the first available configured language. A fallback
  entry links directly to the selected page and shows a language badge with
  accessible fallback text.
- `article` homepages show the latest 3 logical posts by Git publication time and
  minimum-cover navigation.
  Recent posts remain part of the cover universe and do not count as
  preselected cover entries.
- `project` homepages group logical projects by `status`:
  `active`, `complete`, `thinking`, then `uncategorized`.
  Shared project settings live in `projects/<project>/config.yaml` with
  localized `tags` and `description`. Project cards show localized
  descriptions and tag chips for the requested language; tag filtering UI is
  not included. Project cards use the same language fallback as other
  homepage entries.
- Cover navigation is the exact minimum set cover where a page covers itself
  and its direct inlinks across languages. Language variants are one logical
  node. Virtual pages are cover candidates but are not required to be
  covered. Cover entries are sorted by coverage score first; real/virtual
  status does not affect ordering.
- Displayed inlinks are compressed by removing redundant edges while
  preserving transitive reachability. Virtual pages and cycles participate
  normally, so compression never hides a page or source. When a parent inlink
  represents compressed child inlinks, its displayed relation score sums the
  scores of those represented children. Each displayed inlink also includes
  the unique source sentence(s) that mention the target. Cross-language
  references are included, the mentioning word is rendered bold, and
  cross-language sources show a language badge.
- Manual homepages can place generated blocks with
  `<!-- ieum:recent-posts -->`, `<!-- ieum:cover-posts -->`, or
  `<!-- ieum:project-groups -->`; otherwise they are appended automatically.
- Templates receive `section_type`, `is_section_home`, `recent_posts`,
  `cover_posts`, `project_groups`, and `all_project_tags`, plus plain
  `title` and rendered `title_html`. Homepage entry contexts include
  `language`, `requested_language`, `is_language_fallback`,
  `available_languages`, and `fallback_label`.
- Generated pages expose `section_home_url` in template context.

Supported i18n UI strings for these labels include `language_fallback` with
`{requested}` and `{language}` placeholders, and `inlink_language` with a
`{language}` placeholder.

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
