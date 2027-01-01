# Rules

## Source files

- Store metadata inside the source file; do not use sidecar metadata files.
- Write source files as UTF-8.
- Determine page and section types from source paths and `config/structure.yaml`, never from metadata.
- Files in sections with type `page` do not parse metadata; treat the entire file as the page body.
- Sections with type `article` or `project` must provide a homepage under `<section>/home/` for every active language.
- Write `title` and `description` as plain text. Do not include Markdown, LaTeX, or HTML in them.
- Do not repeat the post title at the start of the body (`# Title` in Markdown or `\maketitle` in an HTML LaTeX post). The site template renders the title header from `title`.
- Use only the metadata fields listed below. Unknown fields are ignored with a warning.
- Do not add `date`, `updated`, or `slug` fields.

## Metadata

| Field | Required | Type | Default | Rules |
| --- | --- | --- | --- | --- |
| `title` | Yes | String | — | Non-empty. |
| `lang` | No | String | — | Non-empty BCP 47 tag, such as `ko`, `en`, or `en-US`. Lowercase the primary subtag. If omitted, i18n layouts derive it from the path or site default; otherwise generated HTML uses `und`. |
| `description` | No | String | `""` | Optional summary. |
| `tags` | No | List of strings | `[]` | Trim each tag, discard empty tags, and remove duplicates preserving first-seen order. |

```yaml
title: "이음으로 블로그 쓰기"
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
```

### Markdown metadata

```markdown
---
title: "이음으로 블로그 쓰기"
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
---

본문은 여기부터 시작합니다.
```

- The first line of the file must be exactly `---`.
- Close the block with the next line that is exactly `---`.
- A complete metadata block is required.
- Everything after the closing `---` is the post body.

### LaTeX metadata

```latex
% ieum:metadata
% title: "이음으로 블로그 쓰기"
% description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
% tags: [blog, latex]
% lang: ko
% ieum:end
\documentclass{oblivoir}

\begin{document}
\section{시작}
본문은 여기부터 시작합니다.
\end{document}
```

- Place the block before `\documentclass` in the main `.tex` file.
- Use the exact marker lines `% ieum:metadata` and `% ieum:end`.
- A main file must contain exactly one complete metadata block.
- Every line between the markers must start with `%` after optional leading whitespace.
- Do not put metadata in included subfiles (`\input` or `\include`).
- Do not use `\begin{comment}` for metadata.
- `lang` is site metadata only; configure LaTeX language and packages in the `.tex` file.

## Content layout

- Source directories may be nested arbitrarily; output URLs mirror the source directory layout.
- Every `.md` file is a page and outputs `<relative-dir>/<filename-stem>/index.html`.
- A directory containing `main.tex` outputs `<relative-dir>/index.html`.
- If `main.tex` is absent and there is exactly one `.tex` file, that file is the main file and outputs `<relative-dir>/<filename-stem>/index.html`.
- Multiple `.tex` files without `main.tex` are treated as fragments and are not rendered as pages.
- Markdown files and `main.tex` may coexist in a directory.
- Images are copied preserving their source-relative paths. Images beside a filename-based page are also copied beside its `index.html`.
- Do not create posts whose generated `index.html` paths collide.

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
  - `article`: writing page, used for blog posts. Requires metadata.
  - `project`: project page. Requires metadata.
  - `page`: generic page, used for about or other fixed pages. Skips metadata parsing; derive the title from the source path and use the whole file as content.
- Section names are arbitrary; `type` must be one of the built-in types above.
- An unknown or missing `type` is an error.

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

An `article` or `project` section that contains pages in a language must have a section homepage for that language under `<source>/<section>/home/`.

- i18n layouts:
  - `<section>/home/<lang>.md` or `<section>/home/<lang>.html` outputs `/<lang>/<section>/index.html`.
  - `<section>/home/<lang>/<name>.md` or `<section>/home/<lang>/<name>.html` produces the same output.
- Non-i18n layouts:
  - `<section>/home/index.md` or `<section>/home/index.html` outputs `/<section>/index.html`.
- Section homepage files are page-style and do not use metadata.
- Markdown section homepages use the section template; HTML section homepages are written directly.
- Supporting files beside a language-directory homepage are copied beside the generated section homepage.
- The `home/` directory is reserved and is not treated as a normal child page.
- Each required section/language pair may have exactly one homepage source. Conflicts are errors.
- Empty sections do not require a homepage.
- `page` sections do not use `home/`; their regular page already maps to the section root.

## Derived values

- `published_at` and `updated_at` come from Git history. Commit a post when it should be published, and commit changes when updating it.
- Page URLs come from source directory and file names. Renaming changes the URL.
