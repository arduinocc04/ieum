# Way to put metadata

A blog post stores its authored metadata inside its source file as YAML.
Markdown and LaTeX use different delimiters, but share the exact same schema,
validation rules, and normalized metadata object.

For now, metadata comes only from the source file (no sidecar metadata file).
Read source files as UTF-8.

## Schema

| Field | Required | Type | Default / normalization |
| --- | --- | --- | --- |
| `title` | Yes | String | Must not be empty or whitespace-only. |
| `lang` | Yes | String | BCP 47 language tag, such as `ko`, `en`, or `en-US`. Must not be empty. Lowercase the primary language subtag. There is no site-default fallback. |
| `description` | No | String | Defaults to `""`. |
| `tags` | No | List of strings | Defaults to `[]`. Trim whitespace around each tag, discard empty strings, and remove duplicates while preserving first-seen order. |

Example YAML value shared by both formats:

```yaml
title: "이음으로 블로그 쓰기"
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
```

### Common validation and handling rules

- Parse YAML with `yaml.safe_load` (or `yaml.SafeLoader`), never unsafe `yaml.load`.
- The parsed YAML must be a mapping (`dict`).
- Missing required fields, empty required strings, or wrong field types are build
  errors. Error messages must include the source file path and the field name.
  Non-string items inside `tags` are also errors.
- `lang` is checked with a lightweight BCP 47 shape check such as
  `^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$`; do not write a full BCP 47 parser.
  For example, `KO` normalizes to `ko` and `en-US` stays `en-US`.
- Unknown top-level keys produce a warning containing the file path and key name,
  not a build failure. This catches typos such as `tag` instead of `tags`.
- `title` and `description` are plain Unicode text. Do not interpret Markdown,
  LaTeX, or raw HTML inside them, and HTML-escape them when rendering HTML or feeds.
- `lang` in metadata is consumed by the site layer (for example `<html lang="ko">`,
  feeds, and language-specific styling). It does not automatically change LaTeX
  packages or `documentclass` options during compilation.
- The HTML template owns the visible post header (`<h1>`, metadata, etc.). Authors
  should not repeat the post title at the start of the body (`# Title` in Markdown
  or `\maketitle` in an HTML-bound LaTeX post).

## Markdown

Metadata uses YAML front matter delimited by `---` lines:

```markdown
---
title: "이음으로 블로그 쓰기"
description: "Markdown과 LaTeX 메타데이터를 하나의 규칙으로 관리한다."
tags: [blog, latex]
lang: ko
---

본문은 여기부터 시작합니다.
```

Rules:

- The opening delimiter must be the first line of the file and must be exactly
  `---` (ignoring the line ending).
- The closing delimiter is the next line that is exactly `---` (ignoring the
  line ending).
- Blog posts must have a complete front matter block. A missing or unclosed block
  is a build error.
- Remove the delimiters and front matter before rendering. Pass only the body
  after the closing delimiter to MarkdownIt, so `---` is not rendered as `<hr>`
  or a setext heading.
- Converted output from `MdConverter` is the rendered body; page-level HTML
  (`<html lang>`, `<head>`, `<title>`, and the post header) is added by the site
  template using the normalized metadata.

## LaTeX

Metadata is YAML inside `%` line comments, wrapped in explicit markers:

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

Rules:

- The block must appear before `\documentclass` in the main post `.tex` file.
- A main post file must contain exactly one complete block. A missing block,
  more than one block, or an unclosed block is a build error.
- Included subfiles (for example files pulled in with `\input` or `\include`)
  do not carry their own post metadata; metadata belongs to the main file only.
- A marker line matches when `line.strip()` equals `% ieum:metadata` (opening) or
  `% ieum:end` (closing).
- Every line between the markers must be a `%` comment line (optional leading
  whitespace, then `%`). Anything else inside the block is a build error.
- To extract the YAML text from a metadata line, remove leading whitespace, then
  remove `%`, then remove **at most one** following ASCII space (` `). Keep all
  remaining characters unchanged so YAML indentation is preserved. Blank comment
  lines such as `%` become empty lines.
- Keep the `%` metadata lines in the `.tex` file passed to LaTeX and `lwarp`.
  They are valid TeX comments, invisible in the output, and keeping them preserves
  line numbers for compiler diagnostics.
- Do **not** use `\begin{comment} ... \end{comment}` for metadata:
  `Polisher.remove_comments()` deletes `comment` environments during polishing.

## Derived metadata (not written in source files)

These values are computed by the site builder, not authored in front matter or
the LaTeX metadata block:

| Derived value | Source |
| --- | --- |
| `slug` | Filename stem of the main post file (`Path(path).stem`). Renaming the file changes the slug/URL unless redirects are added later. URL-encode path segments when building URLs. |
| `published_at` | Earliest Git commit in the file's history, using author date `%aI` and `--follow`. |
| `updated_at` | Latest Git commit touching the file, using author date `%aI` and `--follow`. |

Git date rules:

- Use `%aI` (author date, strict ISO 8601 with timezone offset), not `%cI`.
  Rebase, cherry-pick, and amend rewrite committer dates and would make old posts
  appear newly updated.
- Use `--follow` so history is tracked across file renames. For example, the
  latest update is given by
  `git log -1 --follow --format=%aI -- <path>`.
- Prefer batching `git log` over the content directory rather than spawning one
  `git` process per post once performance matters.
- Git's first-commit date is only a proxy for publication time: if drafts are
  committed long before publishing, `published_at` will predate publication.
- Never silently fall back to filesystem mtime or the current build time. File
  mtimes change on checkout, and build-time fallbacks make every rebuild look
  like a new post to readers and feeds. If a file has no Git history (for example,
  an uncommitted new file or an exported archive without `.git`), emit a warning
  and handle the missing date explicitly; a build-time fallback is allowed only
  for local draft preview, never for published output.
- Shallow clones lose early history. CI builds that compute `published_at` from
  Git must fetch full history (for GitHub Actions, `fetch-depth: 0`).

Source-level `date` / `updated` fields are intentionally not part of the schema
for now. If an explicit publication-date override is added later, its precedence
must be: explicit metadata `date` > Git-derived `published_at`.
