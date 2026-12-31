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
