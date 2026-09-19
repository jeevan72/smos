# OCR with Tesseract

SimpleMode can read text from a local image without sending it to the internet.
Use the terminal command:

```bash
ocr ~/Pictures/receipt.png
```

The same operation is available as `simplemode-ocr IMAGE` or `aie ocr IMAGE`.

Tesseract uses English by default. If the language data is installed, combine
languages with `+`:

```bash
ocr ~/Pictures/notes.png --ocr-lang eng+deu
```

Use `--ocr-psm 6` for a block of text or `--ocr-psm 11` for sparse text. OCR
works best with a sharp, upright PNG, JPEG, or TIFF image. The OCR engine is
local; SimpleMode does not upload the image.
