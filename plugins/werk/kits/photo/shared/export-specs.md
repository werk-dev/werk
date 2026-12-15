# Export rows of {{name}}

Edit a row or add one; a brief names one row.

## Rows

| name | long edge | format | largest | gps |
| --- | --- | --- | --- | --- |
| web | 2048 | jpg | 1500000 | remove |
| small | 1080 | jpg | 400000 | remove |
| full | 8000 | jpg | 25000000 | keep |

- long edge in pixels. An export is never scaled up: it gets the row's long edge or the picture's own after a crop, whichever is smaller.
- format is jpg or png.
- largest is the most bytes an export may hold.
- gps is `remove` or `keep`. Artist and Copyright are always copied.
