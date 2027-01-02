# Rules

## Source files

- Store metadata inside the source file; do not use sidecar metadata files.
- Write source files as UTF-8.
- Determine page and section types from source paths and `config/structure.yaml`, never from metadata.
- Files in sections with type `page` do not parse metadata; treat the entire file as the page body.
- Sections with type `article` or `project` automatically get generated homepages for every configured language once they contain at least one post. Manual homepages under `<section>/home/` are optional hybrid content.
- Write `description` as plain text. Do not include Markdown, LaTeX, or HTML in it.
- Use only the metadata fields listed below. Unknown fields are ignored with a warning.
- Do not add `date`, `updated`, or `slug` fields.

## Titles

Do not put titles in metadata.

- Markdown titles come from the first level-1 heading (`# ...`).
- The title heading is removed from the rendered body; the template renders the single title header.
- Level-1 headings inside fenced code blocks are ignored.
- Inline formatting is converted to plain text for `title`; templates also receive `title_html` for the visible title heading, preserving ruby and raw inline HTML.
- LaTeX titles come from `\title{...}` in the preamble.
- `\maketitle` is removed from the temporary build copy; the template renders the title header.
- Non-page pages require a title. `page` pages and homepages use their path-based fallback title only when no title heading or `\title{...}` is present.

## Metadata

| Field | Required | Type | Default | Rules |
| --- | --- | --- | --- | --- |
| `lang` | No | String | — | Non-empty BCP 47 tag, such as `ko`, `en`, or `en-US`. Lowercase the primary subtag. If omitted, i18n layouts derive it from the path or site default; otherwise generated HTML uses `und`. |
| `description` | No | String | `""` | Optional summary. |
| `tags` | No | List of strings | `[]` | Trim each tag, discard empty tags, and remove duplicates preserving first-seen order. |
| `writing_mode` | No | String | `horizontal-lr` | Text flow direction. Use `horizontal-lr` or `vertical-rl`. |

```yaml
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
writing_mode: vertical-rl
```

### Markdown metadata

```markdown
---
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
writing_mode: vertical-rl
---

# 이음으로 블로그 쓰기

본문은 여기부터 시작합니다.
```

- The metadata block is optional.
- If the first line is not exactly `---`, the whole file is the body and metadata is empty.
- If the first line is `---`, close the block with the next line that is exactly `---`.

### LaTeX metadata

```latex
% ieum:metadata
% description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
% tags: [blog, latex]
% lang: ko
% writing_mode: vertical-rl
% ieum:end
\documentclass{oblivoir}
\title{이음으로 블로그 쓰기}

\begin{document}
\section{시작}
본문은 여기부터 시작합니다.
\end{document}
```

- The metadata block is optional.
- If present, place the block before `\documentclass` in the main `.tex` file.
- Use the exact marker lines `% ieum:metadata` and `% ieum:end`.
- If present, a main file must contain exactly one complete metadata block.
- Every line between the markers must start with `%` after optional leading whitespace.
- Do not put metadata in included subfiles (`\input` or `\include`).
- Do not use `\begin{comment}` for metadata.
- `lang` is site metadata only; configure LaTeX language and packages in the `.tex` file.
- `writing_mode` controls text flow. `horizontal-lr` is the default; `vertical-rl` renders vertical Japanese-style text. In the built-in HTML wrapper, `horizontal-lr` maps to CSS `horizontal-tb` and `vertical-rl` maps to CSS `vertical-rl`. Templates receive `writing_mode` at top level and as `metadata.writing_mode`.

## Content layout

- Source directories may be nested arbitrarily; output URLs mirror the source directory layout.
- Every `.md` file is a page and outputs `<relative-dir>/<filename-stem>/index.html`.
- A directory containing `main.tex` outputs `<relative-dir>/index.html`.
- If `main.tex` is absent and there is exactly one `.tex` file, that file is the main file and outputs `<relative-dir>/<filename-stem>/index.html`.
- With i18n enabled, a Markdown or TeX filename matching a language code is a language-specific page for that directory. For example, `solution/en.tex` has logical ID `solution` and language `en`.
- Multiple `.tex` files without `main.tex` are treated as fragments unless their filename stems are configured language codes.
- Markdown files and `main.tex` may coexist in a directory.
- Bare YouTube URLs in Markdown render as responsive embeds; URLs inside code, math, and explicit Markdown links remain normal content.
- Markdown ruby/furigana uses `{base|reading}` and renders as `<ruby>base<rt>reading</rt></ruby>`. Inside pipe tables, write `{base\|reading}`. Base text is used for plain `title`, heading text and anchors, and inlink sentence contexts; `title_html` preserves ruby inside the visible title heading. Code spans, math, escaped braces, and invalid forms remain literal.
- Images are copied preserving their source-relative paths. Images beside a filename-based page are also copied beside its `index.html`.
- Do not create posts whose generated `index.html` paths collide.

## Links

- Exact logical paths win first.
- Otherwise resolve a unique shortest suffix in the current language, then the default language, then across languages.
- Explicit language targets such as `[[solution/en]]` resolve within that language using exact paths or unique suffixes.
- Ambiguous suffixed references emit a warning and fall back to a virtual page for the requested shorthand.

## Virtual page aliases

Place localized virtual-page aliases at `config/aliases.yaml`.

```yaml
ai:
  ko: [인공지능, AI]
  en: [AI, artificial intelligence]
```

- Each top-level key is a canonical logical ID.
- Each language maps to a non-empty string or list of strings.
- The first string is the virtual page title; every string is an alias.
- The canonical logical ID itself is an implicit alias.
- Real pages take precedence over aliases. After resolving an alias to a canonical ID, resolve that ID against real pages before creating a virtual page.
- Alias lookup checks the current language, then the default language, then a globally unique alias across configured languages.
- Ambiguous aliases emit a warning and fall back to the raw language-local virtual page.
- Explicit language targets such as `[[AI/ko]]` resolve the alias to its canonical ID and then use the explicit language variant.
- Aliases require i18n; against a canonical virtual page, output is `/<language>/<canonical-id>/`.

## Site structure

Place the structure configuration at `config/structure.yaml`, relative to the project root.

```yaml
default_type: page

sections:
  about:
    type: page
  blog:
    type: article
  projects:
    type: project
```

- `default_type` is optional and defaults to `page`. It applies to root-level posts and top-level directories not listed under `sections`.
- `sections` maps top-level source directory names to a page `type`.
- Nested subdirectories inherit the type of their top-level section and may be added freely.
- Built-in types:
  - `article`: writing page, used for blog posts. Requires a content-derived title and a section homepage.
  - `project`: project page. Requires a content-derived title and a section homepage.
  - `page`: generic page, used for about or other fixed pages. Skips metadata parsing; derive the title from the source path and use the whole file as content.
- Section names are arbitrary; `type` must be one of the built-in types above.
- An unknown or missing `type` is an error.

## Project config

Place shared project settings at `projects/<project>/config.yaml`.

```yaml
status: active
tags:
  ko: [파이썬, 블로그]
  en: [python, blog]
description:
  ko: "간단한 블로그 생성기"
  en: "A simple blog generator"
```

- `status` is shared English metadata: `active`, `complete`, or `thinking`.
- Missing project status produces a warning and places the project under `uncategorized`.
- `tags` may be a localized language mapping or a shared list.
- A missing tag list for a language means no tags for that language.
- `description` may be a localized language mapping or a shared string; missing languages fall back to the default language.
- Titles still come from the language-specific Markdown H1 or LaTeX `\title{...}`.
- Output URLs are derived from the workspace path; do not put `title`, `url`, `version`, or `data-tags` in project config.
- Unknown project config fields produce warnings.

## Homepage

Place homepage sources under `config/home/`.

- Markdown (`.md`) and HTML (`.html`) homepage files are supported.
- Homepage files are page-style and do not use metadata.
- Markdown homepages are rendered through the normal Markdown and template pipeline.
- HTML homepages are written directly as the generated homepage.
- With i18n enabled, use either a language file or a language directory:
  - `config/home/ko.md` or `config/home/ko.html` outputs `/<lang>/index.html`.
  - `config/home/ko/<name>.md` or `config/home/ko/<name>.html` outputs `/<lang>/index.html`.
- A language directory may contain supporting files; they are copied beside the generated homepage.
- Each language may have exactly one homepage source. Multiple candidates or a file/directory conflict is an error.
- Without i18n, place one `.md` or `.html` homepage file in `config/home/`; it outputs `/index.html`.
- The `config/` directory is not treated as regular content.

### Section homepages

An `article` or `project` section with at least one real page automatically gets a generated section homepage for every configured site language. Without i18n, it gets one homepage at the section root. A manual homepage under `<source>/<section>/home/` is optional and supplies custom content in a hybrid page; generated homepages still fill in any remaining configured languages.

- i18n layouts:
  - `<section>/home/<lang>.md` or `<section>/home/<lang>.html` outputs `/<lang>/<section>/index.html`.
  - `<section>/home/<lang>/<name>.md` or `<section>/home/<lang>/<name>.html` produces the same output.
- Non-i18n layouts:
  - `<section>/home/index.md` or `<section>/home/index.html` outputs `/<section>/index.html`.
- Section homepage files are page-style and do not use metadata.
- Markdown section homepages use the section template; HTML section homepages are written directly.
- Generated section homepages combine manual content with:
  - for `article` sections: the recent 3 logical posts ordered by Git publication time and minimum-cover navigation;
  - for `project` sections: logical projects grouped by shared `config.yaml` status in the order `active`, `complete`, `thinking`, then `uncategorized`, with descriptions and tag chips for the requested language;
  - optional insertion markers: `<!-- ieum:recent-posts -->`, `<!-- ieum:cover-posts -->`, and `<!-- ieum:project-groups -->`.
- Language variants of one page are a single logical post. For a requested homepage language, choose the variant in this order: requested language, site default language, first available configured language, then any remaining available language.
- Recent posts, cover entries, and project cards include logical posts that lack the requested language. Fallback entries link directly to the actual selected page and display its language badge with accessible fallback text.
- Recent posts are shown separately and do not reduce or count as precomputed cover entries.
- The minimum cover uses all real logical posts in the section as required targets and both real and virtual logical posts as candidates. A candidate covers itself and its direct inlinks across languages. Virtual posts may cover real posts that reference them but are not themselves required to be covered.
- Cover entries and inlinks are ordered by score first; real/virtual status is not a sorting priority.
- Displayed inlinks are a reachability-preserving subset of raw inlinks: redundant edges may be removed through intermediate pages, but every raw inlink source remains reachable from the target page. A parent inlink that represents compressed child inlinks sums their scores for display sorting. Each displayed inlink includes the unique source sentence(s) where the target was mentioned.
- Inlinks include same-language and cross-language references. Cross-language sources display a language badge.
- Every non-homepage post receives `section_home_url` in template context for implicit navigation back to its section homepage.
- Templates receive `is_section_home`, `section_type`, `recent_posts`, `cover_posts`, `project_groups`, `all_project_tags`, plain `title`, and rendered `title_html`. Homepage entry contexts include `language`, `requested_language`, `is_language_fallback`, `available_languages`, and `fallback_label`.
- i18n UI strings may define `language_fallback` with `{requested}` and `{language}` placeholders, and `inlink_language` with a `{language}` placeholder.
- Supporting files beside a language-directory homepage are copied beside the generated section homepage.
- The `home/` directory is reserved and is not treated as a normal child page.
- Each section/language pair may have at most one manual homepage source. Conflicts are errors.
- Empty sections do not get a generated homepage.
- `page` sections do not use `home/`; their regular page already maps to the section root.

## Derived values

- `published_at` and `updated_at` come from Git history. Commit a post when it should be published, and commit changes when updating it.
- Page URLs come from source directory and file names. Renaming changes the URL.
