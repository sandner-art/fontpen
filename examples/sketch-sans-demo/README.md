# Sketch Sans Demo: a font from photos of a drawn sheet

The three photos are a *simulated* hand-drawn sheet (`tests/fake_drawing.py`: letter
centerlines wobbled like a hand, inked with a round marker, photographed at an
angle with shadow, blur and JPEG; page 2 upside down). Reproduce:

```
python tools/sheet_import.py sketch.json sketch_round.fpn photo-p3.jpg photo-p1.jpg photo-p2.jpg --style round --check check.png
python tools/build.py sketch_round.fpn build --family "Sketch Sans Demo"
```

`sketch_squarish.fpn` and `sketch_square.fpn` are the same skeletons with another pen.
`fonts/` holds the built round-pen family: 7 static weights + variable font.
