# Edit notes

Use this when you can add files to Drive but can't change one. Save a plain text file in this folder (not a Google Doc), with any name. Several edits, and several files, can go in one note. Either all of them land or none do.

```
FILE: Projects/website/todo.md
<<<FIND
| Contact page | waiting |
<<<REPLACE
| Contact page | done |
<<<END
```

- FIND must be whole lines, exactly as in the file, and there only once. Copy a line or two around it if it isn't unique.
- To add to the end of a file, leave FIND empty.
- To add a line in the middle, FIND the line before it and REPLACE it with that line plus yours.
- The note disappears when it has been applied. If it can't be, it moves to `failed/` with the reason at the top.
